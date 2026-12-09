"""Build the multi-label temporal action dataset from CVAT frame tags.

CVAT action tags are point events (a frame index), not intervals.  This
builder therefore keeps two complementary representations:

* **Spotting** (primary): every proxy video with its decoded-PTS timestamp
  table and the exact tagged frames.  Training code turns events into dense
  per-frame targets (e.g. Gaussian around the tag) and evaluates temporal
  localisation with tolerances.
* **Clips** (secondary baseline): event-centred windows (one clip per
  unique video/frame; simultaneous tags share one multi-hot clip) plus
  sparse background-candidate windows, materialised as short MP4s.

Label policy (per class c, for a clip centred at frame t):
  target=1, mask=1  an event of c within ``pos_tol_s`` of t
  target=0, mask=0  an event of c within ``guard_s`` of t (ambiguous, ignored)
  target=0, mask=1  otherwise ("inferred negative" - NOT human-verified)
  mask_strict additionally ignores classes never tagged in that video
  (absence may mean not visible, not performed or missed annotation), and
  ignores all negatives in videos whose completeness is uncertain.
No action durations are invented.
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from annotation.arts_ready import common as C
from annotation.arts_ready.probe_media import ffmpeg_exe, parse_showinfo

NEGATIVES_UNTRUSTED = {"P42_LL": "Five object-named tags without geometry; annotation completeness uncertain."}


def multi_hot(ids):
    v = [0] * len(C.ACTION_CLASSES)
    for i in ids:
        v[i] = 1
    return v


def clip_targets(center, fps, events, tagged_classes, trusted, pos_tol_s, guard_s):
    target, mask, mask_strict = [0] * 8, [1] * 8, [1] * 8
    for c in range(8):
        d = [abs(e["frame_index"] - center) / fps for e in events if e["action_id"] == c]
        dmin = min(d) if d else float("inf")
        if dmin <= pos_tol_s:
            target[c] = 1
        elif dmin <= guard_s:
            mask[c] = mask_strict[c] = 0
        else:
            if c not in tagged_classes or not trusted:
                mask_strict[c] = 0
            if not trusted:
                mask[c] = 0
    return target, mask, mask_strict


def extract_clip(exe, proxy: Path, start: int, end: int, target: Path) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run([exe, "-nostdin", "-hide_banner", "-y", "-i", str(proxy), "-map", "0:v:0",
                          "-vf", f"select=between(n\\,{start}\\,{end}),showinfo=checksum=0",
                          "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                          "-bf", "0", "-g", "8", "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
                          str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace")
    if res.returncode:
        raise RuntimeError(res.stderr[-1500:])
    return len(parse_showinfo(res.stderr))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=C.DEFAULT_SOURCE)
    ap.add_argument("--v1", type=Path, default=C.DEFAULT_V1)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--clip-half-window-s", type=float, default=2.0)
    ap.add_argument("--pos-tol-s", type=float, default=0.25)
    ap.add_argument("--guard-s", type=float, default=1.0)
    ap.add_argument("--neg-per-video", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--skip-clips", action="store_true", help="write metadata only")
    args = ap.parse_args()
    ar = args.out / "datasets" / "action_recognition"
    build = C.read_json(args.v1 / "metadata" / "build_config.json")
    sources = {r["canonical_task_id"]: r for r in build["selected_sources"] + build["exclusions"]}
    probes = {p.stem: C.read_json(p) for p in (args.out / "work" / "media").glob("*.json")}
    split_rows = {r["canonical_task_id"]: r for r in C.read_csv(args.out / "manifests" / "split_manifest.csv")}
    rng = random.Random(args.seed)
    events_rows, videos, clips, fixes = [], defaultdict(list), [], []
    skipped = []
    for ident in sorted(probes):
        p = probes[ident]
        if p.get("status") != "ok":
            skipped.append(dict(video_id=ident, reason="frame count mismatch"))
            continue
        src = sources[ident]
        split = split_rows[ident]["split"]
        ts = [float(r["t_s"]) for r in C.read_csv(ar / "timestamps" / f"{ident}.csv")]
        n, fps = len(ts), float(p["effective_fps"])
        with zipfile.ZipFile(args.source / src["archive"]) as zf:
            prefix = "" if src["task_path"] in (".", "") else src["task_path"] + "/"
            raw = zf.read(prefix + "annotations.json")
        if C.sha256_bytes(raw) != src["annotation_sha256"]:
            raise RuntimeError(f"annotation changed: {ident}")
        tags, _, _ = C.load_annotation_jobs(json.loads(raw))
        seen, evs = Counter(), []
        for t in sorted(tags, key=lambda t: (int(t.get("frame", -1)), str(t.get("label")))):
            rawl, f = str(t.get("label", "")), int(t.get("frame", -1))
            std = C.RAW_ACTION_MAP.get(rawl)
            if std is None or not 0 <= f < n:
                continue
            seen[(rawl, f)] += 1
            if seen[(rawl, f)] > 1:
                fixes.append(dict(fix_type="collapse_exact_duplicate_tag", video_id=ident, label=rawl, frame=f))
                continue
            evs.append(dict(event_id=f"{ident}_e{len(evs):03d}", video_id=ident, recording_set=p["participant_id"],
                            set_type="GT" if ident.startswith("GT") else "P", camera_view=p["camera_view"],
                            split=split, frame_index=f, timestamp_s=round(ts[f], 6),
                            timestamp_s_constant_fps=round(f / fps, 6), action=std, action_id=C.ACTION_TO_ID[std],
                            raw_cvat_label=rawl, annotation_source=src.get("annotation_source", ""),
                            annotation_sha256=src["annotation_sha256"], origin="human_annotation",
                            source="cvat_frame_tag"))
        events_rows.extend(evs)
        tagged = sorted({e["action_id"] for e in evs})
        trusted = ident not in NEGATIVES_UNTRUSTED
        groups = defaultdict(list)
        for e in evs:
            groups[e["frame_index"]].append(e)
        hw = int(round(args.clip_half_window_s * fps))
        vid_rec = dict(
            video_id=ident, recording_set=p["participant_id"], set_type="GT" if ident.startswith("GT") else "P",
            camera_view=p["camera_view"], split=split, proxy_path=f"videos/{ident}.mp4",
            timestamps_path=f"timestamps/{ident}.csv", frames=n, fps=round(fps, 6), duration_s=round(p["duration_s"], 4),
            variable_frame_rate=bool(p.get("variable_frame_rate")), original_width=p["width"],
            original_height=p["height"], proxy_width=p["proxy"]["width"], proxy_height=p["proxy"]["height"],
            media_sha256=p["media_sha256"], annotation_source=src.get("annotation_source", ""),
            object_detection_status=split_rows[ident]["object_detection_included"],
            negatives_trusted=trusted, negatives_untrusted_reason=NEGATIVES_UNTRUSTED.get(ident, ""),
            classes_tagged=[C.ACTION_CLASSES[i] for i in tagged],
            events=[{k: e[k] for k in ("event_id", "frame_index", "timestamp_s", "action", "action_id", "raw_cvat_label")}
                    for e in evs],
            event_groups=[dict(frame_index=f, timestamp_s=round(ts[f], 6), labels=[e["action"] for e in g],
                               multi_hot=multi_hot([e["action_id"] for e in g])) for f, g in sorted(groups.items())])
        videos[split].append(vid_rec)
        # Event-centred clips.
        centers = [(f, "event_centered") for f in sorted(groups)]
        # Background candidates: >= guard from every event and window inside the video.
        cands = [f for f in range(hw, n - hw, max(1, int(round(fps))))
                 if all(abs(f - e["frame_index"]) / fps > args.guard_s for e in evs)]
        rng.shuffle(cands)
        centers += [(f, "background_candidate") for f in sorted(cands[: args.neg_per_video])]
        for center, kind in centers:
            s, e_ = max(0, center - hw), min(n - 1, center + hw)
            target, mask, mask_strict = clip_targets(center, fps, evs, set(tagged), trusted, args.pos_tol_s, args.guard_s)
            inside = [dict(action=x["action"], action_id=x["action_id"], frame_index=x["frame_index"],
                           frame_offset=x["frame_index"] - s, event_id=x["event_id"])
                      for x in evs if s <= x["frame_index"] <= e_]
            cid = f"{ident}_c{center:06d}"
            clips.append(dict(
                clip_id=cid, split=split, kind=kind, video_id=ident, recording_set=p["participant_id"],
                set_type=vid_rec["set_type"], camera_view=p["camera_view"], fps=round(fps, 6),
                clip_path=f"clips/{split}/{cid}.mp4", clip_start_frame=s, clip_end_frame=e_, clip_frames=e_ - s + 1,
                center_frame=center, center_offset=center - s, center_timestamp_s=round(ts[center], 6),
                start_s=round(ts[s], 6), end_s=round(ts[e_], 6),
                labels=[C.ACTION_CLASSES[i] for i in range(8) if target[i]], multi_hot=target, mask=mask,
                mask_strict=mask_strict, events_in_clip=inside,
                negative_status=("inferred_negative_unverified" if kind == "background_candidate" else "")))
    # ------------------------------------------------------------------ write metadata
    C.write_csv(ar / "action_events.csv", events_rows)
    policy = dict(pos_tol_s=args.pos_tol_s, guard_s=args.guard_s, clip_half_window_s=args.clip_half_window_s,
                  neg_per_video=args.neg_per_video, seed=args.seed,
                  negative_definition="Inferred from complete-video annotation with guard bands; no human-verified background exists.",
                  mask_strict="Also ignores classes never tagged in the video and every negative in videos with uncertain completeness.",
                  timestamps="timestamp_s uses decoded presentation timestamps relative to the first frame; frame_index is authoritative.")
    labels_doc = dict(
        schema="arts-action-labels-v1", multi_label=True, activation="sigmoid (one independent logit per class)",
        actions=[dict(id=i, name=n, meaning=C.ACTION_MEANING[n],
                      raw_cvat_labels=[r for r, s in C.RAW_ACTION_MAP.items() if s == n]) for i, n in enumerate(C.ACTION_CLASSES)],
        note="Names describe paddle identity under the project convention, not proof of correct chronological order.",
        label_policy=policy,
        sampling_presets={"T8": dict(frames=8, span_s=1.0), "T16": dict(frames=16, span_s=2.0),
                          "T32": dict(frames=32, span_s=4.0)},
        sampling_note="Presets sample frames uniformly in time (using each video's real timestamps) so 25/30/60 FPS videos cover the same duration.")
    C.write_json(ar / "action_labels.json", labels_doc)
    for split in C.SPLITS:
        C.write_json(ar / "annotations" / f"{split}.json", dict(
            schema="arts-action-dataset-v1", split=split, action_classes=list(C.ACTION_CLASSES), label_policy=policy,
            videos=videos[split], clips=[c for c in clips if c["split"] == split]))
    flat = []
    for c in clips:
        r = {k: v for k, v in c.items() if k not in ("events_in_clip",)}
        r["labels"] = ";".join(c["labels"])
        r["multi_hot"] = "".join(map(str, c["multi_hot"]))
        r["mask"] = "".join(map(str, c["mask"]))
        r["mask_strict"] = "".join(map(str, c["mask_strict"]))
        r["events_in_clip"] = ";".join(f"{e['action']}@{e['frame_offset']}" for e in c["events_in_clip"])
        flat.append(r)
    C.write_csv(ar / "clip_manifest.csv", flat)
    C.write_csv(args.out / "reports" / "applied_fixes_action.csv", fixes,
                ["fix_type", "video_id", "label", "frame"])
    # Distribution report.
    dist = []
    for split in C.SPLITS + ("all",):
        ev = [e for e in events_rows if split == "all" or e["split"] == split]
        cl = [c for c in clips if split == "all" or c["split"] == split]
        for i, name in enumerate(C.ACTION_CLASSES):
            dist.append(dict(split=split, action_id=i, action=name,
                             events=sum(e["action_id"] == i for e in ev),
                             videos=len({e["video_id"] for e in ev if e["action_id"] == i}),
                             recording_sets=len({e["recording_set"] for e in ev if e["action_id"] == i}),
                             gt_events=sum(e["action_id"] == i and e["set_type"] == "GT" for e in ev),
                             p_events=sum(e["action_id"] == i and e["set_type"] == "P" for e in ev),
                             positive_clips=sum(c["multi_hot"][i] for c in cl),
                             negative_clips_mask=sum(c["mask"][i] and not c["multi_hot"][i] for c in cl),
                             ignored_clips_mask=sum(not c["mask"][i] for c in cl)))
        dist.append(dict(split=split, action_id="", action="(multi-label clips: >1 positive)",
                         positive_clips=sum(sum(c["multi_hot"]) > 1 for c in cl)))
        dist.append(dict(split=split, action_id="", action="(background-candidate clips)",
                         positive_clips=sum(c["kind"] == "background_candidate" for c in cl)))
    C.write_csv(args.out / "reports" / "action_distribution.csv", dist)
    print(f"events={len(events_rows)} clips={len(clips)} skipped={skipped}", flush=True)
    if args.skip_clips:
        return 0
    exe = ffmpeg_exe()

    def work(c):
        target = ar / c["clip_path"]
        if target.exists():
            return c["clip_id"], None
        got = extract_clip(exe, ar / "videos" / f"{c['video_id']}.mp4", c["clip_start_frame"], c["clip_end_frame"], target)
        return c["clip_id"], (None if got == c["clip_frames"] else f"frames {got} != {c['clip_frames']}")

    bad = []
    with ThreadPoolExecutor(args.workers) as pool:
        for i, (cid, err) in enumerate(pool.map(work, clips), 1):
            if err:
                bad.append(dict(clip_id=cid, error=err))
            if i % 200 == 0:
                print(f"clips {i}/{len(clips)}", flush=True)
    C.write_json(args.out / "work" / "clip_extraction_errors.json", bad)
    print(f"clip extraction errors={len(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
