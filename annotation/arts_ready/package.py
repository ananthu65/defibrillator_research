"""Write package READMEs and create the server-ready ZIP archives.

Each ZIP holds one top-level folder with POSIX relative paths only, so all
archives can be extracted side by side into one directory on Linux:

  ARTS_YOLO_Objects_v1.zip        -> object_detection/
  ARTS_COCO_Detection_v1.zip      -> coco_detection/      (annotations; images from the YOLO package)
  ARTS_Action_Recognition_v1.zip  -> action_recognition/
  ARTS_Unified_Multitask_v1.zip   -> unified_multitask/   (manifests; media from the two packages above)
  ARTS_Training_Scripts_v1.zip    -> arts_training_kit/
  ARTS_Reports_v1.zip             -> reports/ + manifests/
"""
from __future__ import annotations

import argparse
import json
import shutil
import zipfile
from collections import Counter
from pathlib import Path

from annotation.arts_ready import common as C

KIT_SRC = Path(__file__).resolve().parents[2] / "arts_training_kit"
STORED = {".jpg", ".jpeg", ".png", ".mp4", ".npy", ".pt", ".zip"}

COMMON_README_TAIL = """
## Extract (Linux)

```bash
mkdir -p "$ARTS_DATA" && cd "$ARTS_DATA"      # e.g. a folder on your allocated project storage
for z in ARTS_*_v1.zip; do unzip -q -o "$z"; done
sha256sum -c SHA256SUMS.txt                    # run where the ZIPs and SHA256SUMS.txt are
```

All packages extract into sibling folders; cross-package references are relative
(`../object_detection/...`). No Windows drive paths are embedded.

## Dependencies

See `arts_training_kit/requirements.txt` (verified versions: Python 3.12/3.13, torch 2.7.1,
torchvision 0.22.1, ultralytics 8.4.60, opencv-python-headless, pycocotools).
"""


def write_readmes(out: Path) -> None:
    ds = out / "datasets"
    od, coco, ar, um = ds / "object_detection", ds / "coco_detection", ds / "action_recognition", ds / "unified_multitask"
    manifest = C.read_csv(od / "dataset_manifest.csv")
    dist = C.read_csv(out / "reports" / "class_distribution.csv")
    adist = C.read_csv(out / "reports" / "action_distribution.csv")
    split_summary = C.read_json(out / "manifests" / "split_summary.json")["splits"]
    leak = C.read_json(out / "manifests" / "leakage_audit.json")
    cross = C.read_json(out / "reports" / "object_crosscheck.json")
    labels = C.read_json(ar / "action_labels.json")
    img_rows = {s: sum(1 for r in manifest if r["split"] == s) for s in C.SPLITS}
    strict_rows = {s: sum(1 for r in manifest if r["split"] == s and r["in_strict_view"] == "True") for s in C.SPLITS}
    box_table = "| ID | Class | " + " | ".join(C.SPLITS) + " |\n|---:|---|" + "---:|" * 3 + "\n"
    for i, n in enumerate(C.OBJECT_CLASSES):
        vals = [next(d["boxes"] for d in dist if d["split"] == s and int(d["class_id"]) == i) for s in C.SPLITS]
        box_table += f"| {i} | `{n}` | " + " | ".join(vals) + " |\n"
    split_table = "| Split | Recording sets (GT/P) | Videos | Object images | Strict images |\n|---|---|---:|---:|---:|\n"
    for s in C.SPLITS:
        ss = split_summary[s]
        split_table += f"| {s} | {ss['recording_sets']} ({ss['gt_sets']}/{ss['p_sets']}) | {ss['object_detection_videos']} | {img_rows[s]} | {strict_rows[s]} |\n"
    (od / "README.md").write_text(f"""# ARTS object detection v1 (YOLO format)

Purpose: train/evaluate YOLOv8n/s/m/x and RT-DETR (Ultralytics) on seven frozen object classes.

## Folder structure

```
object_detection/
  images/{{train,val,test}}/<VIDEO>_f<FRAME>.jpg   native-resolution frames (FFmpeg MJPEG q3)
  labels/{{train,val,test}}/<VIDEO>_f<FRAME>.txt   YOLO: class cx cy w h (normalised)
  data.yaml            full approved view (default)
  data_strict.yaml     same, minus train/val frames flagged by the audit (train_strict.txt, val_strict.txt)
  dataset_manifest.csv per image: split, video, recording set, view, frame_index, timestamp_s, boxes, review flags
  geometry.jsonl       original outlines (polygons / rotated rectangles) per exported box, with provenance
  class_ids.json       frozen IDs and the remap from dataset v1
  split_manifest.csv   video-level split assignment (shared by every ARTS package)
```

## Frozen class IDs

{box_table}
`learner_hand` is a historical CVAT name; the user confirmed it marks the gel-bottle target.
It is not a generic hand detector. Class names are unchanged from CVAT.

## Data counts

{split_table}
Images and frame selection are identical to dataset v1 (17 Oct 2026); only class IDs were renumbered,
so YOLOv8n results on v1 remain comparable (metrics are invariant to the ID permutation).
Independent re-derivation from CVAT matched {cross['images_identical']}/{cross['images']} label files exactly
(details: reports/object_crosscheck.json).

Sampling policy (from v1): regular 5 FPS, every event frame +/-0.10 s, track boundaries and all
shock-symbol keyframes; empty label files are kept for frames with no active annotation.
Rotated rectangles and polygons become enclosing axis-aligned boxes clipped to the image; covered
placement-zone polygons are kept; CVAT `outside` ends a box. A box model does not learn polygon masks.

## Train

```bash
cd arts_training_kit
python object/train_ultralytics.py --data ../object_detection/data.yaml --model yolov8n.pt --name yolov8n_arts_v1
python object/train_ultralytics.py --data ../object_detection/data.yaml --model yolov8s.pt --name yolov8s_arts_v1
python object/train_ultralytics.py --data ../object_detection/data.yaml --model yolov8m.pt --name yolov8m_arts_v1
python object/train_ultralytics.py --data ../object_detection/data.yaml --model yolov8x.pt --name yolov8x_arts_v1 --batch 8
python object/train_ultralytics.py --data ../object_detection/data.yaml --model rtdetr-l.pt --name rtdetr_l_arts_v1 --batch 8
```

Expected outputs: `runs/object/<name>/weights/{{best,last}}.pt`, results.csv, PR curves, confusion matrix.
Select on validation only; run `--final-test --weights .../best.pt` once per frozen model.

## Known limitations

- Test images contain recordings that historical (pre-v1) pilots saw; treat as held out from v1 onward only.
- GT (doctor) recordings are train-only; val/test measure student recordings.
- Frames flagged in `dataset_manifest.csv:review_issue_ids` are unresolved manual-review items (kept by default).
- P01/P03/P04/P05 (XML exports without media), P07_LS, P09-P11 are absent; P50_T, P42_LL, GT04_LS, GT01_LL are excluded.
- Old YOLOv8n `best.pt` from v1 outputs the v1 class order; map by name, never by ID.
""" + COMMON_README_TAIL, encoding="utf-8")
    (coco / "README.md").write_text(f"""# ARTS COCO detection v1 (Faster R-CNN / RT-DETR / other COCO tools)

Annotations only. Images are those of the YOLO package: `file_name` is relative to `../object_detection/`.

```
coco_detection/annotations/instances_{{train,val,test}}.json
```

- `category_id = frozen class id + 1` (0 is background in torchvision); `arts_class_id` stores the frozen ID.
- `bbox` = [x, y, w, h] pixels, identical to the YOLO labels (same images, same counts).
- `segmentation` = source outline when the box comes from an exact CVAT keyframe/interpolated shape
  (`segmentation_from_source_outline: true`, vertices clamped to the image), otherwise the box rectangle.
  Bounding-box detectors ignore it; it is not a validated mask dataset.
- `area` = box area. `images[].timestamp_s` = decoded presentation time.

Faster R-CNN:
```bash
cd arts_training_kit
python object/train_faster_rcnn.py --coco-dir ../coco_detection/annotations --image-root ../object_detection --device cuda
```
RT-DETR via Ultralytics uses the YOLO `data.yaml` directly (see object_detection/README.md).
""" + COMMON_README_TAIL, encoding="utf-8")
    ev_table = "| ID | Action | train events | val events | test events | train sets | val sets | test sets |\n|---:|---|---:|---:|---:|---:|---:|---:|\n"
    for i, n in enumerate(C.ACTION_CLASSES):
        r = {s: next(d for d in adist if d["split"] == s and d["action"] == n) for s in C.SPLITS}
        ev_table += (f"| {i} | `{n}` | {r['train']['events']} | {r['val']['events']} | {r['test']['events']} | "
                     f"{r['train']['recording_sets']} | {r['val']['recording_sets']} | {r['test']['recording_sets']} |\n")
    clips = C.read_csv(ar / "clip_manifest.csv")
    ck = Counter((c["split"], c["kind"]) for c in clips)
    multi = Counter(c["split"] for c in clips if c["multi_hot"].count("1") > 1)
    (ar / "README.md").write_text(f"""# ARTS action recognition v1 (multi-label temporal events)

Purpose: learn *when* the eight observed procedural actions happen in each camera stream.
CVAT tags are single-frame point events. They are kept as exact frames + decoded timestamps; no
action durations are invented. The model detects observed behaviour; it does not judge correctness.

## Folder structure

```
action_recognition/
  videos/<VIDEO>.mp4          frame-exact proxy (all frames, 320 px short side, H.264, no B-frames)
  timestamps/<VIDEO>.csv      frame_index, pts_s, t_s (decoded presentation time, t_s from first frame)
  clips/<split>/<CLIP>.mp4    event-centred and background-candidate windows (+/-{labels['label_policy']['clip_half_window_s']} s)
  annotations/<split>.json    videos (events, multi-label event groups, classes tagged) + clips (targets/masks)
  action_events.csv           one row per tag with provenance (raw CVAT label, annotation source, hash)
  clip_manifest.csv           flat clip table (multi_hot / mask / mask_strict as 8-char strings)
  action_labels.json          frozen action IDs, meanings, label policy, sampling presets
  split_manifest.csv          shared split assignment
```

Frame index i in a proxy = the i-th decoded frame of the original = CVAT frame i (verified for every video).

## Labels ({len(C.ACTION_CLASSES)} classes, sigmoid multi-label)

{ev_table}
`Gel applied` (CVAT) is mapped to `gel_applied`; the raw label is kept in `raw_cvat_label`.
`first_*`/`second_*` names follow the paddle-identity convention (apical/sternal), not procedural order.
Repeated tags and simultaneous different tags are preserved (e.g. P14_LL frame 262 has both
`first_paddle_taken` and `second_paddle_taken` in one multi-hot clip).

Clips: train {ck[('train','event_centered')]} event + {ck[('train','background_candidate')]} background,
val {ck[('val','event_centered')]} + {ck[('val','background_candidate')]}, test {ck[('test','event_centered')]} + {ck[('test','background_candidate')]};
clips with more than one positive label: train {multi['train']}, val {multi['val']}, test {multi['test']}.

## Negative/ignore policy

- positive: tagged within +/-{labels['label_policy']['pos_tol_s']} s of the clip centre;
- ignored (`mask=0`): another tag of the same class within +/-{labels['label_policy']['guard_s']} s but not inside the positive tolerance;
- negative: everything else. These are *inferred* negatives from complete-video annotation, never human-verified background.
- `mask_strict` additionally ignores classes never tagged in that video (absence may mean not visible / not performed /
  missed) and all negatives of P42_LL (completeness uncertain).

## Sampling presets

T8 = 8 frames over 1.0 s, T16 = 16 frames over 2.0 s, T32 = 32 frames over 4.0 s, sampled uniformly in *time*
so 25/30/60 FPS videos cover the same duration.

## Train

```bash
cd arts_training_kit
# Primary: event spotting (timestamps)
python action/extract_features.py --data-root ../action_recognition --backbone resnet18 --device cuda
python action/train_action_spotting.py --data-root ../action_recognition --features resnet18 --device cuda
# Secondary: clip classifier
python action/train_action_clips.py --data-root ../action_recognition --frames 16 --span-s 2.0 --pos-weight --device cuda
```

## Known limitations

- About 50-55 recording sets per class in train and 9-12 in val/test: one missed val event moves per-class AP by ~10%.
- `shock_delivered_on_screen` and `both_paddle_buttons_pressed` are the rarest classes and visually subtle.
- Camera views are not time-synchronised; each view is a separate stream.
- Tag timing reflects one annotator's choice of frame; expect +/-0.2-0.5 s label noise.
""" + COMMON_README_TAIL, encoding="utf-8")
    (um / "README.md").write_text("""# ARTS unified multi-task package v1 — DATA PACKAGE, NOT A TRAINED MODEL

No end-to-end unified detector+action model is implemented or trained. This package holds the joint
manifests needed for one, plus ground truth in the `arts-observations-v1.0` layout.

```
unified_multitask/
  streams.json                     per camera stream: split, fps, frames, proxy video, timestamps, counts
  frame_links.csv                  per object-detection frame: image/label paths, timestamp, clip ids,
                                   action multi-hot within +/-0.25 s, signed seconds to the nearest event of each class
  ground_truth_observations/*.json human annotations (origin=human_annotation, confidence=null, start_s=end_s)
  UNIFIED_MODEL_PLAN.md            architecture, losses, staging and the implementation gap
```

Requires the object_detection and action_recognition packages extracted alongside.
What is implemented and runnable today: the two-stage shared-backbone variant — a YOLO checkpoint provides
detections and backbone features (`action/extract_features.py --backbone yolo --with-detections`), and
the temporal spotting head is trained on them. The backbone is frozen during the action stage; this is
not joint end-to-end training.
""" + COMMON_README_TAIL, encoding="utf-8")
    shutil.copy2(KIT_SRC / "UNIFIED_MODEL_PLAN.md", um / "UNIFIED_MODEL_PLAN.md")
    for d in (od, ar, um, coco):
        shutil.copy2(out / "manifests" / "split_manifest.csv", d / "split_manifest.csv")


def zip_dir(src: Path, arc_root: str, target: Path, exclude=()) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    n = 0
    with zipfile.ZipFile(target, "w", allowZip64=True) as zf:
        for p in sorted(src.rglob("*")):
            if p.is_dir() or any(part in exclude for part in p.parts) or p.suffix == ".pyc":
                continue
            arc = f"{arc_root}/{p.relative_to(src).as_posix()}"
            ct = zipfile.ZIP_STORED if p.suffix.lower() in STORED else zipfile.ZIP_DEFLATED
            zf.write(p, arc, compress_type=ct, compresslevel=6 if ct == zipfile.ZIP_DEFLATED else None)
            n += 1
    return dict(zip=target.name, files=n, bytes=target.stat().st_size)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--v1", type=Path, default=C.DEFAULT_V1)
    ap.add_argument("--only", nargs="*", default=None)
    args = ap.parse_args()
    write_readmes(args.out)
    kit = args.out / "scripts" / "arts_training_kit"
    if kit.exists():
        shutil.rmtree(kit)
    shutil.copytree(KIT_SRC, kit, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "runs"))
    shutil.copy2(args.v1 / "training" / "yolov8n.pt", kit / "yolov8n.pt")
    shutil.copytree(KIT_SRC / "configs", args.out / "configs", dirs_exist_ok=True)
    zips = args.out / "zips"
    ds = args.out / "datasets"
    jobs = {
        "ARTS_YOLO_Objects_v1.zip": (ds / "object_detection", "object_detection"),
        "ARTS_COCO_Detection_v1.zip": (ds / "coco_detection", "coco_detection"),
        "ARTS_Action_Recognition_v1.zip": (ds / "action_recognition", "action_recognition"),
        "ARTS_Unified_Multitask_v1.zip": (ds / "unified_multitask", "unified_multitask"),
        "ARTS_Training_Scripts_v1.zip": (kit, "arts_training_kit"),
    }
    results = []
    for name, (src, root) in jobs.items():
        if args.only and name not in args.only:
            continue
        print(f"zipping {name} ...", flush=True)
        results.append(zip_dir(src, root, zips / name, exclude={"features"}))
    if not args.only or "ARTS_Reports_v1.zip" in args.only:
        tmp = args.out / "work" / "reports_pkg"
        if tmp.exists():
            shutil.rmtree(tmp)
        shutil.copytree(args.out / "reports", tmp / "reports")
        shutil.copytree(args.out / "manifests", tmp / "manifests")
        shutil.copy2(args.out / "README.md", tmp / "README.md")
        results.append(zip_dir(tmp, "ARTS_reports_v1", zips / "ARTS_Reports_v1.zip"))
    print(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
