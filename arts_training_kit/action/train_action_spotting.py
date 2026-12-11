#!/usr/bin/env python3
"""Temporal action *spotting* baseline: per-frame features -> dilated TCN + BiGRU
-> 8 independent sigmoid curves -> peak picking -> timestamped events.

This is the recommended primary action model for ARTS because CVAT tags are
point events and the pipeline needs event times, not clip labels.

Targets: Gaussian (sigma ``--sigma-s``) around each tagged frame on a common
time grid (``--rate`` Hz, built from real decoded timestamps, so 25/30/60 FPS
videos are aligned).  Masks follow the dataset policy (``--mask-policy``).
Evaluation: tolerance-based AP per class (0.25/0.5/1/2 s) on validation.

  python action/extract_features.py --data-root DATA --backbone resnet18
  python action/train_action_spotting.py --data-root DATA --features resnet18 --device cuda
  python action/train_action_spotting.py --data-root DATA --features resnet18 \
      --predict val --checkpoint runs/action/spotting_resnet18/best.pt --write-observations
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from action.arts_action_data import load_split, load_timestamps  # noqa: E402
from action.metrics import mean_defined, spotting_ap  # noqa: E402
from common import observations as obs  # noqa: E402
from common.arts_labels import ACTION_CLASSES  # noqa: E402

NC = len(ACTION_CLASSES)


class SpotNet(nn.Module):
    def __init__(self, d_in: int, hidden: int = 256, dilations=(1, 2, 4, 8), dropout=0.3):
        super().__init__()
        self.inp = nn.Sequential(nn.Linear(d_in, hidden), nn.GELU(), nn.Dropout(dropout))
        self.blocks = nn.ModuleList(nn.Conv1d(hidden, hidden, 3, padding=d, dilation=d) for d in dilations)
        self.norms = nn.ModuleList(nn.LayerNorm(hidden) for _ in dilations)
        self.gru = nn.GRU(hidden, hidden // 2, batch_first=True, bidirectional=True)
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(hidden, NC))

    def forward(self, x):  # B,T,D
        h = self.inp(x)
        for conv, norm in zip(self.blocks, self.norms):
            h = norm(h + torch.relu(conv(h.transpose(1, 2)).transpose(1, 2)))
        h, _ = self.gru(h)
        return self.head(h)


def frame_grid(ts, rate):
    """Sample the model clock and map each step to the nearest decoded frame."""
    grid = np.arange(0.0, ts[-1] + 1e-9, 1.0 / rate)
    idx = np.clip(np.searchsorted(ts, grid), 0, len(ts) - 1)
    prev = np.clip(idx - 1, 0, len(ts) - 1)
    idx = np.where(np.abs(ts[prev] - grid) < np.abs(ts[idx] - grid), prev, idx)
    return grid, idx


def load_video(root: Path, v: dict, features: list[str], rate: float, sigma: float, policy: str):
    ts = load_timestamps(root, v["timestamps_path"])
    feats = [np.load(root / "features" / f / f"{v['video_id']}.npy").astype(np.float32) for f in features]
    for f in feats:
        if len(f) != len(ts):
            raise RuntimeError(f"{v['video_id']}: feature frames {len(f)} != timestamps {len(ts)}")
    X = np.concatenate(feats, axis=1)
    grid, idx = frame_grid(ts, rate)
    Y = np.zeros((len(grid), NC), np.float32)
    for e in v["events"]:
        Y[:, e["action_id"]] = np.maximum(Y[:, e["action_id"]], np.exp(-((grid - e["timestamp_s"]) ** 2) / (2 * sigma ** 2)))
    M = np.ones_like(Y)
    tagged = {ACTION_CLASSES.index(c) for c in v["classes_tagged"]}
    if policy == "strict":
        for c in range(NC):
            if c not in tagged:
                M[:, c] = 0
    if not v.get("negatives_trusted", True):
        M = (Y > 0.05).astype(np.float32)
    return dict(video=v, X=X[idx], Y=Y, M=M, grid=grid, frame_of_step=idx, ts=ts)


def crops(items, length, per_video, rng):
    for it in items:
        T = len(it["grid"])
        for _ in range(per_video):
            s = rng.randint(0, max(0, T - length))
            yield it, s, min(T, s + length)


def batchify(chunks, d, length):
    B = len(chunks)
    X = np.zeros((B, length, d), np.float32)
    Y = np.zeros((B, length, NC), np.float32)
    M = np.zeros((B, length, NC), np.float32)
    for b, (it, s, e) in enumerate(chunks):
        X[b, : e - s], Y[b, : e - s], M[b, : e - s] = it["X"][s:e], it["Y"][s:e], it["M"][s:e]
    return map(torch.from_numpy, (X, Y, M))


def peaks(curve: np.ndarray, grid: np.ndarray, thr: float, nms_s: float):
    out = []
    order = np.argsort(-curve)
    taken = np.zeros(len(curve), bool)
    for k in order:
        if curve[k] < thr:
            break
        if taken[k]:
            continue
        out.append((k, float(curve[k])))
        taken[np.abs(grid - grid[k]) <= nms_s] = True
    return out


@torch.no_grad()
def infer(model, items, device, mean, std, thr, nms_s):
    model.eval()
    preds = []
    for it in items:
        x = torch.from_numpy((it["X"] - mean) / std).unsqueeze(0).to(device)
        s = torch.sigmoid(model(x))[0].cpu().numpy()
        for c in range(NC):
            for k, score in peaks(s[:, c], it["grid"], thr, nms_s):
                f = int(it["frame_of_step"][k])
                preds.append(dict(video_id=it["video"]["video_id"], action_id=c, time_s=float(it["ts"][f]),
                                  frame_index=f, score=score))
    return preds


def evaluate(preds, items, tolerances):
    gts = [dict(video_id=it["video"]["video_id"], action_id=e["action_id"], time_s=e["timestamp_s"])
           for it in items for e in it["video"]["events"]]
    res = {}
    for tol in tolerances:
        aps = spotting_ap(preds, gts, tol, NC)
        res[f"tol_{tol}s"] = dict(mAP=mean_defined(aps), per_class=dict(zip(ACTION_CLASSES, aps)))
    res["avg_mAP"] = mean_defined([res[f"tol_{t}s"]["mAP"] for t in tolerances])
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--features", nargs="+", default=["resnet18"])
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--rate", type=float, default=15.0)
    ap.add_argument("--sigma-s", type=float, default=0.25)
    ap.add_argument("--mask-policy", default="standard", choices=["standard", "strict"])
    ap.add_argument("--crop-s", type=float, default=20.0)
    ap.add_argument("--crops-per-video", type=int, default=4)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--epochs", type=int, default=150)
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--hidden", type=int, default=256)
    ap.add_argument("--pos-weight", type=float, default=5.0)
    ap.add_argument("--patience", type=int, default=30)
    ap.add_argument("--threshold", type=float, default=0.05)
    ap.add_argument("--nms-s", type=float, default=1.0)
    ap.add_argument("--tolerances", type=float, nargs="+", default=[0.25, 0.5, 1.0, 2.0])
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--limit-videos", type=int, default=None)
    ap.add_argument("--predict", choices=["val", "test"], default=None, help="inference only with --checkpoint")
    ap.add_argument("--checkpoint", type=Path, default=None)
    ap.add_argument("--write-observations", action="store_true")
    args = ap.parse_args()
    torch.manual_seed(42); random.seed(42); np.random.seed(42)
    device = torch.device(args.device if (args.device == "cpu" or torch.cuda.is_available()) else "cpu")
    out = args.out or Path("runs/action") / ("spotting_" + "+".join(args.features))
    out.mkdir(parents=True, exist_ok=True)

    def load(split):
        vids = load_split(args.data_root, split)["videos"][: args.limit_videos or None]
        return [load_video(args.data_root, v, args.features, args.rate, args.sigma_s, args.mask_policy) for v in vids]

    if args.predict:
        ck = torch.load(args.checkpoint, map_location=device, weights_only=False)
        items = load(args.predict)
        model = SpotNet(ck["d_in"], ck["hidden"]).to(device)
        model.load_state_dict(ck["model"])
        preds = infer(model, items, device, ck["mean"], ck["std"], args.threshold, args.nms_s)
        res = evaluate(preds, items, args.tolerances)
        (out / f"predictions_{args.predict}.json").write_text(json.dumps(dict(metrics=res, predictions=preds), indent=1))
        print(json.dumps({k: (v["mAP"] if isinstance(v, dict) else v) for k, v in res.items()}, indent=1))
        if args.write_observations:
            model_id = f"spotnet:{'+'.join(args.features)}:{args.checkpoint.name}"
            for it in items:
                v = it["video"]
                doc = obs.new_document(v["video_id"], v["video_id"], v["camera_view"], v["fps"], v["frames"])
                obs.add_model(doc, model_id, "temporal_action_spotting", features=args.features)
                for p in (p for p in preds if p["video_id"] == v["video_id"]):
                    obs.add_action(doc, model_id=model_id, action_id=p["action_id"], frame_index=p["frame_index"],
                                   timestamp_s=p["time_s"], confidence=p["score"], origin="model_prediction")
                obs.write(doc, out / f"observations_{args.predict}" / f"{v['video_id']}.json")
        return 0
    train, val = load("train"), load("val")
    allX = np.concatenate([it["X"] for it in train])
    mean, std = allX.mean(0), allX.std(0) + 1e-6
    for it in train + val:
        it["X"] = ((it["X"] - mean) / std).astype(np.float32)
    d = train[0]["X"].shape[1]
    model = SpotNet(d, args.hidden).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs)
    pw = torch.full((NC,), args.pos_weight, device=device)
    length = int(args.crop_s * args.rate)
    rng = random.Random(42)
    best, bad, hist = -1.0, 0, []
    zero = np.zeros_like(mean)
    one = np.ones_like(std)
    for epoch in range(args.epochs):
        model.train()
        chunks = list(crops(train, length, args.crops_per_video, rng))
        rng.shuffle(chunks)
        losses, t0 = [], time.time()
        for i in range(0, len(chunks), args.batch):
            X, Y, M = (t.to(device) for t in batchify(chunks[i:i + args.batch], d, length))
            logits = model(X)
            w = 1 + (pw - 1) * Y  # soft positive weighting
            loss = (nn.functional.binary_cross_entropy_with_logits(logits, Y, reduction="none") * w * M).sum() / M.sum().clamp(min=1)
            opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(model.parameters(), 5.0); opt.step()
            losses.append(float(loss))
        sched.step()
        preds = infer(model, val, device, zero, one, args.threshold, args.nms_s)  # val already normalised
        res = evaluate(preds, val, args.tolerances)
        hist.append(dict(epoch=epoch, loss=float(np.mean(losses)), val_avg_mAP=res["avg_mAP"],
                         val_mAP_1s=res["tol_1.0s"]["mAP"] if "tol_1.0s" in res else None,
                         seconds=round(time.time() - t0, 2)))
        print(json.dumps(hist[-1]), flush=True)
        score = res["avg_mAP"] or 0.0
        ck = dict(model=model.state_dict(), d_in=d, hidden=args.hidden, mean=mean, std=std, features=args.features,
                  rate=args.rate, sigma_s=args.sigma_s, epoch=epoch, val=res)
        torch.save(ck, out / "last.pt")
        if score > best:
            best, bad = score, 0
            torch.save(ck, out / "best.pt")
            (out / "best_val_metrics.json").write_text(json.dumps(res, indent=1))
        else:
            bad += 1
            if bad >= args.patience:
                break
    (out / "history.json").write_text(json.dumps(dict(args={k: str(v) for k, v in vars(args).items()}, history=hist), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
