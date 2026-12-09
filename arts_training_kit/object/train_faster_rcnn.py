#!/usr/bin/env python3
"""Faster R-CNN (torchvision) baseline on the ARTS COCO export.

COCO category_id = frozen class id + 1 (0 is background in torchvision).
Images are read from the YOLO package (``--image-root`` = the extracted
``object_detection`` folder); the COCO package holds annotations only.

  python object/train_faster_rcnn.py --coco-dir .../coco_detection/annotations \
      --image-root .../object_detection --epochs 24 --device cuda
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.arts_labels import OBJECT_CLASSES  # noqa: E402

import numpy as np
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset


class CocoDetection(Dataset):
    def __init__(self, ann_file: Path, image_root: Path, train: bool, limit: int | None = None):
        data = json.loads(Path(ann_file).read_text(encoding="utf-8"))
        self.root = Path(image_root)
        self.images = data["images"][:limit] if limit else data["images"]
        by_img = {}
        for a in data["annotations"]:
            by_img.setdefault(a["image_id"], []).append(a)
        self.anns = by_img
        self.train = train
        self.categories = data["categories"]

    def __len__(self):
        return len(self.images)

    def __getitem__(self, i):
        import torchvision.transforms.functional as F
        info = self.images[i]
        img = Image.open(self.root / info["file_name"]).convert("RGB")
        boxes, labels = [], []
        for a in self.anns.get(info["id"], []):
            x, y, w, h = a["bbox"]
            if w >= 1 and h >= 1:
                boxes.append([x, y, x + w, y + h])
                labels.append(a["category_id"])
        img = F.to_tensor(img)  # no horizontal flip: left/right placement carries meaning
        target = dict(boxes=torch.tensor(boxes, dtype=torch.float32).reshape(-1, 4),
                      labels=torch.tensor(labels, dtype=torch.int64), image_id=info["id"])
        return img, target


def collate(batch):
    return tuple(zip(*batch))


@torch.no_grad()
def evaluate(model, loader, ann_file, device, limit_ids=None):
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval
    model.eval()
    results, ids = [], []
    for imgs, targets in loader:
        out = model([im.to(device) for im in imgs])
        for o, t in zip(out, targets):
            ids.append(t["image_id"])
            for b, s, l in zip(o["boxes"].cpu().numpy(), o["scores"].cpu().numpy(), o["labels"].cpu().numpy()):
                results.append(dict(image_id=t["image_id"], category_id=int(l),
                                    bbox=[float(b[0]), float(b[1]), float(b[2] - b[0]), float(b[3] - b[1])],
                                    score=float(s)))
    if not results:
        return dict(map50_95=0.0, map50=0.0)
    gt = COCO(str(ann_file))
    dt = gt.loadRes(results)
    ev = COCOeval(gt, dt, "bbox")
    ev.params.imgIds = ids
    ev.evaluate(); ev.accumulate(); ev.summarize()
    return dict(map50_95=float(ev.stats[0]), map50=float(ev.stats[1]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--coco-dir", type=Path, required=True)
    ap.add_argument("--image-root", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path("runs/object/faster_rcnn_arts_v1"))
    ap.add_argument("--epochs", type=int, default=24)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=0.02)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--no-pretrained", action="store_true", help="random init (offline smoke tests)")
    ap.add_argument("--limit", type=int, default=None, help="use only N images per split (smoke tests)")
    ap.add_argument("--max-steps", type=int, default=None)
    ap.add_argument("--final-test", type=Path, default=None, help="checkpoint to evaluate on the fixed test split")
    args = ap.parse_args()
    import torchvision
    from torchvision.models.detection import fasterrcnn_resnet50_fpn_v2
    from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
    torch.manual_seed(42); random.seed(42); np.random.seed(42)
    device = torch.device(args.device if torch.cuda.is_available() or args.device == "cpu" else "cpu")
    weights = None if args.no_pretrained else "DEFAULT"
    model = fasterrcnn_resnet50_fpn_v2(weights=weights, weights_backbone=None if args.no_pretrained else "DEFAULT")
    model.roi_heads.box_predictor = FastRCNNPredictor(model.roi_heads.box_predictor.cls_score.in_features, 8)
    model.to(device)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.final_test:
        model.load_state_dict(torch.load(args.final_test, map_location=device))
        ds = CocoDetection(args.coco_dir / "instances_test.json", args.image_root, False, args.limit)
        dl = DataLoader(ds, batch_size=args.batch, num_workers=args.workers, collate_fn=collate)
        print(evaluate(model, dl, args.coco_dir / "instances_test.json", device))
        return 0
    tr = CocoDetection(args.coco_dir / "instances_train.json", args.image_root, True, args.limit)
    va = CocoDetection(args.coco_dir / "instances_val.json", args.image_root, False, args.limit)
    names = [c["name"] for c in sorted(tr.categories, key=lambda c: c["id"])]
    if tuple(names) != OBJECT_CLASSES or [c["id"] for c in tr.categories] != list(range(1, 8)):
        raise SystemExit(f"COCO categories {names} differ from the frozen mapping")
    tl = DataLoader(tr, batch_size=args.batch, shuffle=True, num_workers=args.workers, collate_fn=collate)
    vl = DataLoader(va, batch_size=args.batch, num_workers=args.workers, collate_fn=collate)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.SGD(params, lr=args.lr, momentum=0.9, weight_decay=1e-4)
    total = args.epochs * max(1, len(tl))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 500) * 0.5 * (1 + math.cos(math.pi * s / total)))
    best, step = -1.0, 0
    log = []
    for epoch in range(args.epochs):
        model.train()
        t0 = time.time()
        for imgs, targets in tl:
            imgs = [i.to(device) for i in imgs]
            targets = [{k: (v.to(device) if torch.is_tensor(v) else v) for k, v in t.items()} for t in targets]
            loss = sum(model(imgs, targets).values())
            opt.zero_grad(); loss.backward(); opt.step(); sched.step()
            step += 1
            if args.max_steps and step >= args.max_steps:
                break
        m = evaluate(model, vl, args.coco_dir / "instances_val.json", device)
        log.append(dict(epoch=epoch, loss=float(loss), seconds=round(time.time() - t0, 1), **m))
        print(log[-1], flush=True)
        torch.save(model.state_dict(), args.out / "last.pt")
        if m["map50_95"] > best:
            best = m["map50_95"]
            torch.save(model.state_dict(), args.out / "best.pt")
        if args.max_steps and step >= args.max_steps:
            break
    (args.out / "history.json").write_text(json.dumps(log, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
