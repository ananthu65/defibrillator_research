#!/usr/bin/env python3
"""Train/validate YOLOv8n/s/m/x or RT-DETR on the ARTS object dataset (Ultralytics).

Every model uses the same data.yaml, split, image size, seed and patience so
comparisons are fair.  The test split is never used here unless
``--final-test`` is passed with an already-selected checkpoint.

Examples (Linux, from the extracted training-kit folder):
  python object/train_ultralytics.py --data ../ARTS_YOLO_Objects_v1/object_detection/data.yaml \
      --model yolov8s.pt --name yolov8s_arts_v1 --device 0
  python object/train_ultralytics.py --data .../data.yaml --model rtdetr-l.pt --name rtdetr_l_arts_v1
  python object/train_ultralytics.py --data .../data.yaml --final-test --weights runs/yolov8s_arts_v1/weights/best.pt
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.arts_labels import check_data_yaml  # noqa: E402

DEFAULTS = dict(imgsz=640, epochs=100, patience=20, seed=42, deterministic=True, batch=16, workers=4)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--model", default="yolov8n.pt",
                    help="yolov8{n,s,m,x}.pt, rtdetr-{l,x}.pt, or a .yaml for random init (smoke tests)")
    ap.add_argument("--name", default=None)
    ap.add_argument("--project", type=Path, default=Path("runs/object"))
    ap.add_argument("--device", default="0")
    ap.add_argument("--epochs", type=int, default=DEFAULTS["epochs"])
    ap.add_argument("--batch", type=int, default=DEFAULTS["batch"])
    ap.add_argument("--imgsz", type=int, default=DEFAULTS["imgsz"])
    ap.add_argument("--workers", type=int, default=DEFAULTS["workers"])
    ap.add_argument("--patience", type=int, default=DEFAULTS["patience"])
    ap.add_argument("--fraction", type=float, default=1.0, help="train on a fraction (smoke tests only)")
    ap.add_argument("--allow-cpu", action="store_true", help="permit CPU (smoke tests only)")
    ap.add_argument("--final-test", action="store_true", help="evaluate --weights on the fixed test split")
    ap.add_argument("--weights", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    check_data_yaml(args.data)
    os.environ.setdefault("MPLBACKEND", "Agg")
    name = args.name or Path(args.model).stem + "_arts_v1"
    cfg = dict(data=str(args.data.resolve()), epochs=args.epochs, batch=args.batch, imgsz=args.imgsz,
               workers=args.workers, device=args.device, seed=DEFAULTS["seed"], deterministic=True,
               patience=args.patience, project=str(args.project.resolve()), name=name, exist_ok=False,
               fraction=args.fraction, plots=True)
    if args.dry_run:
        print(json.dumps(dict(model=args.model, **cfg), indent=2))
        return 0
    import torch
    from ultralytics import RTDETR, YOLO, settings
    for key in ("sync", "hub", "clearml", "comet", "dvc", "mlflow", "neptune", "raytune", "wandb"):
        try:
            settings.update({key: False})
        except Exception:
            pass
    if not torch.cuda.is_available() and not args.allow_cpu:
        raise SystemExit("No CUDA GPU visible; refusing accidental CPU training (use --allow-cpu for smoke tests).")
    if args.allow_cpu and not torch.cuda.is_available():
        cfg["device"] = "cpu"
    # Look at the whole path: a trained RT-DETR checkpoint is ".../rtdetr_l_arts_v1/weights/best.pt".
    cls = RTDETR if "rtdetr" in str(args.weights or args.model).lower() else YOLO
    if args.final_test:
        if not args.weights:
            raise SystemExit("--final-test needs --weights (the checkpoint selected on validation)")
        model = cls(str(args.weights))
        metrics = model.val(data=cfg["data"], split="test", imgsz=args.imgsz, batch=args.batch,
                            device=cfg["device"], project=cfg["project"], name=name + "_TEST")
        print(json.dumps(dict(map50=metrics.box.map50, map50_95=metrics.box.map), indent=2))
        return 0
    model = cls(args.model)
    model.train(**cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
