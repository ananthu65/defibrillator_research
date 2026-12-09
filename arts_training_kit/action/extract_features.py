#!/usr/bin/env python3
"""Extract per-frame visual features from the ARTS proxy videos.

Backbones:
  resnet18 / resnet50      ImageNet torchvision CNN, global-average pooled
  yolo                     backbone (layers 0-9, up to SPPF) of an ARTS YOLOv8
                           checkpoint, global-average pooled - the shared-backbone
                           bridge towards a unified detector+action model
--with-detections additionally stores a 35-d object-evidence vector per frame
(for each of the 7 classes: top confidence, cx, cy, w, h normalised) from the
same YOLO checkpoint.

Output: <data-root>/features/<name>/<video_id>.npy (float16, frames x dims) + meta.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from action.arts_action_data import load_split, read_frames  # noqa: E402
from common.arts_labels import OBJECT_CLASSES  # noqa: E402

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], np.float32)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


class TorchvisionCNN:
    def __init__(self, arch: str, device, pretrained: bool):
        import torchvision.models as tm
        weights = {"resnet18": tm.ResNet18_Weights.IMAGENET1K_V1, "resnet50": tm.ResNet50_Weights.IMAGENET1K_V2}[arch]
        m = getattr(tm, arch)(weights=weights if pretrained else None)
        m.fc = torch.nn.Identity()
        self.m, self.device = m.eval().to(device), device

    @torch.no_grad()
    def __call__(self, frames: list[np.ndarray]) -> np.ndarray:
        h, w = frames[0].shape[:2]
        s = 224 / min(h, w)
        size = (round(w * s), round(h * s))
        arr = np.stack([cv2.resize(f, size, interpolation=cv2.INTER_AREA) for f in frames]).astype(np.float32) / 255
        arr = (arr - IMAGENET_MEAN) / IMAGENET_STD
        x = torch.from_numpy(arr).permute(0, 3, 1, 2).to(self.device)
        return self.m(x).float().cpu().numpy()


class YoloBackbone:
    def __init__(self, weights: Path, device):
        from ultralytics import YOLO
        self.yolo = YOLO(str(weights))
        self.net = self.yolo.model.to(device).eval()
        self.layers = list(self.net.model)[:10]
        if any(getattr(l, "f", -1) != -1 for l in self.layers):
            raise RuntimeError("Unexpected YOLO backbone routing; expected sequential layers 0-9")
        names = self.yolo.names
        names = [names[i] for i in range(len(names))]
        if tuple(names) != OBJECT_CLASSES:
            raise ValueError(f"checkpoint classes {names} != frozen {OBJECT_CLASSES} (v1 checkpoints use another order)")
        self.device = device

    @torch.no_grad()
    def __call__(self, frames):
        h, w = frames[0].shape[:2]
        H, W = (h + 31) // 32 * 32, (w + 31) // 32 * 32
        arr = np.zeros((len(frames), H, W, 3), np.float32)
        for i, f in enumerate(frames):
            arr[i, :h, :w] = f / 255.0
        x = torch.from_numpy(arr).permute(0, 3, 1, 2).to(self.device)
        x = x.half() if next(self.net.parameters()).dtype == torch.float16 else x
        for layer in self.layers:
            x = layer(x)
        return x.float().mean(dim=(2, 3)).cpu().numpy()

    def detections(self, frames, conf=0.05) -> np.ndarray:
        out = np.zeros((len(frames), 35), np.float32)
        res = self.yolo.predict([f[:, :, ::-1] for f in frames], conf=conf, verbose=False, imgsz=640,
                                device=self.device)
        for i, r in enumerate(res):
            if r.boxes is None or len(r.boxes) == 0:
                continue
            b = r.boxes
            xywhn, cls, cf = b.xywhn.cpu().numpy(), b.cls.cpu().numpy().astype(int), b.conf.cpu().numpy()
            for c in range(7):
                k = np.flatnonzero(cls == c)
                if len(k):
                    j = k[np.argmax(cf[k])]
                    out[i, c * 5:(c + 1) * 5] = [cf[j], *xywhn[j]]
        return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--backbone", default="resnet18", choices=["resnet18", "resnet50", "yolo"])
    ap.add_argument("--yolo-weights", type=Path, default=None)
    ap.add_argument("--with-detections", action="store_true")
    ap.add_argument("--name", default=None)
    ap.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--no-pretrained", action="store_true")
    ap.add_argument("--limit-videos", type=int, default=None)
    args = ap.parse_args()
    device = torch.device(args.device if (args.device == "cpu" or torch.cuda.is_available()) else "cpu")
    if args.backbone == "yolo":
        if not args.yolo_weights:
            raise SystemExit("--yolo-weights is required for the yolo backbone")
        net = YoloBackbone(args.yolo_weights, device)
        wsha = sha256(args.yolo_weights)
    else:
        net = TorchvisionCNN(args.backbone, device, not args.no_pretrained)
        wsha = None
    name = args.name or (args.backbone if args.backbone != "yolo" else f"yolo_{args.yolo_weights.stem}")
    out = args.data_root / "features" / name
    out.mkdir(parents=True, exist_ok=True)
    det_out = args.data_root / "features" / (name + "_detections") if args.with_detections else None
    if det_out:
        det_out.mkdir(parents=True, exist_ok=True)
    dims = None
    for split in args.splits:
        vids = load_split(args.data_root, split)["videos"][: args.limit_videos or None]
        for v in vids:
            target = out / f"{v['video_id']}.npy"
            if target.exists() and (not det_out or (det_out / f"{v['video_id']}.npy").exists()):
                continue
            frames = read_frames(args.data_root / v["proxy_path"])
            order = [frames[i] for i in range(len(frames))]
            if len(order) != v["frames"]:
                raise RuntimeError(f"{v['video_id']}: decoded {len(order)} frames, expected {v['frames']}")
            feats, dets = [], []
            for i in range(0, len(order), args.batch):
                chunk = order[i:i + args.batch]
                feats.append(net(chunk))
                if det_out:
                    dets.append(net.detections(chunk))
            f = np.concatenate(feats).astype(np.float16)
            dims = f.shape[1]
            np.save(target, f)
            if det_out:
                np.save(det_out / f"{v['video_id']}.npy", np.concatenate(dets).astype(np.float16))
            print(f"{split} {v['video_id']} {f.shape}", flush=True)
    meta = dict(backbone=args.backbone, weights_sha256=wsha, dims=dims, input="proxy video (320 px short side), every frame",
                pretrained=not args.no_pretrained)
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    if det_out:
        (det_out / "meta.json").write_text(json.dumps(dict(meta, dims=35, layout="per class: conf,cx,cy,w,h (normalised)",
                                                           classes=list(OBJECT_CLASSES)), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
