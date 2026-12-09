"""Freeze split assignments for all ARTS v1 datasets and audit leakage.

The participant/recording-set assignments of dataset v1 (17 October 2026,
seed 42) are reused unchanged: YOLOv8n has already been trained on them and
the test split must stay untouched.  Every camera view of a recording set
stays in one split; all GT (doctor) sets form one training-only block
because doctor identities are unknown.

Writes manifests/split_manifest.csv, manifests/split_summary.json and
manifests/leakage_audit.json.
"""
from __future__ import annotations

import argparse
import itertools
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from annotation.arts_ready import common as C
from annotation.arts_ready.probe_media import ffmpeg_exe


def dhash(exe: str, video: Path, frame: int) -> int | None:
    res = subprocess.run([exe, "-nostdin", "-loglevel", "error", "-i", str(video), "-vf",
                          f"select=eq(n\\,{frame}),scale=9:8:flags=area,format=gray", "-frames:v", "1",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True)
    data = res.stdout
    if len(data) != 72:
        return None
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (data[r * 9 + c] > data[r * 9 + c + 1])
    return bits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--v1", type=Path, default=C.DEFAULT_V1)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--hash-threshold", type=int, default=6, help="max Hamming distance per frame (of 64 bits)")
    args = ap.parse_args()
    build = C.read_json(args.v1 / "metadata" / "build_config.json")
    assignments = build["assignments"]
    probes = {p.stem: C.read_json(p) for p in (args.out / "work" / "media").glob("*.json")}
    excluded_objects = {e["canonical_task_id"]: e["reason"] for e in build["exclusions"]}
    excluded_objects.update(build.get("training_view_exclusions") or {})
    rows = []
    for ident, p in sorted(probes.items()):
        group = p["participant_id"]
        rows.append(dict(
            canonical_task_id=ident, recording_set=group, set_type="GT" if group.startswith("GT") else "P",
            camera_view=p["camera_view"], split=assignments[group],
            object_detection_included=ident not in excluded_objects,
            object_exclusion_reason=excluded_objects.get(ident, ""),
            action_recognition_included=p.get("status") == "ok",
            frames=p["decoded_frame_count"], fps=round(p.get("effective_fps") or 0, 4),
            media_sha256=p["media_sha256"], annotation_sha256=p["annotation_sha256"],
            split_unit="recording_set (all camera views together)",
            identity_note=("GT doctor identity unknown; whole GT block kept in train" if group.startswith("GT")
                           else "P recording set assumed to be one learner session; person identity not independently verified")))
    C.write_csv(args.out / "manifests" / "split_manifest.csv", rows)
    # ---------------- leakage audit -----------------
    checks = {}
    g2s = defaultdict(set)
    for r in rows:
        g2s[r["recording_set"]].add(r["split"])
    checks["recording_set_in_single_split"] = {"pass": all(len(v) == 1 for v in g2s.values()),
                                               "violations": [g for g, v in g2s.items() if len(v) > 1]}
    vid = Counter(r["canonical_task_id"] for r in rows)
    checks["video_in_single_split"] = {"pass": all(v == 1 for v in vid.values())}
    sha = defaultdict(set)
    for r in rows:
        sha[r["media_sha256"]].add((r["canonical_task_id"], r["split"]))
    dup = {k: sorted(v) for k, v in sha.items() if len(v) > 1}
    checks["identical_media_bytes"] = {"pass": not any(len({s for _, s in v}) > 1 for v in dup.values()),
                                       "duplicate_groups": dup}
    gt_splits = {r["split"] for r in rows if r["set_type"] == "GT"}
    checks["gt_block_train_only"] = {"pass": gt_splits == {"train"}, "splits": sorted(gt_splits)}
    # Visual near-duplicate screening across different recording sets (dHash of 3 frames per video).
    exe = ffmpeg_exe()
    hashes = {}
    for r in rows:
        n = r["frames"]
        video = args.out / "datasets" / "action_recognition" / "videos" / f"{r['canonical_task_id']}.mp4"
        hashes[r["canonical_task_id"]] = [dhash(exe, video, int(n * q)) for q in (0.25, 0.5, 0.75)]
    near = []
    for a, b in itertools.combinations(rows, 2):
        if a["recording_set"] == b["recording_set"] or a["camera_view"] != b["camera_view"]:
            continue
        ha, hb = hashes[a["canonical_task_id"]], hashes[b["canonical_task_id"]]
        if None in ha or None in hb:
            continue
        d = [bin(x ^ y).count("1") for x, y in zip(ha, hb)]
        if max(d) <= args.hash_threshold:
            near.append(dict(a=a["canonical_task_id"], b=b["canonical_task_id"], split_a=a["split"],
                             split_b=b["split"], hamming=d, cross_split=a["split"] != b["split"]))
    checks["visual_near_duplicates_across_sets"] = {
        "method": "64-bit dHash of frames at 25/50/75% of each proxy video; same camera view; different sets",
        "threshold_bits": args.hash_threshold, "pairs": near,
        "cross_split_pairs": sum(p["cross_split"] for p in near),
        "pass": not any(p["cross_split"] for p in near),
        "note": "Same room/manikin/camera placement makes coarse hashes similar; flagged pairs need visual review, "
                "they are not proof of duplicated recordings."}
    hist = build.get("evaluation_limit", "")
    leakage = dict(
        split_policy="Frozen dataset-v1 assignment (seed 42) reused for object, COCO, action and unified datasets",
        checks=checks,
        unverifiable=[
            "P recording-set IDs are assumed to be distinct learners; no identity register was available.",
            "GT01-GT30 doctor identities are unknown; the whole GT block is in train, so val/test measure student recordings only.",
            "Historical pilot runs (Phase 3/4, before 17 Oct) used a different split; some v1 test recordings were seen in those pilots. " + hist,
        ],
        overall_pass=all(c.get("pass", True) for c in checks.values() if isinstance(c, dict)),
    )
    C.write_json(args.out / "manifests" / "leakage_audit.json", leakage)
    # ---------------- summary -----------------
    summ = {}
    for split in C.SPLITS:
        sr = [r for r in rows if r["split"] == split]
        summ[split] = dict(
            recording_sets=len({r["recording_set"] for r in sr}),
            gt_sets=len({r["recording_set"] for r in sr if r["set_type"] == "GT"}),
            p_sets=len({r["recording_set"] for r in sr if r["set_type"] == "P"}),
            videos=len(sr), frames=sum(r["frames"] for r in sr),
            object_detection_videos=sum(r["object_detection_included"] for r in sr),
            action_videos=sum(r["action_recognition_included"] for r in sr),
            views=dict(Counter(r["camera_view"] for r in sr)),
            recording_set_ids=sorted({r["recording_set"] for r in sr}))
    total_frames = sum(s["frames"] for s in summ.values())
    for s in summ.values():
        s["frame_fraction"] = round(s["frames"] / total_frames, 4)
    C.write_json(args.out / "manifests" / "split_summary.json",
                 dict(splits=summ, test_policy="Fixed. Do not use for tuning, early stopping, thresholds or model selection."))
    print({k: (v["recording_sets"], v["videos"], v["frame_fraction"]) for k, v in summ.items()},
          "leakage_pass=", leakage["overall_pass"], "near_dups=", len(near))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
