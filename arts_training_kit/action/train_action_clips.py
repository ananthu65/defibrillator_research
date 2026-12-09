#!/usr/bin/env python3
"""Multi-label clip classifier baseline: R(2+1)D-18 (Kinetics-400) + sigmoid head.

Trains on event-centred and background-candidate clips with masked BCE
(ignored entries never contribute), optional per-class pos_weight and a
rarity-weighted sampler.  Model selection uses validation masked mAP only.

  python action/train_action_clips.py --data-root .../action_recognition --frames 16 --span-s 2.0 \
      --epochs 40 --batch 16 --device cuda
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
from torch.utils.data import DataLoader, WeightedRandomSampler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from action.arts_action_data import ClipDataset  # noqa: E402
from action.metrics import masked_average_precision, mean_defined  # noqa: E402
from common.arts_labels import ACTION_CLASSES  # noqa: E402


def build_model(pretrained: bool, arch: str = "r2plus1d_18") -> nn.Module:
    import torchvision.models.video as vm
    if arch == "r2plus1d_18":
        model = vm.r2plus1d_18(weights=vm.R2Plus1D_18_Weights.KINETICS400_V1 if pretrained else None)
    elif arch == "r3d_18":
        model = vm.r3d_18(weights=vm.R3D_18_Weights.KINETICS400_V1 if pretrained else None)
    else:
        raise ValueError(arch)
    model.fc = nn.Sequential(nn.Dropout(0.5), nn.Linear(model.fc.in_features, len(ACTION_CLASSES)))
    return model


@torch.no_grad()
def predict(model, loader, device):
    model.eval()
    S, T, M = [], [], []
    for x, y, m in loader:
        with torch.autocast(device_type=device.type, enabled=device.type == "cuda"):
            S.append(torch.sigmoid(model(x.to(device))).float().cpu().numpy())
        T.append(y.numpy()); M.append(m.numpy())
    return np.concatenate(S), np.concatenate(T), np.concatenate(M)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path("runs/action/r2plus1d18_clips"))
    ap.add_argument("--arch", default="r2plus1d_18", choices=["r2plus1d_18", "r3d_18"])
    ap.add_argument("--frames", type=int, default=16)
    ap.add_argument("--span-s", type=float, default=2.0)
    ap.add_argument("--size", type=int, default=112)
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--mask-key", default="mask", choices=["mask", "mask_strict"])
    ap.add_argument("--pos-weight", action="store_true", help="per-class pos_weight = neg/pos (clipped to 10)")
    ap.add_argument("--balanced-sampler", action="store_true", help="oversample clips with rare positives")
    ap.add_argument("--no-pretrained", action="store_true")
    ap.add_argument("--limit", type=int, default=None, help="clips per split (smoke tests)")
    ap.add_argument("--max-steps", type=int, default=None)
    ap.add_argument("--patience", type=int, default=10)
    ap.add_argument("--final-test", type=Path, default=None, help="checkpoint to score on the fixed test split")
    args = ap.parse_args()
    torch.manual_seed(42); random.seed(42); np.random.seed(42)
    device = torch.device(args.device if (args.device == "cpu" or torch.cuda.is_available()) else "cpu")
    args.out.mkdir(parents=True, exist_ok=True)
    common = dict(frames=args.frames, span_s=args.span_s, size=args.size, mask_key=args.mask_key, limit=args.limit)
    model = build_model(not args.no_pretrained, args.arch).to(device)
    if args.final_test:
        model.load_state_dict(torch.load(args.final_test, map_location=device))
        te = ClipDataset(args.data_root, "test", train=False, **common)
        s, t, m = predict(model, DataLoader(te, batch_size=args.batch, num_workers=args.workers), device)
        ap_ = masked_average_precision(s, t, m)
        print(json.dumps(dict(test_mAP=mean_defined(ap_), per_class=dict(zip(ACTION_CLASSES, ap_))), indent=1))
        return 0
    tr = ClipDataset(args.data_root, "train", train=True, **common)
    va = ClipDataset(args.data_root, "val", train=False, **common)
    Y, Mk = tr.targets(), tr.masks()
    pos = (Y * Mk).sum(0)
    neg = ((1 - Y) * Mk).sum(0)
    pw = torch.tensor(np.clip(neg / np.maximum(pos, 1), 1, 10), dtype=torch.float32, device=device) if args.pos_weight else None
    crit = nn.BCEWithLogitsLoss(reduction="none", pos_weight=pw)
    if args.balanced_sampler:
        freq = np.maximum(pos, 1)
        w = np.array([max([1.0 / freq[c] for c in np.flatnonzero(y)] or [1.0 / max(1, len(Y))]) for y in Y])
        sampler = WeightedRandomSampler(torch.tensor(w, dtype=torch.double), num_samples=len(tr), replacement=True)
        tl = DataLoader(tr, batch_size=args.batch, sampler=sampler, num_workers=args.workers, drop_last=True)
    else:
        tl = DataLoader(tr, batch_size=args.batch, shuffle=True, num_workers=args.workers, drop_last=len(tr) > args.batch)
    vl = DataLoader(va, batch_size=args.batch, num_workers=args.workers)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.05)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, args.epochs))
    scaler = torch.amp.GradScaler(enabled=device.type == "cuda")
    best, bad, step, hist = -1.0, 0, 0, []
    for epoch in range(args.epochs):
        model.train()
        t0, losses = time.time(), []
        for x, y, m in tl:
            x, y, m = x.to(device), y.to(device), m.to(device)
            with torch.autocast(device_type=device.type, enabled=device.type == "cuda"):
                logits = model(x)
            loss = (crit(logits.float(), y) * m).sum() / m.sum().clamp(min=1)
            opt.zero_grad(); scaler.scale(loss).backward(); scaler.step(opt); scaler.update()
            losses.append(float(loss)); step += 1
            if args.max_steps and step >= args.max_steps:
                break
        sched.step()
        s, t, mm = predict(model, vl, device)
        aps = masked_average_precision(s, t, mm)
        val_map = mean_defined(aps) or 0.0
        hist.append(dict(epoch=epoch, train_loss=float(np.mean(losses)) if losses else None, val_mAP=val_map,
                         val_ap=dict(zip(ACTION_CLASSES, aps)), seconds=round(time.time() - t0, 1)))
        print(json.dumps(hist[-1]), flush=True)
        torch.save(model.state_dict(), args.out / "last.pt")
        if val_map > best:
            best, bad = val_map, 0
            torch.save(model.state_dict(), args.out / "best.pt")
        else:
            bad += 1
        if bad >= args.patience or (args.max_steps and step >= args.max_steps):
            break
    (args.out / "history.json").write_text(json.dumps(dict(args={k: str(v) for k, v in vars(args).items()},
                                                            history=hist), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
