"""Semantic-consistency aid for the historical ``learner_hand`` class.

Produces contact sheets of randomly sampled train/val ``learner_hand`` crops
(test images are never shown) and box statistics per annotation source, so
a person can judge whether boxes enclose the gel bottle, the hand, or both.
Writes reports/learner_hand_review/{sheet_*.jpg, box_stats.csv, summary.json}.
"""
from __future__ import annotations

import argparse
import random
import statistics
from collections import defaultdict
from pathlib import Path

from annotation.arts_ready import common as C


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--per-sheet", type=int, default=48)
    ap.add_argument("--sheets", type=int, default=3)
    args = ap.parse_args()
    from PIL import Image, ImageDraw
    od = args.out / "datasets" / "object_detection"
    man = [r for r in C.read_csv(od / "dataset_manifest.csv") if r["split"] in ("train", "val")]
    sources = {r["canonical_task_id"]: r.get("annotation_source", "") for r in C.read_csv(args.out / "reports" / "recording_summary.csv")}
    lid = C.OBJECT_TO_ID["learner_hand"]
    boxes, stats = [], defaultdict(list)
    for r in man:
        if "learner_hand" not in r["classes"]:
            continue
        for line in (od / r["label"]).read_text().splitlines():
            c, x, y, w, h = line.split()
            if int(c) == lid:
                W, H = int(r["width"]), int(r["height"])
                boxes.append((r, float(x), float(y), float(w), float(h)))
                src = sources.get(r["canonical_task_id"], "")
                stats[src].append((float(w) * W, float(h) * H, float(w) * float(h)))
    rng = random.Random(7)
    rng.shuffle(boxes)
    dest = args.out / "reports" / "learner_hand_review"
    dest.mkdir(parents=True, exist_ok=True)
    tile = 160
    for s in range(args.sheets):
        chunk = boxes[s * args.per_sheet:(s + 1) * args.per_sheet]
        if not chunk:
            break
        cols = 8
        sheet = Image.new("RGB", (cols * tile, ((len(chunk) + cols - 1) // cols) * (tile + 14)), (30, 30, 30))
        d = ImageDraw.Draw(sheet)
        for k, (r, x, y, w, h) in enumerate(chunk):
            with Image.open(od / r["image"]) as im:
                W, H = im.size
                m = 0.25
                box = (max(0, (x - w / 2 - w * m) * W), max(0, (y - h / 2 - h * m) * H),
                       min(W, (x + w / 2 + w * m) * W), min(H, (y + h / 2 + h * m) * H))
                crop = im.crop(box)
                crop.thumbnail((tile, tile))
                bx, by = (k % cols) * tile, (k // cols) * (tile + 14)
                sheet.paste(crop, (bx, by))
                # inner annotated box
                sx, sy = crop.width / (box[2] - box[0]), crop.height / (box[3] - box[1])
                d.rectangle([bx + ((x - w / 2) * W - box[0]) * sx, by + ((y - h / 2) * H - box[1]) * sy,
                             bx + ((x + w / 2) * W - box[0]) * sx, by + ((y + h / 2) * H - box[1]) * sy],
                            outline=(255, 200, 0), width=2)
                d.text((bx + 2, by + tile + 1), f"{r['canonical_task_id']} f{r['frame_index']}", fill=(220, 220, 220))
        sheet.save(dest / f"sheet_{s+1}.jpg", quality=88)
    rows = []
    for src, v in sorted(stats.items()):
        rows.append(dict(annotation_source=src or "?", boxes=len(v),
                         median_w_px=round(statistics.median(a for a, _, _ in v), 1),
                         median_h_px=round(statistics.median(b for _, b, _ in v), 1),
                         median_area_fraction=round(statistics.median(c for _, _, c in v), 5),
                         median_aspect_w_over_h=round(statistics.median(a / b for a, b, _ in v if b), 3)))
    C.write_csv(dest / "box_stats.csv", rows)
    C.write_json(dest / "summary.json", dict(train_val_boxes=len(boxes), sheets=min(args.sheets, (len(boxes) + args.per_sheet - 1) // args.per_sheet),
                                            note="Train/val only. Judge visually whether boxes enclose bottle, hand, or both; do not rename the class."))
    print(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
