"""Build the object-detection (YOLO) and COCO datasets with the frozen class IDs.

Images and sampled frames come from the validated dataset-v1 approved view
(identical pixels and frame selection, so YOLOv8n/s/m/x results stay
comparable).  Labels are remapped from the v1 class order to the frozen IDs
and every label file is independently re-derived from the source CVAT
annotations with ``common.CvatTrack``; any disagreement is reported.

Outputs:
  datasets/object_detection/{images,labels}/{train,val,test}/  (hard links to v1 JPEGs when possible)
  datasets/object_detection/data.yaml, data_strict.yaml, train_strict.txt, val_strict.txt
  datasets/object_detection/dataset_manifest.csv, geometry.jsonl, class_ids.json
  datasets/coco_detection/annotations/instances_{train,val,test}.json
  reports/class_distribution.csv, reports/object_crosscheck.json, reports/applied_fixes_object.csv
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from annotation.arts_ready import common as C


def link_or_copy(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return "exists"
    try:
        os.link(src, dst)
        return "hardlink"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def load_timestamps(path: Path) -> list[float]:
    rows = C.read_csv(path)
    return [float(r["t_s"]) for r in rows]


def yolo_from_bbox(cls: int, b: C.BBox, W: int, H: int) -> tuple[int, float, float, float, float]:
    return (cls, (b.x1 + b.x2) / 2 / W, (b.y1 + b.y2) / 2 / H, b.w / W, b.h / H)


def parse_yolo(text: str) -> list[tuple[int, float, float, float, float]]:
    out = []
    for line in text.splitlines():
        if line.strip():
            p = line.split()
            out.append((int(p[0]), *map(float, p[1:5])))
    return out


def match_lines(a, b, tol=2e-4) -> tuple[int, int, int]:
    """Greedy multiset match of YOLO tuples. Returns (matched, only_a, only_b)."""
    rest = list(b)
    matched = 0
    for x in a:
        for i, y in enumerate(rest):
            if x[0] == y[0] and all(abs(u - v) <= tol for u, v in zip(x[1:], y[1:])):
                matched += 1
                rest.pop(i)
                break
    return matched, len(a) - matched, len(rest)


def frame_geometry(tracks, shapes_by_frame, frame, W, H):
    """Recompute active geometry on one frame (independent implementation)."""
    items = []
    for i, tr in enumerate(tracks):
        if tr.label not in C.OBJECT_TO_ID:
            continue
        poly, mode, occ = tr.state_at(frame)
        if not poly:
            continue
        items.append(dict(label=tr.label, track=f"t{i}", mode=mode, occluded=occ, poly=poly,
                          shape_type=tr.shapes[0].get("type")))
    for s in shapes_by_frame.get(frame, []):
        poly = C.shape_polygon(s)
        if poly and s.get("label") in C.OBJECT_TO_ID:
            items.append(dict(label=s["label"], track="standalone", mode="standalone",
                              occluded=bool(s.get("occluded")), poly=poly, shape_type=s.get("type")))
    out = []
    for it in items:
        raw = C.poly_bbox(it["poly"])
        clipped = raw.clip(W, H)
        it["bbox_raw"] = raw
        it["bbox"] = clipped if clipped.w >= 1 and clipped.h >= 1 else None
        it["was_clipped"] = clipped != raw
        out.append(it)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=C.DEFAULT_SOURCE)
    ap.add_argument("--v1", type=Path, default=C.DEFAULT_V1)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    args = ap.parse_args()
    od = args.out / "datasets" / "object_detection"
    coco_dir = args.out / "datasets" / "coco_detection"
    samples = C.read_csv(args.v1 / "metadata" / "approved_sample_manifest.csv")
    probes = {p.stem: C.read_json(p) for p in (args.out / "work" / "media").glob("*.json")}
    flags = C.read_json(args.out / "work" / "frame_flags.json")
    split_rows = {r["canonical_task_id"]: r for r in C.read_csv(args.out / "manifests" / "split_manifest.csv")}
    build = C.read_json(args.v1 / "metadata" / "build_config.json")
    src_by_id = {r["canonical_task_id"]: r for r in build["selected_sources"]}
    by_task = defaultdict(list)
    for s in samples:
        by_task[s["canonical_task_id"]].append(s)
    manifest, link_modes = [], Counter()
    cross = Counter()
    mismatches = []
    clip_fixes = Counter()
    dist = Counter()
    coco = {s: dict(images=[], annotations=[]) for s in C.SPLITS}
    ann_id = 0
    geom_fh = (od / "geometry.jsonl")
    od.mkdir(parents=True, exist_ok=True)
    with geom_fh.open("w", encoding="utf-8") as gfh:
        for ident in sorted(by_task):
            src = src_by_id[ident]
            probe = probes[ident]
            W, H = int(probe["width"]), int(probe["height"])
            ts = load_timestamps(args.out / "datasets" / "action_recognition" / "timestamps" / f"{ident}.csv")
            with zipfile.ZipFile(args.source / src["archive"]) as zf:
                prefix = "" if src["task_path"] == "." else src["task_path"] + "/"
                raw = zf.read(prefix + "annotations.json")
            if C.sha256_bytes(raw) != src["annotation_sha256"]:
                raise RuntimeError(f"Annotation changed since dataset v1: {ident}")
            tags, shapes, tracks = C.load_annotation_jobs(json.loads(raw))
            shapes_by_frame = defaultdict(list)
            for s in shapes:
                shapes_by_frame[int(s.get("frame", -1))].append(s)
            split = split_rows[ident]["split"]
            for s in sorted(by_task[ident], key=lambda r: int(r["source_frame"])):
                assert s["split"] == split, (ident, s["split"], split)
                frame = int(s["source_frame"])
                stem = f"{ident}_f{frame:06d}"
                img_rel = f"images/{split}/{stem}.jpg"
                lab_rel = f"labels/{split}/{stem}.txt"
                link_modes[link_or_copy(args.v1 / s["image_path"], od / img_rel)] += 1
                v1_lines = parse_yolo((args.v1 / s["label_path"]).read_text(encoding="utf-8"))
                new_lines = [(C.V1_TO_NEW_ID[c], *rest) for c, *rest in v1_lines]
                (od / lab_rel).parent.mkdir(parents=True, exist_ok=True)
                (od / lab_rel).write_text("".join(f"{c} {x:.8f} {y:.8f} {w:.8f} {h:.8f}\n"
                                                  for c, x, y, w, h in new_lines), encoding="utf-8")
                geo = frame_geometry(tracks, shapes_by_frame, frame, W, H)
                recomputed = [yolo_from_bbox(C.OBJECT_TO_ID[g["label"]], g["bbox"], W, H) for g in geo if g["bbox"]]
                m, only_v1, only_new = match_lines(new_lines, recomputed)
                cross["matched"] += m
                cross["only_in_v1_labels"] += only_v1
                cross["only_in_recomputation"] += only_new
                cross["images"] += 1
                cross["images_identical"] += int(only_v1 == 0 and only_new == 0)
                if (only_v1 or only_new) and len(mismatches) < 200:
                    mismatches.append(dict(image=img_rel, only_v1=only_v1, only_recomputed=only_new))
                for g in geo:
                    if g["was_clipped"] and g["bbox"]:
                        clip_fixes[(ident, g["label"])] += 1
                for c, *_ in new_lines:
                    dist[(split, c)] += 1
                review = flags.get(ident, {}).get(str(frame), [])
                t_s = ts[frame] if frame < len(ts) else None
                manifest.append(dict(
                    split=split, image=img_rel, label=lab_rel, canonical_task_id=ident,
                    recording_set=s["participant_id"], camera_view=s["camera_view"], frame_index=frame,
                    timestamp_s=round(t_s, 6) if t_s is not None else "", width=W, height=H,
                    boxes=len(new_lines), classes=";".join(sorted({C.OBJECT_CLASSES[c] for c, *_ in new_lines})),
                    sample_reasons=s["sample_reasons"], review_issue_ids=";".join(review),
                    in_strict_view=not review))
                gfh.write(json.dumps(dict(image=img_rel, canonical_task_id=ident, frame_index=frame, width=W, height=H,
                                          objects=[dict(class_id=C.OBJECT_TO_ID[g["label"]], class_name=g["label"],
                                                        source_track=g["track"], shape_type=g["shape_type"],
                                                        geometry_mode=g["mode"], occluded=g["occluded"],
                                                        outline_xy_px=[[round(x, 2), round(y, 2)] for x, y in g["poly"]],
                                                        bbox_xyxy_px=g["bbox"].as_list() if g["bbox"] else None,
                                                        exported=g["bbox"] is not None)
                                                   for g in geo]), separators=(",", ":")) + "\n")
                # COCO entry (bboxes identical to the YOLO labels).
                image_id = len(coco[split]["images"]) + 1
                coco[split]["images"].append(dict(id=image_id, file_name=img_rel, width=W, height=H,
                                                  canonical_task_id=ident, frame_index=frame,
                                                  timestamp_s=round(t_s, 6) if t_s is not None else None))
                geo_by_cls = defaultdict(list)
                for g in geo:
                    if g["bbox"]:
                        geo_by_cls[C.OBJECT_TO_ID[g["label"]]].append(g)
                for c, x, y, w, h in new_lines:
                    ann_id += 1
                    bx = [round((x - w / 2) * W, 2), round((y - h / 2) * H, 2), round(w * W, 2), round(h * H, 2)]
                    seg, exact = [], False
                    box = C.BBox(bx[0], bx[1], bx[0] + bx[2], bx[1] + bx[3])
                    best = max(geo_by_cls[c], key=lambda g: C.iou(g["bbox"], box), default=None)
                    if best and C.iou(best["bbox"], box) > 0.99 and best["mode"] != "approx_bbox":
                        seg = [[v for xx, yy in best["poly"] for v in (round(min(max(xx, 0), W), 2),
                                                                          round(min(max(yy, 0), H), 2))]]
                        exact = True
                    if not seg:
                        seg = [[bx[0], bx[1], bx[0] + bx[2], bx[1], bx[0] + bx[2], bx[1] + bx[3], bx[0], bx[1] + bx[3]]]
                    coco[split]["annotations"].append(dict(
                        id=ann_id, image_id=image_id, category_id=c + 1, bbox=bx, area=round(bx[2] * bx[3], 2),
                        iscrowd=0, segmentation=seg, segmentation_from_source_outline=exact,
                        occluded=bool(best["occluded"]) if best else None))
            print(f"{ident}: {len(by_task[ident])} images", flush=True)
    C.write_csv(od / "dataset_manifest.csv", manifest)
    names = {i: n for i, n in enumerate(C.OBJECT_CLASSES)}
    yaml_common = "names:\n" + "".join(f"  {i}: {n}\n" for i, n in names.items()) + "nc: 7\n"
    (od / "data.yaml").write_text(
        "# ARTS object detection v1 - frozen class IDs. Paths are relative to this file's folder.\n"
        "train: images/train\nval: images/val\ntest: images/test\n" + yaml_common, encoding="utf-8")
    for split in ("train", "val"):
        lines = [f"./{r['image']}" for r in manifest if r["split"] == split and r["in_strict_view"]]
        (od / f"{split}_strict.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (od / "data_strict.yaml").write_text(
        "# Same images minus frames flagged by the audit (duplicate/multiple active instances, shock outside screen).\n"
        "train: train_strict.txt\nval: val_strict.txt\ntest: images/test\n" + yaml_common, encoding="utf-8")
    C.write_json(od / "class_ids.json", dict(
        object_classes=[dict(id=i, name=n, meaning=C.OBJECT_MEANING[n]) for i, n in names.items()],
        remap_from_dataset_v1={C.V1_OBJECT_CLASSES[k]: dict(v1_id=k, new_id=v) for k, v in C.V1_TO_NEW_ID.items()},
        note="Class names unchanged. Checkpoints trained on dataset v1 output v1 IDs; map them by name."))
    categories = [dict(id=i + 1, name=n, supercategory="arts", arts_class_id=i) for i, n in names.items()]
    for split in C.SPLITS:
        C.write_json(coco_dir / "annotations" / f"instances_{split}.json", dict(
            info=dict(description=f"ARTS defibrillation object detection v1 ({split})", version="1.0",
                      year=2026, image_root="../object_detection (images/<split>/...)"),
            licenses=[], categories=categories, **coco[split]))
    C.write_csv(args.out / "reports" / "class_distribution.csv",
                [dict(split=s, class_id=c, class_name=C.OBJECT_CLASSES[c], boxes=dist[(s, c)],
                      images=sum(1 for r in manifest if r["split"] == s),
                      images_strict=sum(1 for r in manifest if r["split"] == s and r["in_strict_view"]))
                 for s in C.SPLITS for c in range(7)])
    C.write_csv(args.out / "reports" / "applied_fixes_object.csv",
                [dict(fix_type="clip_box_to_image_bounds", canonical_task_id=k[0], label=k[1], exported_instances=v,
                      rationale="Coordinates beyond the decoded frame clipped to the image; unchanged meaning")
                 for k, v in sorted(clip_fixes.items())])
    C.write_json(args.out / "reports" / "object_crosscheck.json", dict(
        description="Dataset-v1 labels (remapped) versus independent re-derivation from source CVAT annotations",
        tolerance_normalized=2e-4, **cross, link_modes=dict(link_modes), mismatch_examples=mismatches))
    print(dict(cross), dict(link_modes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
