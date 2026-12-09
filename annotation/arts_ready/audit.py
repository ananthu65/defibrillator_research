"""Independent inventory and annotation-quality audit of ``Checked ALL``.

Read-only.  Requires ``probe_media`` to have run (uses ``work/media/*.json``).

Writes to ``<out>/reports``:
  dataset_inventory.csv, recording_summary.csv, missing_media.csv,
  annotation_issues.csv, manual_review_required.csv, duplicate_tracks.csv,
  class_distribution.csv, action_distribution.csv, applied_fixes.csv,
  annotation_summary.json, frame_flags.json (per-frame review flags used by
  the dataset builders) and overlays/ for high-severity examples.

Severity scale: critical > high > medium > low > info.  ``review`` marks
clinical/annotation consistency candidates that are NOT annotation errors.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from annotation.arts_ready import common as C
from annotation.prepare_checked_yolo import recording_id

SEVERITY_ORDER = ["critical", "high", "medium", "low", "info", "review"]
EXPECTED_SHAPE = {"paddle_apical": "rectangle", "paddle_sternal": "rectangle", "learner_hand": "rectangle",
                  "defibrillator_screen": "rectangle", "shock_symbol": "rectangle",
                  "apical_placement_zone": "polygon", "sternal_placement_zone": "polygon"}
STATIC_CLASSES = {"apical_placement_zone", "sternal_placement_zone", "defibrillator_screen"}


class Issues:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, severity, category, code, task=None, label="", frame_start="", frame_end="",
            track_ids="", details="", action="manual_review", n_frames=""):
        task = task or {}
        self.rows.append(dict(
            issue_id=f"I{len(self.rows)+1:05d}", severity=severity, category=category, code=code,
            canonical_task_id=task.get("canonical_task_id", ""), participant_id=task.get("participant_id", ""),
            camera_view=task.get("camera_view", ""), split=task.get("split", ""), label=label,
            frame_start=frame_start, frame_end=frame_end, n_frames=n_frames, track_ids=track_ids,
            details=details, action=action, overlay=""))
        return self.rows[-1]


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------
def safe_recording_id(name: str) -> str:
    try:
        return recording_id(name)
    except ValueError:
        return ""


def inventory(source: Path, v1: Path, issues: Issues, crc: bool) -> tuple[list[dict], dict]:
    build = C.read_json(v1 / "metadata" / "build_config.json")
    selected = {(r["archive"], r["task_path"]): ("selected", r) for r in build["selected_sources"]}
    for r in build["exclusions"]:
        key = (r["archive"], r.get("task_path") or "")
        status = "xml_export_without_media" if r.get("source_kind") == "xml_export" else "quarantined_for_objects"
        selected[key] = (status, r)
    records, files = [], Counter()
    archive_rows = []
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(source).as_posix()
        if rel.startswith("YOLOv8n_dataset_v1_2026-10-17/"):
            files["derived_dataset_v1:" + path.suffix.lower()] += 1
            continue
        files["source:" + path.suffix.lower()] += 1
        if path.suffix.lower() != ".zip":
            continue
        arow = dict(archive=rel, bytes=path.stat().st_size, entries=0, task_records=0, xml_records=0,
                    media_files=0, nested_zips=0, crc_ok="not_checked")
        try:
            with zipfile.ZipFile(path) as zf:
                names = zf.namelist()
                arow["entries"] = len(names)
                arow["nested_zips"] = sum(n.lower().endswith(".zip") for n in names)
                arow["media_files"] = sum(PurePosixPath(n).suffix.lower() in C.VIDEO_SUFFIXES for n in names)
                if crc:
                    bad = zf.testzip()
                    arow["crc_ok"] = "yes" if bad is None else f"FAILED:{bad}"
                    if bad:
                        issues.add("critical", "media", "zip_crc_failure", details=f"{rel}: {bad}")
                for name in names:
                    if name == "task.json" or name.endswith("/task.json"):
                        arow["task_records"] += 1
                        prefix = name[: -len("task.json")]
                        task = json.loads(zf.read(name))
                        media = [i for i in zf.infolist() if i.filename.startswith(prefix + "data/")
                                 and PurePosixPath(i.filename).suffix.lower() in C.VIDEO_SUFFIXES]
                        ann_name = prefix + "annotations.json"
                        ann_bytes = zf.read(ann_name) if ann_name in names else b""
                        raw_name = PurePosixPath(media[0].filename).name if len(media) == 1 else task.get("name", "")
                        ident = safe_recording_id(raw_name) or safe_recording_id(task.get("name", ""))
                        task_path = prefix.rstrip("/") or "."
                        status, srow = selected.get((rel, task_path), ("duplicate_or_unselected", {}))
                        labels = task.get("labels") or []
                        records.append(dict(
                            record_key=f"{rel}::{task_path}", canonical_task_id=ident,
                            participant_id=ident.rsplit("_", 1)[0] if ident else "",
                            set_type=("GT" if ident.startswith("GT") else "P") if ident else "",
                            camera_view=ident.rsplit("_", 1)[1] if ident else "", archive=rel,
                            task_path=task_path, source_kind="json_backup", selection_status=status,
                            raw_task_name=task.get("name", ""), media_name=raw_name if media else "",
                            media_count=len(media), media_bytes=media[0].file_size if len(media) == 1 else "",
                            media_crc32=f"{media[0].CRC:08x}" if len(media) == 1 else "",
                            cvat_frame_count=int(task.get("data", {}).get("stop_frame", -1)) + 1,
                            cvat_start_frame=task.get("data", {}).get("start_frame", ""),
                            cvat_frame_filter=task.get("data", {}).get("frame_filter", ""),
                            annotation_sha256=C.sha256_bytes(ann_bytes) if ann_bytes else "",
                            label_definitions=json.dumps({l["name"]: l.get("type", "") for l in labels},
                                                         sort_keys=True)))
                    elif name == "annotations.xml" or name.endswith("/annotations.xml"):
                        arow["xml_records"] += 1
                        import xml.etree.ElementTree as ET
                        data = zf.read(name)
                        root = ET.fromstring(data)
                        task = root.find("./meta/task")
                        task = task if task is not None else root.find("./meta/job")
                        raw = (task.findtext("source") or task.findtext("name") or "") if task is not None else ""
                        ident = safe_recording_id(raw)
                        status, _ = selected.get((rel, ""), ("xml_export_unselected", {}))
                        records.append(dict(
                            record_key=f"{rel}::{name}", canonical_task_id=ident,
                            participant_id=ident.rsplit("_", 1)[0] if ident else "",
                            set_type=("GT" if ident.startswith("GT") else "P") if ident else "",
                            camera_view=ident.rsplit("_", 1)[1] if ident else "", archive=rel,
                            task_path=name, source_kind="xml_export", selection_status=status,
                            raw_task_name=raw, media_name="", media_count=0,
                            cvat_frame_count=int(task.findtext("size") or 0) if task is not None else "",
                            annotation_sha256=C.sha256_bytes(data)))
        except zipfile.BadZipFile as exc:
            arow["crc_ok"] = f"BAD_ZIP:{exc}"
            issues.add("critical", "media", "unreadable_zip", details=f"{rel}: {exc}")
        archive_rows.append(arow)
    # Duplicate media / annotation detection across records.
    by_id = defaultdict(list)
    for r in records:
        by_id[r["canonical_task_id"]].append(r)
    for ident, group in by_id.items():
        for r in group:
            r["records_for_id"] = len(group)
        if not ident:
            for r in group:
                issues.add("medium", "inventory", "unrecognized_record_name",
                           details=f"{r['record_key']} raw={r['raw_task_name']!r}", action="flag")
    media_groups = defaultdict(set)
    for r in records:
        if r.get("media_crc32"):
            media_groups[(r["media_crc32"], r["media_bytes"])].add(r["canonical_task_id"])
    for (crc32, size), ids in media_groups.items():
        if len(ids) > 1:
            issues.add("high", "inventory", "same_media_under_different_ids",
                       details=f"crc={crc32} bytes={size} ids={sorted(ids)}")
    meta = dict(archives=archive_rows, file_types=dict(files), build=build)
    return records, meta


# ---------------------------------------------------------------------------
# Per-task annotation audit
# ---------------------------------------------------------------------------
def frame_states(tracks, n_frames):
    """For each track: list of (bbox|None, mode, occluded, outline) per frame."""
    out = []
    for tr in tracks:
        states = []
        for f in range(n_frames):
            poly, mode, occ = tr.state_at(f)
            states.append((C.poly_bbox(poly) if poly else None, mode, occ, poly))
        out.append(states)
    return out


def contiguous(frames):
    frames = sorted(frames)
    if not frames:
        return []
    runs, start, prev = [], frames[0], frames[0]
    for f in frames[1:]:
        if f != prev + 1:
            runs.append((start, prev))
            start = f
        prev = f
    runs.append((start, prev))
    return runs


def audit_task(task: dict, probe: dict, ann, labels_decl: dict, issues: Issues, dup_rows: list,
               frame_flags: dict, fixes: list, stats: dict) -> dict:
    ident = task["canonical_task_id"]
    n = int(probe.get("decoded_frame_count") or task["cvat_frame_count"])
    W, H = int(probe.get("width") or 0), int(probe.get("height") or 0)
    fps = float(probe.get("effective_fps") or 0) or 30.0
    diag = math.hypot(W, H) or 1.0
    tags, shapes, tracks = C.load_annotation_jobs(ann)
    summary = dict(canonical_task_id=ident, tracks=len(tracks), keyframes=sum(len(t.shapes) for t in tracks),
                   standalone_shapes=len(shapes), tags=len(tags))
    # ---- label definitions vs usage -------------------------------------------------
    used_as_tag = Counter(str(t.get("label", "")) for t in tags)
    used_as_track = Counter(t.label for t in tracks)
    for name, typ in labels_decl.items():
        if name in used_as_tag and typ not in ("tag",):
            issues.add("low", "label_definition", "tag_used_with_non_tag_label_type", task, name,
                       details=f"declared type={typ!r}; {used_as_tag[name]} frame tags parsed by structure",
                       action="handled_by_parser")
    for name in set(used_as_tag) | set(used_as_track):
        if name not in labels_decl:
            issues.add("high", "label_definition", "label_used_but_not_declared", task, name)
        if name not in C.RAW_ACTION_MAP and name not in C.OBJECT_TO_ID:
            issues.add("high", "label_definition", "unsupported_label", task, name)
    # ---- tags ----------------------------------------------------------------------
    seen = Counter((str(t.get("label", "")), int(t.get("frame", -1))) for t in tags)
    for (label, frame), count in seen.items():
        if label in C.OBJECT_TO_ID:
            issues.add("high", "tag", "object_label_used_as_frame_tag", task, label, frame, frame,
                       details="object class tagged without geometry; not exported as box or action")
            continue
        if label not in C.RAW_ACTION_MAP:
            continue
        if not 0 <= frame < n:
            issues.add("critical", "tag", "tag_frame_out_of_bounds", task, label, frame, frame,
                       details=f"video frames=0..{n-1}")
        if count > 1:
            issues.add("medium", "tag", "exact_duplicate_tag", task, label, frame, frame,
                       details=f"{count} identical tags at the same frame; collapsed to one in exports",
                       action="auto_fixed")
            fixes.append(dict(fix_type="collapse_exact_duplicate_tag", canonical_task_id=ident, label=label,
                              frame=frame, before=count, after=1,
                              rationale="Identical label+frame tags carry no additional event; kept one."))
    by_label = defaultdict(list)
    by_frame = defaultdict(set)
    for (label, frame) in seen:
        if label in C.RAW_ACTION_MAP:
            by_label[label].append(frame)
            by_frame[frame].add(label)
    for label, frames in by_label.items():
        if len(frames) > 1:
            issues.add("info", "tag", "repeated_action_tag_preserved", task, label, min(frames), max(frames),
                       details=f"frames={sorted(frames)}", action="preserved")
    for frame, labels in by_frame.items():
        if len(labels) > 1:
            issues.add("info", "tag", "simultaneous_action_tags_preserved", task, ";".join(sorted(labels)),
                       frame, frame, details="multi-label event frame", action="preserved")
    # ---- standalone shapes ------------------------------------------------------------
    for s in shapes:
        issues.add("medium", "geometry", "standalone_shape_in_video_task", task, s.get("label", ""),
                   s.get("frame", ""), s.get("frame", ""),
                   details=f"type={s.get('type')} points={len(s.get('points') or [])}; exported only on its frame")
    # ---- keyframe geometry -----------------------------------------------------------
    for ti, tr in enumerate(tracks):
        tid = f"t{ti}"
        if tr.label not in C.OBJECT_TO_ID:
            issues.add("high", "geometry", "track_with_non_object_label", task, tr.label, track_ids=tid)
            continue
        frames = tr.frames
        if len(set(frames)) != len(frames):
            issues.add("high", "geometry", "duplicate_keyframe_index", task, tr.label, track_ids=tid,
                       details=f"keyframes={frames}")
        if tr.shapes and bool(tr.shapes[0].get("outside")):
            issues.add("low", "geometry", "track_starts_outside", task, tr.label, frames[0], frames[0], tid,
                       action="flag")
        if all(bool(s.get("outside")) for s in tr.shapes):
            issues.add("medium", "geometry", "track_never_visible", task, tr.label, track_ids=tid)
        types = Counter(s.get("type") for s in tr.shapes)
        if EXPECTED_SHAPE.get(tr.label) and set(types) - {EXPECTED_SHAPE[tr.label]}:
            issues.add("low", "geometry", "unexpected_shape_type", task, tr.label, track_ids=tid,
                       details=f"types={dict(types)} expected={EXPECTED_SHAPE[tr.label]}", action="flag")
        if len(set(types)) > 1:
            issues.add("medium", "geometry", "shape_type_changes_within_track", task, tr.label, track_ids=tid,
                       details=str(dict(types)))
        npts = {len(s.get("points") or []) for s in tr.shapes if s.get("type") == "polygon"}
        if len(npts) > 1:
            issues.add("low", "geometry", "polygon_vertex_count_changes", task, tr.label, track_ids=tid,
                       details=f"vertex counts={sorted(p//2 for p in npts)}; interpolated frames use bbox approximation",
                       action="flag")
        for s in tr.shapes:
            f = int(s.get("frame", -1))
            if not 0 <= f < n:
                issues.add("high", "geometry", "keyframe_out_of_video_range", task, tr.label, f, f, tid)
            if s.get("outside"):
                continue
            pts = s.get("points") or []
            if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in pts):
                issues.add("critical", "geometry", "non_finite_coordinates", task, tr.label, f, f, tid)
                continue
            poly = C.shape_polygon(s)
            if poly is None:
                issues.add("high", "geometry", "invalid_point_count", task, tr.label, f, f, tid,
                           details=f"type={s.get('type')} values={len(pts)}")
                continue
            bb = C.poly_bbox(poly)
            if s.get("type") == "rectangle" and (abs(pts[2] - pts[0]) < 1 or abs(pts[3] - pts[1]) < 1):
                issues.add("high", "geometry", "zero_size_rectangle", task, tr.label, f, f, tid,
                           details=f"points={pts}")
            if s.get("type") == "polygon":
                if len(poly) < 3:
                    issues.add("high", "geometry", "polygon_too_few_points", task, tr.label, f, f, tid)
                elif C.polygon_area(poly) < 4.0:
                    issues.add("high", "geometry", "degenerate_polygon", task, tr.label, f, f, tid,
                               details=f"area={C.polygon_area(poly):.2f}px")
                elif C.polygon_self_intersects(poly):
                    issues.add("medium", "geometry", "self_intersecting_polygon", task, tr.label, f, f, tid,
                               details=f"vertices={len(poly)}; bbox export unaffected")
            if W and H:
                over = max(-bb.x1, -bb.y1, bb.x2 - W, bb.y2 - H)
                if over > 1:
                    sev = "low" if over < 0.05 * max(W, H) else "medium"
                    issues.add(sev, "geometry", "keyframe_outside_image", task, tr.label, f, f, tid,
                               details=f"exceeds image by {over:.1f}px (image {W}x{H}); clipped in exports",
                               action="auto_fixed")
                if 0 < bb.w * bb.h < 0.0001 * W * H or (bb.area > 0 and min(bb.w, bb.h) < 4):
                    issues.add("medium", "geometry", "very_small_shape", task, tr.label, f, f, tid,
                               details=f"bbox {bb.w:.1f}x{bb.h:.1f}px")
            if float(s.get("rotation", 0) or 0):
                stats["rotated_keyframes"] += 1
    # ---- dense per-frame states ---------------------------------------------------------
    obj_tracks = [(f"t{i}", t) for i, t in enumerate(tracks) if t.label in C.OBJECT_TO_ID]
    states = frame_states([t for _, t in obj_tracks], n)
    active_by_class = defaultdict(lambda: [[] for _ in range(n)])
    for (tid, tr), st in zip(obj_tracks, states):
        for f, (bb, mode, occ, poly) in enumerate(st):
            if bb is not None:
                active_by_class[tr.label][f].append((tid, bb, mode))
                stats["active_instances"][tr.label] += 1
                if occ:
                    stats["occluded_instances"][tr.label] += 1
                if mode == "approx_bbox":
                    stats["approx_bbox_instances"][tr.label] += 1
    for s in shapes:
        poly = C.shape_polygon(s)
        lab = s.get("label", "")
        f = int(s.get("frame", -1))
        if poly and lab in C.OBJECT_TO_ID and 0 <= f < n:
            active_by_class[lab][f].append(("standalone", C.poly_bbox(poly), "standalone"))
    # Count consistency.
    for label, per_frame in active_by_class.items():
        maxn = C.MAX_ACTIVE.get(label)
        counts = Counter(len(x) for x in per_frame)
        stats["count_hist"][label].update(counts)
        if maxn is None:
            multi = [f for f in range(n) if len(per_frame[f]) > 1]
            if multi:
                issues.add("info", "count", "multiple_learner_hand_instances", task, label, multi[0], multi[-1],
                           details=f"{len(multi)} frames with >1 instance (no maximum enforced)",
                           action="flag", n_frames=len(multi))
            continue
        viol = defaultdict(list)
        for f in range(n):
            if len(per_frame[f]) > maxn:
                key = tuple(sorted(t for t, _, _ in per_frame[f]))
                viol[key].append(f)
        for key, frames in viol.items():
            for a, b in contiguous(frames):
                ious, held = [], set()
                for f in range(a, b + 1):
                    inst = per_frame[f]
                    for i in range(len(inst)):
                        if inst[i][2] == "held":
                            held.add(inst[i][0])
                        for j in range(i + 1, len(inst)):
                            ious.append(C.iou(inst[i][1], inst[j][1]))
                miou = statistics.mean(ious) if ious else 0.0
                code = "duplicate_overlapping_annotation" if miou > 0.5 else "multiple_active_instances"
                hint = f"; held after last keyframe without outside: {sorted(held)}" if held else ""
                row = issues.add("high", "count", code, task, label, a, b, ";".join(key),
                                 details=f"{len(key)} active {label} (max {maxn}); mean pairwise IoU={miou:.2f}{hint}",
                                 n_frames=b - a + 1)
                for f in range(a, b + 1):
                    frame_flags.setdefault(ident, {}).setdefault(str(f), []).append(row["issue_id"])
    # Duplicate track pairs (same label, overlapping lifetimes, high IoU).
    for i in range(len(obj_tracks)):
        for j in range(i + 1, len(obj_tracks)):
            (ta, a), (tb, b) = obj_tracks[i], obj_tracks[j]
            if a.label != b.label:
                continue
            both = [(states[i][f][0], states[j][f][0]) for f in range(n)
                    if states[i][f][0] is not None and states[j][f][0] is not None]
            if not both:
                continue
            ious = [C.iou(x, y) for x, y in both]
            dup_rows.append(dict(canonical_task_id=ident, split=task.get("split", ""), label=a.label,
                                 track_a=ta, track_b=tb, overlapping_frames=len(both),
                                 mean_iou=round(statistics.mean(ious), 3), max_iou=round(max(ious), 3),
                                 frames_iou_gt_0_5=sum(v > 0.5 for v in ious),
                                 likely_duplicate=statistics.mean(ious) > 0.5,
                                 enforced_max_active=C.MAX_ACTIVE.get(a.label, "")))
    # Temporal continuity per track.
    for (tid, tr), st in zip(obj_tracks, states):
        prev = None
        gaps, jumps, sizes = 0, [], []
        visible = [f for f in range(n) if st[f][0] is not None]
        for f in range(n):
            bb = st[f][0]
            if bb is not None and prev is not None and prev[0] == f - 1:
                pb = prev[1]
                d = math.hypot(bb.cx - pb.cx, bb.cy - pb.cy) / diag
                if d > 0.15:
                    jumps.append((f, d))
                if pb.area > 0 and bb.area > 0:
                    r = max(bb.area / pb.area, pb.area / bb.area)
                    if r > 3:
                        sizes.append((f, r))
            if bb is not None:
                if prev is not None and prev[0] < f - 1:
                    gaps += 1
                prev = (f, bb)
        for f, d in jumps:
            issues.add("medium", "temporal", "position_jump", task, tr.label, f - 1, f, tid,
                       details=f"centre moved {d*100:.1f}% of image diagonal in one frame", action="manual_review")
        for f, r in sizes:
            issues.add("medium", "temporal", "size_jump", task, tr.label, f - 1, f, tid,
                       details=f"area changed {r:.1f}x in one frame")
        if gaps:
            issues.add("info", "temporal", "track_disappears_and_reappears", task, tr.label, visible[0], visible[-1],
                       tid, details=f"{gaps} gap(s) via outside keyframes (may be occlusion/leaving frame)",
                       action="flag")
        if tr.label in STATIC_CLASSES and visible:
            cx = [st[f][0].cx for f in visible]
            cy = [st[f][0].cy for f in visible]
            span = math.hypot(max(cx) - min(cx), max(cy) - min(cy)) / diag
            if span > 0.25:
                issues.add("low", "temporal", "static_object_large_displacement", task, tr.label, visible[0],
                           visible[-1], tid, details=f"centre range {span*100:.1f}% of diagonal (camera motion?)",
                           action="flag")
    # Shock symbol versus screen.
    out_frames, no_screen = [], []
    for f in range(n):
        for _, sb, _ in active_by_class["shock_symbol"][f]:
            screens = active_by_class["defibrillator_screen"][f]
            if not screens:
                no_screen.append(f)
            elif max(C.containment(sb, s) for _, s, _ in screens) < 0.5:
                out_frames.append(f)
    for a, b in contiguous(out_frames):
        row = issues.add("medium", "consistency", "shock_symbol_outside_screen_box", task, "shock_symbol", a, b,
                         details="<50% of shock box inside any active screen box", n_frames=b - a + 1)
        for f in range(a, b + 1):
            frame_flags.setdefault(ident, {}).setdefault(str(f), []).append(row["issue_id"])
    for a, b in contiguous(no_screen):
        issues.add("low", "consistency", "shock_symbol_without_screen_annotation", task, "shock_symbol", a, b,
                   details="screen not annotated while shock symbol active", action="flag", n_frames=b - a + 1)
    # ---- action/evidence review candidates ---------------------------------------------
    def present(label, f, before_s, after_s):
        lo, hi = max(0, int(f - before_s * fps)), min(n - 1, int(f + after_s * fps))
        return any(active_by_class[label][k] for k in range(lo, hi + 1)) if label in active_by_class else False

    def near_zone(paddle, zone, f):
        for _, pb, _ in active_by_class[paddle][f]:
            for _, zb, _ in active_by_class[zone][f]:
                m = 0.25 * max(zb.w, zb.h)
                if zb.x1 - m <= pb.cx <= zb.x2 + m and zb.y1 - m <= pb.cy <= zb.y2 + m:
                    return True
        return False

    shock_frames = sorted(by_label.get("shock_delivered_on_screen", []) + by_label.get("both_paddle_buttons_pressed", []))
    for (raw, frame) in seen:
        std = C.RAW_ACTION_MAP.get(raw)
        if not std or not 0 <= frame < n:
            continue
        notes = []
        if std == "gel_applied" and not present("learner_hand", frame, 1.0, 1.0):
            notes.append("no learner_hand (gel-bottle target) annotated within ±1.0 s")
        if std == "first_paddle_taken" and not present("paddle_apical", frame, 0.5, 1.0):
            notes.append("no paddle_apical annotated within −0.5/+1.0 s")
        if std == "second_paddle_taken" and not present("paddle_sternal", frame, 0.5, 1.0):
            notes.append("no paddle_sternal annotated within −0.5/+1.0 s")
        if std == "first_paddle_firmly_on_the_chest":
            if not present("paddle_apical", frame, 0.5, 0.5):
                notes.append("no paddle_apical annotated within ±0.5 s")
            elif "apical_placement_zone" in active_by_class and not near_zone("paddle_apical", "apical_placement_zone", frame):
                notes.append("apical paddle centre not near the apical placement zone at the tag frame")
        if std in ("paddles_firmly_on_chest", "both_paddle_buttons_pressed"):
            missing = [p for p in ("paddle_apical", "paddle_sternal") if not present(p, frame, 0.5, 0.5)]
            if missing:
                notes.append(f"{'/'.join(missing)} not annotated within ±0.5 s")
        if std == "shock_delivered_on_screen" and not present("shock_symbol", frame, 1.0, 1.0):
            notes.append("no shock_symbol annotated within ±1.0 s")
        if std == "paddles_removed_after_shock" and shock_frames and frame < shock_frames[0]:
            notes.append("tag precedes every shock/button tag in this view (may be genuine student behaviour)")
        if std == "paddles_removed_after_shock" and not shock_frames:
            notes.append("no shock or button-press tag in this view (may be not visible or not performed)")
        for note in notes:
            issues.add("review", "consistency_review", "action_evidence_review_candidate", task, std, frame, frame,
                       details=note + "; NOT an annotation error by itself", action="manual_review_optional")
    summary.update(width=W, height=H, frames=n)
    return summary


# ---------------------------------------------------------------------------
# Overlays
# ---------------------------------------------------------------------------
def render_overlay(out: Path, row: dict, task_tracks, probe: dict, exe: str) -> str:
    from PIL import Image, ImageDraw
    ident = row["canonical_task_id"]
    frame = int(row["frame_start"])
    proxy = out / "datasets" / "action_recognition" / "videos" / f"{ident}.mp4"
    target = out / "reports" / "overlays" / f"{row['issue_id']}_{row['code']}_{ident}_f{frame:06d}.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run([exe, "-nostdin", "-loglevel", "error", "-i", str(proxy), "-vf",
                          f"select=eq(n\\,{frame}),scale=iw*2:ih*2", "-frames:v", "1", "-fps_mode", "passthrough",
                          "-y", str(target)], capture_output=True, text=True)
    if res.returncode or not target.exists():
        return ""
    img = Image.open(target).convert("RGB")
    sx = img.width / max(1, probe["width"])
    sy = img.height / max(1, probe["height"])
    draw = ImageDraw.Draw(img)
    flagged = set(str(row["track_ids"]).split(";"))
    for i, tr in enumerate(task_tracks):
        poly, mode, _ = tr.state_at(frame)
        if not poly:
            continue
        tid = f"t{i}"
        color = (255, 40, 40) if tid in flagged else (60, 220, 60)
        pts = [(x * sx, y * sy) for x, y in poly]
        draw.line(pts + pts[:1], fill=color, width=3 if tid in flagged else 1)
        draw.text((pts[0][0] + 3, pts[0][1] + 3), f"{tr.label}[{tid}] {mode}", fill=color)
    draw.rectangle([0, 0, img.width, 18], fill=(0, 0, 0))
    draw.text((4, 3), f"{row['issue_id']} {row['code']} {ident} frame {frame} (red = flagged tracks)", fill=(255, 255, 0))
    img.save(target, quality=90)
    return target.relative_to(out).as_posix()


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=C.DEFAULT_SOURCE)
    ap.add_argument("--v1", type=Path, default=C.DEFAULT_V1)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--no-crc", action="store_true", help="skip full ZIP CRC verification")
    ap.add_argument("--max-overlays-per-code", type=int, default=6)
    args = ap.parse_args()
    rep = args.out / "reports"
    issues = Issues()
    print("Inventorying archives (CRC check %s)..." % ("off" if args.no_crc else "on"), flush=True)
    records, meta = inventory(args.source, args.v1, issues, not args.no_crc)
    build = meta["build"]
    probes = {p.stem: C.read_json(p) for p in (args.out / "work" / "media").glob("*.json")}
    split_of = build["assignments"]
    # Selected tasks = selected + quarantined JSON tasks.
    sel = [r for r in records if r["selection_status"] in ("selected", "quarantined_for_objects")]
    by_key = {(r["archive"], r["task_path"]): r for r in sel}
    for r in sel:
        r["split"] = split_of.get(r["participant_id"], "")
    stats = dict(rotated_keyframes=0, active_instances=Counter(), occluded_instances=Counter(),
                 approx_bbox_instances=Counter(), count_hist=defaultdict(Counter))
    dup_rows, frame_flags, fixes, summaries = [], {}, [], []
    tag_rows, track_rows = [], []
    tracks_cache = {}
    for r in sorted(sel, key=lambda x: x["canonical_task_id"]):
        ident = r["canonical_task_id"]
        probe = probes.get(ident)
        if not probe:
            issues.add("critical", "media", "probe_missing", r)
            continue
        if probe.get("status") != "ok":
            issues.add("critical", "media", "frame_count_mismatch", r,
                       details=f"cvat={probe.get('cvat_frame_count')} decoded={probe.get('decoded_frame_count')}")
        if probe.get("variable_frame_rate"):
            issues.add("medium", "media", "variable_frame_rate", r,
                       details=f"irregular intervals={probe.get('irregular_intervals')} cv={probe.get('frame_interval_cv'):.3f}; "
                               "timestamps taken from decoded PTS", action="handled_by_pts")
        if probe.get("non_monotonic_pts"):
            issues.add("high", "media", "non_monotonic_timestamps", r, details=str(probe.get("non_monotonic_pts")))
        if r["selection_status"] == "quarantined_for_objects":
            reason = next((e["reason"] for e in build["exclusions"] if e["canonical_task_id"] == ident), "")
            issues.add("high", "inventory", "v1_object_quarantine_carried_forward", r, details=reason,
                       action="excluded_from_object_detection")
        with zipfile.ZipFile(args.source / r["archive"]) as zf:
            prefix = "" if r["task_path"] == "." else r["task_path"] + "/"
            ann = json.loads(zf.read(prefix + "annotations.json"))
        labels_decl = json.loads(r["label_definitions"])
        summaries.append(audit_task(r, probe, ann, labels_decl, issues, dup_rows, frame_flags, fixes, stats))
        tags, shapes, tracks = C.load_annotation_jobs(ann)
        tracks_cache[ident] = tracks
        for t in tags:
            tag_rows.append(dict(canonical_task_id=ident, split=r["split"], label=t.get("label", ""),
                                 frame=int(t.get("frame", -1))))
        for t in tracks:
            track_rows.append(dict(canonical_task_id=ident, split=r["split"], label=t.label))
    # GT01_LL training-view exclusion carried forward.
    for ident, reason in (build.get("training_view_exclusions") or {}).items():
        r = next((x for x in sel if x["canonical_task_id"] == ident), {"canonical_task_id": ident})
        issues.add("high", "inventory", "v1_training_view_exclusion_carried_forward", r, details=reason,
                   action="excluded_from_object_detection")
    # ---- inventory csv --------------------------------------------------------------
    inv_rows = []
    for r in records:
        p = probes.get(r["canonical_task_id"]) if r["selection_status"] in ("selected", "quarantined_for_objects") else None
        row = dict(r)
        row.pop("label_definitions", None)
        if p:
            row.update(media_sha256=p.get("media_sha256"), codec=p.get("codec"), width=p.get("width"),
                       height=p.get("height"), rotation_deg=p.get("rotation_deg"), nominal_fps=p.get("nominal_fps"),
                       effective_fps=round(p.get("effective_fps") or 0, 4), mean_fps=round(p.get("mean_fps") or 0, 4),
                       decoded_frame_count=p.get("decoded_frame_count"), duration_s=round(p.get("duration_s") or 0, 3),
                       variable_frame_rate=p.get("variable_frame_rate"), pts_first_s=p.get("pts_first_s"),
                       frame_count_matches_cvat=p.get("frame_count_matches_cvat"), split=split_of.get(r["participant_id"], ""))
        inv_rows.append(row)
    C.write_csv(rep / "dataset_inventory.csv", inv_rows)
    C.write_csv(rep / "archive_inventory.csv", meta["archives"])
    # Label-definition mismatch summary across all records.
    decl = Counter()
    for r in records:
        for name, typ in json.loads(r.get("label_definitions") or "{}").items():
            decl[(name, typ)] += 1
    # ---- recording summary -----------------------------------------------------------
    tag_count = defaultdict(Counter)
    for t in tag_rows:
        tag_count[t["canonical_task_id"]][t["label"]] += 1
    trk_count = defaultdict(Counter)
    for t in track_rows:
        trk_count[t["canonical_task_id"]][t["label"]] += 1
    rec_rows = []
    issue_count = defaultdict(Counter)
    for i in issues.rows:
        issue_count[i["canonical_task_id"]][i["severity"]] += 1
    for s in summaries:
        ident = s["canonical_task_id"]
        p = probes.get(ident, {})
        r = next(x for x in sel if x["canonical_task_id"] == ident)
        rec_rows.append(dict(
            canonical_task_id=ident, participant_id=r["participant_id"], set_type=r["set_type"],
            camera_view=r["camera_view"], split=r["split"], selection_status=r["selection_status"],
            annotation_source=next((b.get("annotation_source", "") for b in build["selected_sources"] + build["exclusions"]
                                    if b.get("canonical_task_id") == ident), ""),
            width=p.get("width"), height=p.get("height"), effective_fps=round(p.get("effective_fps") or 0, 3),
            frames=p.get("decoded_frame_count"), duration_s=round(p.get("duration_s") or 0, 2),
            vfr=p.get("variable_frame_rate"), tracks=s["tracks"], keyframes=s["keyframes"],
            standalone_shapes=s["standalone_shapes"], tags=s["tags"],
            **{f"tag:{C.RAW_ACTION_MAP.get(k, k)}": v for k, v in sorted(tag_count[ident].items())},
            **{f"track:{k}": v for k, v in sorted(trk_count[ident].items())},
            **{f"issues_{k}": v for k, v in issue_count[ident].items()}))
    C.write_csv(rep / "recording_summary.csv", rec_rows)
    # ---- distributions ---------------------------------------------------------------
    cls_rows = []
    for name in C.OBJECT_CLASSES:
        cls_rows.append(dict(class_id=C.OBJECT_TO_ID[name], class_name=name,
                             tracks=sum(1 for t in track_rows if t["label"] == name),
                             tasks_with_class=len({t["canonical_task_id"] for t in track_rows if t["label"] == name}),
                             active_frame_instances_all_frames=stats["active_instances"][name],
                             occluded_frame_instances=stats["occluded_instances"][name],
                             approx_bbox_frame_instances=stats["approx_bbox_instances"][name],
                             frames_with_0=stats["count_hist"][name][0], frames_with_1=stats["count_hist"][name][1],
                             frames_with_2plus=sum(v for k, v in stats["count_hist"][name].items() if k >= 2),
                             meaning=C.OBJECT_MEANING[name]))
    C.write_csv(rep / "class_distribution_source_all_frames.csv", cls_rows)
    act_rows = []
    for raw, std in C.RAW_ACTION_MAP.items():
        for split in C.SPLITS + ("all",):
            rows = [t for t in tag_rows if t["label"] == raw and (split == "all" or t["split"] == split)]
            act_rows.append(dict(action_id=C.ACTION_TO_ID[std], action=std, raw_cvat_label=raw, split=split,
                                 tags_raw=len(rows), unique_tags=len({(t["canonical_task_id"], t["frame"]) for t in rows}),
                                 videos=len({t["canonical_task_id"] for t in rows}),
                                 recording_sets=len({t["canonical_task_id"].rsplit("_", 1)[0] for t in rows})))
    C.write_csv(rep / "action_distribution_source.csv", act_rows)
    # ---- missing media ---------------------------------------------------------------
    present_ids = {r["canonical_task_id"] for r in records}
    missing = []
    for r in records:
        if r["selection_status"] == "xml_export_without_media":
            missing.append(dict(canonical_task_id=r["canonical_task_id"], reason="Corrected XML export has no embedded "
                                "video inside Checked ALL; candidate media exist outside the authorized source",
                                archive=r["archive"], status="excluded"))
    for n_ in range(1, 58):
        for v in ("LL", "LS", "T"):
            ident = f"P{n_:02d}_{v}"
            if ident not in present_ids:
                reason = ("Reserved held-out ID with no annotation export (raw video exists in DATA/30)"
                          if n_ in (9, 10, 11) else "No annotation record in Checked ALL")
                missing.append(dict(canonical_task_id=ident, reason=reason, archive="", status="absent"))
    for ident, p in probes.items():
        if p.get("status") != "ok":
            missing.append(dict(canonical_task_id=ident, reason="decoded frame count disagrees with CVAT",
                                archive=p.get("archive"), status="error"))
    C.write_csv(rep / "missing_media.csv", missing, ["canonical_task_id", "reason", "archive", "status"])
    # ---- overlays for high-severity examples -----------------------------------------
    from annotation.arts_ready.probe_media import ffmpeg_exe
    exe = ffmpeg_exe()
    per_code = Counter()
    for row in issues.rows:
        if row["severity"] in ("critical", "high", "medium") and row["frame_start"] != "" and \
                row["canonical_task_id"] in tracks_cache and row["category"] in ("count", "geometry", "temporal", "consistency"):
            if per_code[row["code"]] >= args.max_overlays_per_code:
                continue
            path = render_overlay(args.out, row, tracks_cache[row["canonical_task_id"]],
                                  probes[row["canonical_task_id"]], exe)
            if path:
                row["overlay"] = path
                per_code[row["code"]] += 1
    # ---- write issue tables --------------------------------------------------------
    issues.rows.sort(key=lambda r: (SEVERITY_ORDER.index(r["severity"]), r["code"], r["canonical_task_id"],
                                    str(r["frame_start"]).zfill(8)))
    fields = list(issues.rows[0].keys())
    C.write_csv(rep / "annotation_issues.csv", issues.rows, fields)
    manual = [r for r in issues.rows if r["action"] in ("manual_review",) or r["severity"] in ("critical", "high")]
    C.write_csv(rep / "manual_review_required.csv", manual, fields)
    C.write_csv(rep / "manual_review_optional_action_evidence.csv",
                [r for r in issues.rows if r["severity"] == "review"], fields)
    C.write_csv(rep / "duplicate_tracks.csv", dup_rows,
                ["canonical_task_id", "split", "label", "track_a", "track_b", "overlapping_frames", "mean_iou",
                 "max_iou", "frames_iou_gt_0_5", "likely_duplicate", "enforced_max_active"])
    C.write_csv(rep / "applied_fixes_annotation.csv", fixes)
    C.write_json(args.out / "work" / "frame_flags.json", frame_flags)
    sev = Counter(r["severity"] for r in issues.rows)
    codes = Counter((r["severity"], r["code"]) for r in issues.rows)
    summary = dict(
        generated="ARTS training-ready v1 audit",
        source_root="<SOURCE_ROOT> = local 'Anotated New/Checked ALL' folder (paths below are relative to it)",
        archives=len(meta["archives"]), archive_crc_failures=sum(1 for a in meta["archives"] if a["crc_ok"] not in ("yes", "not_checked")),
        task_records=len(records), json_task_records=sum(r["source_kind"] == "json_backup" for r in records),
        xml_records=sum(r["source_kind"] == "xml_export" for r in records),
        distinct_video_ids=len({r["canonical_task_id"] for r in records}),
        selected_videos_audited=len(summaries),
        selected_by_status=dict(Counter(r["selection_status"] for r in sel)),
        recording_sets_audited=len({r["participant_id"] for r in sel}),
        gt_sets=len({r["participant_id"] for r in sel if r["set_type"] == "GT"}),
        p_sets=len({r["participant_id"] for r in sel if r["set_type"] == "P"}),
        camera_views=dict(Counter(r["camera_view"] for r in sel)),
        total_frames=sum(s["frames"] for s in summaries),
        total_tracks=sum(s["tracks"] for s in summaries), total_keyframes=sum(s["keyframes"] for s in summaries),
        total_tags=len(tag_rows), rotated_keyframes=stats["rotated_keyframes"],
        vfr_videos=sum(1 for p in probes.values() if p.get("variable_frame_rate")),
        frame_count_mismatches=sum(1 for p in probes.values() if p.get("status") != "ok"),
        fps_values=dict(Counter(round(p.get("effective_fps") or 0, 2) for p in probes.values())),
        label_declarations=[dict(label=k[0], declared_type=k[1], records=v) for k, v in sorted(decl.items())],
        issues_by_severity=dict(sev),
        issues_by_code=[dict(severity=k[0], code=k[1], count=v) for k, v in sorted(codes.items(),
                        key=lambda kv: (SEVERITY_ORDER.index(kv[0][0]), -kv[1]))],
        auto_fixed=sum(1 for r in issues.rows if r["action"] == "auto_fixed"),
        manual_review_rows=len(manual),
        duplicate_track_pairs_likely=sum(1 for d in dup_rows if d["likely_duplicate"]),
        file_types=meta["file_types"])
    C.write_json(rep / "annotation_summary.json", summary)
    print(json.dumps({k: summary[k] for k in ("task_records", "selected_videos_audited", "total_frames",
                                              "total_tags", "issues_by_severity", "auto_fixed")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
