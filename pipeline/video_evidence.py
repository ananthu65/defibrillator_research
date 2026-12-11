"""Derive traceable, experimental evidence from synchronized video detections."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from math import hypot
from statistics import median

from schemas.event import Event

PLACEMENTS = {
    "apical": ("paddle_apical", "apical_placement_zone"),
    "sternal": ("paddle_sternal", "sternal_placement_zone"),
}


@dataclass(frozen=True)
class GeometrySettings:
    # Initial research settings, independently validated for detector output before standard use.
    minimum_box_score: float = 0.5
    duplicate_iou: float = 0.6
    paddle_overlap: float = 0.5
    steady_frames: int = 5
    centre_motion_fraction: float = 0.02
    exit_frames: int = 5
    gel_max_gap: float = 0.05
    gel_nearer_ratio: float = 2.0
    gel_dwell_frames: int = 10
    gel_match_seconds: float = 1.0


def _intersection(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def _area(box):
    return (box[2] - box[0]) * (box[3] - box[1])


def _iou(a, b):
    common = _intersection(a, b)
    return common / (_area(a) + _area(b) - common)


def _point(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _gap(a, b):
    return hypot(max(0, a[0] - b[2], b[0] - a[2]), max(0, a[1] - b[3], b[1] - a[3]))


def _select_boxes(master, stream_id, settings):
    detections = {box["id"]: box for box in master["object_detections"]}
    ambiguous, duplicates = Counter(), Counter()
    data = []
    for frame in master["frames"]:
        if frame["stream_id"] != stream_id or not frame["analyzed"]:
            continue
        grouped = defaultdict(list)
        for ref in frame["detection_ids"]:
            box = detections[ref]
            if box["confidence"] is not None and box["confidence"] >= settings.minimum_box_score:
                grouped[box["class_name"]].append(box)
        selected = {}
        for label, boxes in grouped.items():
            best = max(boxes, key=lambda box: (box["confidence"], box["id"]))
            if any(_iou(best["bbox_xyxy_px"], box["bbox_xyxy_px"]) < settings.duplicate_iou
                   for box in boxes if box is not best):
                ambiguous[label] += 1
                continue
            duplicates[label] += len(boxes) - 1
            selected[label] = best
        data.append((frame, selected))
    return data, dict(ambiguous), {label: count for label, count in duplicates.items() if count}


def _placement_events(data, name, diagonal, step, settings, stream):
    paddle_label, zone_label = PLACEMENTS[name]
    stable, number, outside_count = [], 0, 0
    last_out, entry, previous = None, None, None
    armed = False
    results = []
    metrics = {"paired_frames": 0, "inside_frames": 0, "peak_overlap": None}
    for frame, boxes in data:
        ts = frame["timestamp_s"]
        paddle, zone = boxes.get(paddle_label), boxes.get(zone_label)
        if paddle is None or zone is None:
            stable, outside_count = [], 0
            last_out, entry, previous, armed = None, None, None, False
            continue
        bounds = paddle["bbox_xyxy_px"]
        zone_bounds = zone["bbox_xyxy_px"]
        if previous and (ts - previous[0] > step * 1.8 or _gap(zone_bounds, previous[1]) > 0):
            stable, outside_count = [], 0
            last_out, entry, armed = None, None, False
        previous = (ts, zone_bounds)
        overlap = _intersection(bounds, zone_bounds) / _area(bounds)
        metrics["paired_frames"] += 1
        metrics["peak_overlap"] = max(overlap, metrics["peak_overlap"] or 0)
        if overlap < settings.paddle_overlap:
            stable, entry = [], None
            outside_count += 1
            last_out = (ts, paddle, zone)
            armed = armed or outside_count >= settings.exit_frames
            continue
        outside_count = 0
        metrics["inside_frames"] += 1
        if not armed:
            continue
        if entry is None:
            entry = ts
        point = _point(bounds)
        if stable and (hypot(point[0] - stable[0][1][0], point[1] - stable[0][1][1])
                       > diagonal * settings.centre_motion_fraction
                       or _gap(zone_bounds, stable[0][5]["bbox_xyxy_px"]) > 0):
            stable = []
        stable.append((ts, point, frame["frame_index"], overlap, paddle, zone))
        if len(stable) < settings.steady_frames:
            continue
        start = stable[0]
        evidence = [*last_out[1:], *(box for item in stable for box in item[4:])]
        refs = [box["id"] for box in evidence]
        number += 1
        confidence = min(box["confidence"] for box in evidence)
        results.append(Event(f"{name}_paddle_placed", start[0], start[0], "video", confidence,
            evidence_type="inferred", camera_angle=stream.get("camera"), event_id=f"geometry-{name}-{number}",
            metadata={"method": "runtime_paddle_overlap_v1", "derived_placement": True, "experimental": True,
                      "stream_id": stream["id"], "frame_index": start[2], "stable_through_s": stable[-1][0],
                      "last_outside_s": last_out[0], "entered_zone_s": entry,
                      "min_paddle_overlap": round(min(s[3] for s in stable), 4),
                      "inferred_from": refs, "supporting_detection_ids": refs,
                      "confidence_kind": "minimum_supporting_box_score"}))
        stable, armed = [], False
    return results, metrics


def _gel_events(data, master, diagonal, step, settings, stream):
    visits, active = [], []
    for frame, boxes in data:
        bottle = boxes.get("learner_hand")
        zones = {name: boxes.get(pair[1]) for name, pair in PLACEMENTS.items()}
        candidate = None
        if bottle and all(zones.values()):
            gaps = sorted((_gap(bottle["bbox_xyxy_px"], zone["bbox_xyxy_px"]) / diagonal, name)
                          for name, zone in zones.items())
            (near, name), (far, _) = gaps
            if near <= settings.gel_max_gap and far > near and far >= settings.gel_nearer_ratio * near:
                candidate = (frame["timestamp_s"], name, frame["frame_index"], near, bottle, zones[name])
        if active and (candidate is None or candidate[1] != active[-1][1] or candidate[0] - active[-1][0] > step * 1.8):
            if len(active) >= settings.gel_dwell_frames:
                visits.append(active)
            active = []
        if candidate is not None:
            active.append(candidate)
    if len(active) >= settings.gel_dwell_frames:
        visits.append(active)

    tags = [event for event in master["events"] if event["event_name"] == "gel_applied" and event["confidence"] is not None
            and event["stream_id"] == stream["id"]]
    associations = []
    for event in tags:
        ts = event["start_s"]
        nearby = sorted((max(v[0][0] - ts, ts - v[-1][0], 0), index) for index, v in enumerate(visits))
        if not nearby or nearby[0][0] > settings.gel_match_seconds:
            continue
        distance, index = nearby[0]
        if any(d - distance <= step and visits[i][0][1] != visits[index][0][1] for d, i in nearby[1:]):
            continue
        associations.append((distance, -event["confidence"], index, event["id"], event))
    used, results = set(), []
    for _, _, index, _, event in sorted(associations):
        if index in used:
            continue
        used.add(index)
        visit = visits[index]
        centre = min(visit, key=lambda item: abs(item[0] - event["start_s"]))
        refs = [box["id"] for item in visit for box in item[4:]]
        confidence = min(event["confidence"], *(box["confidence"] for item in visit for box in item[4:]))
        results.append(Event(f"{visit[0][1]}_gel_applied", event["start_s"], event["end_s"], "video", confidence,
            evidence_type="inferred", camera_angle=stream.get("camera"), event_id=f"geometry-gel-{index}",
            metadata={"method": "runtime_gel_tag_and_proximity_v1", "experimental": True,
                      "derived_gel_application": True, "stream_id": stream["id"],
                      "frame_index": centre[2], "visit_start_s": visit[0][0], "visit_end_s": visit[-1][0],
                      "min_normalized_gap": round(min(item[3] for item in visit), 5),
                      "inferred_from": [event["id"], *refs], "supporting_detection_ids": refs,
                      "confidence_kind": "minimum_action_and_supporting_box_score"}))
    return results


def derive_video_evidence(master, settings=GeometrySettings()):
    streams = [stream for stream in master["streams"] if stream["type"] == "video"]
    if len(streams) != 1:
        raise ValueError("Evidence derivation requires exactly one video stream.")
    stream = streams[0]
    data, ambiguous, duplicates = _select_boxes(master, stream["id"], settings)
    diagonal = hypot(stream["width"], stream["height"])
    steps = [b[0]["timestamp_s"] - a[0]["timestamp_s"] for a, b in zip(data, data[1:])]
    step = median(steps) if steps else 1 / 30
    events, placement_metrics = [], {}
    for name, (_, zone_label) in PLACEMENTS.items():
        placements, metrics = _placement_events(data, name, diagonal, step, settings, stream)
        events.extend(placements)
        metrics["zone_box_frames"] = sum(zone_label in boxes for _, boxes in data)
        placement_metrics[name] = metrics
    events += _gel_events(data, master, diagonal, step, settings, stream)
    return {"settings": asdict(settings), "ambiguous_frames_by_class": ambiguous,
            "duplicates_collapsed_for_geometry": duplicates, "placement_metrics": placement_metrics,
            "candidates": sorted(events, key=lambda event: event.start)}
