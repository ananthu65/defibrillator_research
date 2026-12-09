#!/usr/bin/env python3
"""Verify extracted ARTS v1 packages (run on the server after unzipping).

  python tools/verify_extracted.py --root "$ARTS_DATA" [--deep]

Checks JSON/YAML validity, frozen class/action mappings, YOLO image/label
pairing and normalised coordinates, COCO<->YOLO consistency, action
videos/timestamps/clips and multi-hot vectors, split leakage across every
package, and Linux path portability. ``--deep`` also decodes every proxy video
and clip to confirm frame counts. Exit code 0 = all checks passed.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.arts_labels import ACTION_CLASSES, OBJECT_CLASSES  # noqa: E402

DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/](?:Users|Personal|ARTS)", re.I)


class Report:
    def __init__(self):
        self.checks, self.failures = {}, []

    def check(self, name, ok, detail=""):
        self.checks[name] = dict(ok=bool(ok), detail=detail)
        if not ok:
            self.failures.append(f"{name}: {detail}")


def read_csv(p):
    with open(p, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--deep", action="store_true")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    R = Report()
    root = args.root
    od, coco, ar, um = root / "object_detection", root / "coco_detection", root / "action_recognition", root / "unified_multitask"
    # ---------- portability & JSON/YAML ----------
    bad_names, text_drive, json_bad, names_lower = [], [], [], Counter()
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        names_lower[rel.lower()] += 1
        if not re.fullmatch(r"[A-Za-z0-9_./+\-]+", rel) or len(p.name) > 200:
            bad_names.append(rel)
        if p.is_file() and p.suffix in (".json", ".yaml", ".yml", ".csv", ".md", ".txt", ".py", ".sh", ".jsonl"):
            text = p.read_text(encoding="utf-8", errors="replace")
            if DRIVE.search(text):
                text_drive.append(rel)
            if p.suffix == ".json":
                try:
                    json.loads(text)
                except Exception as exc:
                    json_bad.append(f"{rel}: {exc}")
    R.check("linux_safe_file_names", not bad_names, bad_names[:10])
    R.check("no_case_insensitive_collisions", all(v == 1 for v in names_lower.values()),
            [k for k, v in names_lower.items() if v > 1][:10])
    R.check("no_windows_drive_paths_in_text", not text_drive, text_drive[:10])
    R.check("all_json_parse", not json_bad, json_bad[:5])
    split_of = {r["canonical_task_id"]: r["split"] for r in read_csv(next(root.rglob("split_manifest.csv")))}
    set_of = {r["canonical_task_id"]: r["recording_set"] for r in read_csv(next(root.rglob("split_manifest.csv")))}
    seen_split = defaultdict(set)
    # ---------- YOLO ----------
    if od.exists():
        import yaml
        for y in ("data.yaml", "data_strict.yaml"):
            d = yaml.safe_load(open(od / y, encoding="utf-8"))
            names = [d["names"][i] for i in range(len(d["names"]))]
            R.check(f"{y}_class_mapping", tuple(names) == OBJECT_CLASSES and d.get("nc") == 7, names)
            R.check(f"{y}_relative_paths", "path" not in d and not any(str(d[k]).startswith("/") for k in ("train", "val", "test")))
        problems, orphans, n_img, n_box = [], [], 0, 0
        per_split_box = Counter()
        for split in ("train", "val", "test"):
            imgs = {p.stem for p in (od / "images" / split).glob("*.jpg")}
            labs = {p.stem for p in (od / "labels" / split).glob("*.txt")}
            orphans += [f"{split}/{s} (no label)" for s in imgs - labs] + [f"{split}/{s} (no image)" for s in labs - imgs]
            n_img += len(imgs)
            for s in labs:
                vid = s.rsplit("_f", 1)[0]
                seen_split[vid].add(("object", split))
                if split_of.get(vid) != split:
                    problems.append(f"{split}/{s}: split manifest says {split_of.get(vid)}")
                for k, line in enumerate((od / "labels" / split / f"{s}.txt").read_text().splitlines()):
                    p = line.split()
                    try:
                        c, x, y_, w, h = int(p[0]), *map(float, p[1:])
                        ok = len(p) == 5 and 0 <= c < 7 and w > 0 and h > 0 and \
                            x - w / 2 >= -1e-6 and x + w / 2 <= 1 + 1e-6 and y_ - h / 2 >= -1e-6 and y_ + h / 2 <= 1 + 1e-6
                    except Exception:
                        ok = False
                    if not ok:
                        problems.append(f"{split}/{s}:{k}: {line}")
                    n_box += 1
                    per_split_box[split] += 1
            for txt in (f"{split}_strict.txt",):
                if (od / txt).exists():
                    missing = [l for l in (od / txt).read_text().splitlines() if l and not (od / l).exists()]
                    R.check(f"{txt}_paths_exist", not missing, missing[:5])
        R.check("yolo_image_label_pairs", not orphans, orphans[:10])
        R.check("yolo_label_lines_valid", not problems, problems[:10])
        man = read_csv(od / "dataset_manifest.csv")
        R.check("yolo_manifest_matches_files", len(man) == n_img, f"manifest={len(man)} images={n_img}")
        R.checks["yolo_counts"] = dict(ok=True, detail=dict(images=n_img, boxes=n_box, per_split=dict(per_split_box)))
        if args.deep:
            from PIL import Image
            bad = []
            for r in man:
                with Image.open(od / r["image"]) as im:
                    if im.size != (int(r["width"]), int(r["height"])):
                        bad.append(r["image"])
            R.check("yolo_image_sizes_match_manifest", not bad, bad[:5])
        # ---------- COCO ----------
        if coco.exists():
            for split in ("train", "val", "test"):
                d = json.loads((coco / "annotations" / f"instances_{split}.json").read_text())
                cats = [c["name"] for c in sorted(d["categories"], key=lambda c: c["id"])]
                R.check(f"coco_{split}_categories", tuple(cats) == OBJECT_CLASSES and
                        [c["id"] for c in d["categories"]] == list(range(1, 8)))
                missing = [i["file_name"] for i in d["images"] if not (od / i["file_name"]).exists()]
                R.check(f"coco_{split}_images_exist", not missing, missing[:5])
                R.check(f"coco_{split}_box_count_equals_yolo", len(d["annotations"]) == per_split_box[split],
                        f"coco={len(d['annotations'])} yolo={per_split_box[split]}")
                ids = {i["id"] for i in d["images"]}
                R.check(f"coco_{split}_annotation_image_ids", all(a["image_id"] in ids for a in d["annotations"]))
    # ---------- actions ----------
    if ar.exists():
        labels = json.loads((ar / "action_labels.json").read_text())
        R.check("action_label_mapping", [a["name"] for a in labels["actions"]] == list(ACTION_CLASSES) and
                [a["id"] for a in labels["actions"]] == list(range(8)))
        missing, badvec, counts = [], [], Counter()
        for split in ("train", "val", "test"):
            d = json.loads((ar / "annotations" / f"{split}.json").read_text())
            for v in d["videos"]:
                seen_split[v["video_id"]].add(("action", split))
                for rel in (v["proxy_path"], v["timestamps_path"]):
                    if not (ar / rel).exists():
                        missing.append(rel)
                if split_of.get(v["video_id"]) != split:
                    badvec.append(f"{v['video_id']} split mismatch")
                for e in v["events"]:
                    if ACTION_CLASSES[e["action_id"]] != e["action"] or not 0 <= e["frame_index"] < v["frames"]:
                        badvec.append(f"{v['video_id']} event {e}")
                    counts[(split, e["action"])] += 1
                if args.deep:
                    import cv2
                    cap = cv2.VideoCapture(str(ar / v["proxy_path"]))
                    n = 0
                    while cap.grab():
                        n += 1
                    ts = read_csv(ar / v["timestamps_path"])
                    if n != v["frames"] or len(ts) != v["frames"]:
                        badvec.append(f"{v['video_id']}: decoded {n}, timestamps {len(ts)}, expected {v['frames']}")
            for c in d["clips"]:
                if not (ar / c["clip_path"]).exists():
                    missing.append(c["clip_path"])
                mh, mk = c["multi_hot"], c["mask"]
                if len(mh) != 8 or set(mh) - {0, 1} or len(mk) != 8 or set(mk) - {0, 1} or \
                        [ACTION_CLASSES[i] for i in range(8) if mh[i]] != c["labels"] or any(mh[i] and not mk[i] for i in range(8)):
                    badvec.append(c["clip_id"])
                if c["split"] != split or split_of.get(c["video_id"]) != split:
                    badvec.append(f"{c['clip_id']} split")
                if args.deep:
                    import cv2
                    cap = cv2.VideoCapture(str(ar / c["clip_path"]))
                    n = 0
                    while cap.grab():
                        n += 1
                    if n != c["clip_frames"]:
                        badvec.append(f"{c['clip_id']}: decoded {n} != {c['clip_frames']}")
        R.check("action_media_exist", not missing, missing[:10])
        R.check("action_vectors_and_events_valid", not badvec, badvec[:10])
        R.checks["action_event_counts"] = dict(ok=True, detail={f"{s}:{a}": n for (s, a), n in sorted(counts.items())})
    # ---------- unified ----------
    if um.exists():
        st = json.loads((um / "streams.json").read_text())
        R.check("unified_streams_have_gt_observations",
                all((root / s["ground_truth_observations"]).exists() for s in st["streams"]))
        fl = read_csv(um / "frame_links.csv")
        R.check("unified_frame_links_resolve", all((root / r["image"]).exists() for r in fl[:: max(1, len(fl) // 500)]))
        for s in st["streams"]:
            seen_split[s["video_id"]].add(("unified", s["split"]))
        gt_bad = []
        for p in list((um / "ground_truth_observations").glob("*.json"))[:50]:
            d = json.loads(p.read_text())
            if d["schema"] != "arts-observations-v1.0" or any(a["origin"] != "human_annotation" or a["confidence"] is not None
                                                              for a in d["action_predictions"] + d["object_detections"]):
                gt_bad.append(p.name)
        R.check("ground_truth_not_labelled_as_predictions", not gt_bad, gt_bad[:5])
    # ---------- leakage ----------
    leaks = {v: sorted(s) for v, s in seen_split.items() if len({x[1] for x in s}) > 1}
    R.check("no_video_in_multiple_splits_across_packages", not leaks, list(leaks.items())[:5])
    set_split = defaultdict(set)
    for v, s in seen_split.items():
        for _, sp in s:
            set_split[set_of.get(v, v)].add(sp)
    bad_sets = {k: sorted(v) for k, v in set_split.items() if len(v) > 1}
    R.check("no_recording_set_in_multiple_splits", not bad_sets, bad_sets)
    out = dict(passed=not R.failures, failures=R.failures, checks=R.checks)
    text = json.dumps(out, indent=1, default=str)
    if args.out:
        Path(args.out).write_text(text)
    print(text[:6000])
    return 0 if not R.failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
