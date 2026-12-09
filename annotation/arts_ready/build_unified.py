"""Build the unified multi-task manifests (data package; no joint model).

Links, per recording/camera stream, the frame-level object annotations
(YOLO sampled frames), the point action events, the clip windows, the
timestamp tables and the split/participant grouping.  Also exports the
human ground truth in the ``arts-observations-v1.0`` layout with
``origin="human_annotation"`` and no confidences.

Outputs: datasets/unified_multitask/{streams.json, frame_links.csv,
ground_truth_observations/<video>.json, README.md is written by package.py}
"""
from __future__ import annotations

import argparse
import bisect
import json
import sys
from collections import defaultdict
from pathlib import Path

from annotation.arts_ready import common as C

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "arts_training_kit"))
from common import observations as obs  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--pos-tol-s", type=float, default=0.25)
    args = ap.parse_args()
    ds = args.out / "datasets"
    um = ds / "unified_multitask"
    objects = C.read_csv(ds / "object_detection" / "dataset_manifest.csv")
    split_rows = {r["canonical_task_id"]: r for r in C.read_csv(args.out / "manifests" / "split_manifest.csv")}
    videos, clips = {}, defaultdict(list)
    for split in C.SPLITS:
        data = C.read_json(ds / "action_recognition" / "annotations" / f"{split}.json")
        for v in data["videos"]:
            videos[v["video_id"]] = v
        for c in data["clips"]:
            clips[c["video_id"]].append(c)
    geometry = {}
    with (ds / "object_detection" / "geometry.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            g = json.loads(line)
            geometry[g["image"]] = g
    links = []
    for r in objects:
        vid = r["canonical_task_id"]
        v = videos.get(vid)
        f = int(r["frame_index"])
        t = float(r["timestamp_s"])
        row = dict(split=r["split"], recording_set=r["recording_set"], video_id=vid, camera_view=r["camera_view"],
                   frame_index=f, timestamp_s=t, image=f"object_detection/{r['image']}",
                   label=f"object_detection/{r['label']}", boxes=r["boxes"], object_classes=r["classes"],
                   object_review_issue_ids=r["review_issue_ids"], action_video_available=v is not None)
        target = [0] * 8
        nearest = [""] * 8
        if v:
            for e in v["events"]:
                dt = t - e["timestamp_s"]
                c = e["action_id"]
                if nearest[c] == "" or abs(dt) < abs(nearest[c]):
                    nearest[c] = round(dt, 4)
                if abs(dt) <= args.pos_tol_s:
                    target[c] = 1
            inside = [c["clip_id"] for c in clips[vid] if c["clip_start_frame"] <= f <= c["clip_end_frame"]]
            row["clip_ids"] = ";".join(inside)
            row["proxy_video"] = f"action_recognition/{v['proxy_path']}"
        row["action_multi_hot_within_tol"] = "".join(map(str, target))
        for c, name in enumerate(C.ACTION_CLASSES):
            row[f"dt_s_to_nearest:{name}"] = nearest[c]
        links.append(row)
    C.write_csv(um / "frame_links.csv", links)
    streams = []
    for vid, v in sorted(videos.items()):
        streams.append(dict(
            stream_id=vid, video_id=vid, recording_set=v["recording_set"], set_type=v["set_type"],
            camera_view=v["camera_view"], split=v["split"], fps=v["fps"], frames=v["frames"], duration_s=v["duration_s"],
            original_size=[v["original_width"], v["original_height"]], proxy_size=[v["proxy_width"], v["proxy_height"]],
            proxy_video=f"action_recognition/{v['proxy_path']}", timestamps=f"action_recognition/{v['timestamps_path']}",
            object_detection_included=split_rows[vid]["object_detection_included"] == "True",
            object_frames=sum(1 for r in objects if r["canonical_task_id"] == vid),
            action_events=len(v["events"]), clips=len(clips[vid]),
            ground_truth_observations=f"unified_multitask/ground_truth_observations/{vid}.json",
            sync_note="Camera streams of one recording set are NOT time-synchronised; no cross-view offsets are known."))
        doc = obs.new_document(vid, vid, v["camera_view"], v["fps"], v["frames"])
        obs.add_model(doc, "cvat_ground_truth", "human_annotation", annotation_source=v["annotation_source"])
        for e in v["events"]:
            obs.add_action(doc, model_id=None, action_id=e["action_id"], frame_index=e["frame_index"],
                           timestamp_s=e["timestamp_s"], confidence=None, origin="human_annotation", source="cvat_frame_tag")
        for r in (r for r in objects if r["canonical_task_id"] == vid):
            g = geometry[r["image"]]
            for o in g["objects"]:
                if not o["exported"]:
                    continue
                poly = o["outline_xy_px"] if o["shape_type"] == "polygon" and o["geometry_mode"] != "approx_bbox" else None
                obs.add_detection(doc, model_id="cvat_ground_truth", frame_index=int(r["frame_index"]),
                                  timestamp_s=float(r["timestamp_s"]), class_id=o["class_id"], confidence=None,
                                  bbox_xyxy_px=o["bbox_xyxy_px"], polygon_xy_px=poly, track_id=None,
                                  origin="human_annotation")
        obs.write(doc, um / "ground_truth_observations" / f"{vid}.json")
    C.write_json(um / "streams.json", dict(schema="arts-unified-manifest-v1", streams=streams,
                                           object_classes=list(C.OBJECT_CLASSES), action_classes=list(C.ACTION_CLASSES),
                                           implementation_status="DATA PACKAGE ONLY - no end-to-end unified model is implemented"))
    print(f"frame links={len(links)} streams={len(streams)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
