"""ARTS observations adapter (P-048, D-137): ``arts_master.json`` -> shared Events + TimelineHeader.

    python -m rules.adapters.observations --input arts_master.json --output timeline.json
    python -m rules.run --events arts_master.json          # rules.run recognises the format itself

The ARTS Master JSON (``schema_version: arts-observations-v1.0``) is the merged output of the object
detector, the action model and the audio command detector, synchronised to one session clock. This is the
runtime input the engine was waiting for (D-117); the annotation adapter stays the development tool. The
engine core does not change: the file becomes the same events and header every other input becomes.

- **Checked first** (otherwise ``TimelineError("invalid_observations")``, no assessment): the schema and
  label-vocabulary versions and the timebase (configs/rule_engine/observations_adapter.yaml); every
  stream, model and detection an event or frame names exists; IDs are unique; times are numbers with
  start <= end; at most one camera per session (D-032).
- **Events:** each entry of ``events`` becomes one Event: its name (the vocabulary maps it), ``start_s``,
  ``end_s``, its stream's camera for video, source from the stream type (``annotation`` for human
  origins). Times are taken as given: the file's timebase is the session clock, and its sync offsets are
  already applied by the merge step (recorded in metadata; to confirm with Ananth, OQ-079). The rest
  (kind, model, stream, frame, origin, subject class, supporting detections, the spoken text) goes into
  metadata. A null confidence gets ``missing_confidence`` and ``confidence_kind: not_reported`` (OQ-080).
- **Object detections and frames** are checked for consistency but are not rule evidence (raw object
  boxes never are, upstream_requirements.md).
- **Header:** ``recording_id`` (session), ``camera_angle``, ``duration_seconds``, ``analyses_run`` (a
  stream of that type with analysed time). Coverage: the file's ``analyzed_ranges_s`` say where a model
  ran, not where a region was in view or the audio was clear, so they give no region coverage (D-122,
  D-128). Two optional fields, proposed to Ananth (OQ-079), are read when present and clipped to the
  analysed, readable time: ``coverage.<video stream>.regions`` (``{region: [[start, end], ...]}``) and
  ``coverage.<audio stream>.clear_ranges_s`` (the clear-audio intervals, region ``audio``).
"""
import argparse
import json
import math
from pathlib import Path
import sys

import yaml

from rules.config import ROOT
from rules.errors import TimelineError
from schemas.event import Event

SETTINGS_PATH = ROOT / "configs/rule_engine/observations_adapter.yaml"
PREFIX = "arts-observations-"
STREAM_TYPES = ("video", "audio")


def is_observations(data):
    """True for an ARTS observations document (any version; the version itself is checked by adapt)."""
    return isinstance(data, dict) and str(data.get("schema_version", "")).startswith(PREFIX)


def load_settings(path=SETTINGS_PATH):
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    missing = data["missing_confidence"]["value"]
    if not (isinstance(missing, (int, float)) and 0 <= missing <= 1):
        raise ValueError(f"{path}: missing_confidence must be a number from 0 to 1")
    return data


def _bad(message):
    return TimelineError("invalid_observations", f"ARTS observations: {message}")


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise _bad(f"{what} must be a finite number, got {value!r}")
    return float(value)


def _ranges(value, what):
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(r, list) and len(r) == 2 for r in value):
        raise _bad(f"{what} must be a list of [start, end] pairs")
    ranges = [(_number(a, what), _number(b, what)) for a, b in value]
    if any(b < a for a, b in ranges):
        raise _bad(f"{what} has an interval that ends before it starts")
    return _merge(ranges)


def _merge(ranges):
    merged = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _intersect(xs, ys):
    out = []
    for a, b in xs:
        for c, d in ys:
            lo, hi = max(a, c), min(b, d)
            if lo < hi:
                out.append((lo, hi))
    return _merge(out)


def _subtract(xs, ys):
    out = []
    for a, b in xs:
        pieces = [(a, b)]
        for c, d in ys:
            pieces = [p for lo, hi in pieces for p in ((lo, min(hi, c)), (max(lo, d), hi)) if p[0] < p[1]]
        out += pieces
    return _merge(out)


def _ids(items, what):
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise _bad(f"{what} must be a list of objects")
    ids = [i.get("id") for i in items]
    if any(not isinstance(i, str) or not i.strip() for i in ids):
        raise _bad(f"every entry of {what} needs a nonempty string id")
    if len(set(ids)) != len(ids):
        raise _bad(f"{what} has duplicate ids")
    return {i["id"]: i for i in items}


def adapt(data, settings=None):
    """(events, header dict) from one ARTS observations document; raises TimelineError("invalid_observations")."""
    settings = settings or load_settings()
    if not is_observations(data):
        raise _bad("not an ARTS observations document (schema_version must start with 'arts-observations-')")
    if data["schema_version"] not in settings["supported_schema_versions"]:
        raise _bad(f"schema_version {data['schema_version']!r} is not supported; supported: "
                   f"{settings['supported_schema_versions']} (configs/rule_engine/observations_adapter.yaml)")
    recording = data.get("recording")
    if not isinstance(recording, dict):
        raise _bad("recording must be an object")
    if recording.get("timebase") != settings["timebase"]:
        raise _bad(f"timebase must be {settings['timebase']!r}, got {recording.get('timebase')!r}")
    vocabulary = recording.get("label_vocabulary_version")
    if vocabulary not in settings["supported_label_vocabularies"]:
        raise _bad(f"label_vocabulary_version {vocabulary!r} is not supported; supported: "
                   f"{settings['supported_label_vocabularies']}")
    session = recording.get("session_id")
    if not isinstance(session, str) or not session.strip():
        raise _bad("recording.session_id must be a nonempty string")
    duration = _number(recording.get("duration_s"), "recording.duration_s")
    if duration <= 0:
        raise _bad("recording.duration_s must be positive")

    streams = _ids(data.get("streams"), "streams")
    for stream in streams.values():
        if stream.get("type") not in STREAM_TYPES:
            raise _bad(f"stream {stream['id']!r}: type must be one of {list(STREAM_TYPES)}")
    cameras = {s.get("camera") for s in streams.values() if s["type"] == "video"}
    if None in cameras or any(not isinstance(c, str) or not c.strip() for c in cameras):
        raise _bad("every video stream needs a camera")
    if len(cameras) > 1:
        raise _bad(f"one camera per session is assessed (D-032), got {sorted(cameras)}")
    models = _ids(data.get("models") or [], "models")
    detections = _ids(data.get("object_detections") or [], "object_detections")
    for detection in detections.values():
        _check_refs(detection, streams, models, f"object detection {detection['id']!r}")
    for number, frame in enumerate(data.get("frames") or [], start=1):
        if not isinstance(frame, dict):
            raise _bad(f"frame {number} must be an object")
        _check_refs(frame, streams, {}, f"frame {number}")
        unknown = [d for d in frame.get("detection_ids") or [] if d not in detections]
        if unknown:
            raise _bad(f"frame {number} names unknown detections {unknown}")

    coverage = data.get("coverage") or {}
    if not isinstance(coverage, dict) or any(k not in streams for k in coverage):
        raise _bad("coverage must map stream ids to their ranges")
    readable = {}
    for stream_id, stream in streams.items():
        entry = coverage.get(stream_id) or {}
        analysed = _ranges(entry.get("analyzed_ranges_s"), f"coverage.{stream_id}.analyzed_ranges_s") \
            if "analyzed_ranges_s" in entry else [(0.0, duration)]
        readable[stream_id] = _subtract(analysed, _ranges(entry.get("unreadable_ranges_s"),
                                                          f"coverage.{stream_id}.unreadable_ranges_s"))

    events = [_event(item, streams, models, detections, settings) for item in _event_items(data)]
    header = {"recording_id": session, "camera_angle": next(iter(cameras), None), "duration_seconds": duration,
              "analyses_run": {kind: any(s["type"] == kind and readable[i] for i, s in streams.items())
                               for kind in STREAM_TYPES}}
    visibility = _visibility(coverage, streams, readable)
    # D-128, D-092: a model having run on the video says nothing about whether a zone, a paddle or the screen
    # was in view, so the video is "unknown" unless a region's visibility is stated (then: visible throughout
    # -> covered, never -> not covered, partly -> unknown, as for annotations, P-030). Without this the
    # header's analyses_run alone would make every video region covered.
    stated = {}
    if header["analyses_run"]["video"]:
        stated["modality:video"] = "unknown"
    for scope, ranges in visibility.items():
        if scope == "region:audio":
            continue   # the audio region is stated by its intervals alone (D-122)
        stated[scope] = ("covered" if any(a <= 0.0 and b >= duration for a, b in ranges)
                         else "not_covered" if not ranges else "unknown")
    header["coverage"] = stated
    if visibility:
        header["visibility"] = visibility
    return events, header


def _check_refs(item, streams, models, what):
    if item.get("stream_id") not in streams:
        raise _bad(f"{what} names an unknown stream {item.get('stream_id')!r}")
    if "model_id" in item and item["model_id"] is not None and item["model_id"] not in models:
        raise _bad(f"{what} names an unknown model {item['model_id']!r}")


def _event_items(data):
    items = data.get("events")
    _ids(items if items is not None else [], "events")
    return items or []


def _event(item, streams, models, detections, settings):
    what = f"event {item['id']!r}"
    _check_refs(item, streams, models, what)
    stream = streams[item["stream_id"]]
    if item.get("source", stream["type"]) != stream["type"]:
        raise _bad(f"{what}: source {item.get('source')!r} doesn't match its {stream['type']} stream")
    name = item.get("event_name")
    if not isinstance(name, str) or not name.strip():
        raise _bad(f"{what} needs an event_name")
    start, end = _number(item.get("start_s"), f"{what} start_s"), _number(item.get("end_s"), f"{what} end_s")
    if start < 0 or end < start:
        raise _bad(f"{what}: start_s must be >= 0 and end_s >= start_s")
    unknown = [d for d in item.get("supporting_detection_ids") or [] if d not in detections]
    if unknown:
        raise _bad(f"{what} names unknown detections {unknown}")
    confidence = item.get("confidence")
    if confidence is None:
        confidence, kind = float(settings["missing_confidence"]["value"]), "not_reported"
    else:
        confidence, kind = _number(confidence, f"{what} confidence"), "model"
        if not 0 <= confidence <= 1:
            raise _bad(f"{what}: confidence must be from 0 to 1")
    origin = item.get("origin")
    source = "annotation" if origin in settings["human_origins"] else stream["type"]
    metadata = {key: item[key] for key in ("kind", "model_id", "stream_id", "frame_index", "origin", "subject_class",
                                           "supporting_detection_ids", "text") if item.get(key) is not None}
    metadata.update(confidence_kind=kind, sync_offset_s=stream.get("sync_offset_s", 0.0),
                    input_format="arts-observations")
    return Event(name, start, end, source, confidence, metadata=metadata,
                 camera_angle=stream.get("camera") if stream["type"] == "video" else None, event_id=item["id"])


def _visibility(coverage, streams, readable):
    """The proposed optional fields (OQ-079), clipped to the analysed, readable time of their stream."""
    visibility = {}
    for stream_id, entry in coverage.items():
        regions = entry.get("regions") or {}
        if regions and streams[stream_id]["type"] != "video":
            raise _bad(f"coverage.{stream_id}.regions is for video streams")
        if not isinstance(regions, dict):
            raise _bad(f"coverage.{stream_id}.regions must map region names to ranges")
        for region, ranges in regions.items():
            clipped = _intersect(_ranges(ranges, f"coverage.{stream_id}.regions.{region}"), readable[stream_id])
            visibility[f"region:{region}"] = _merge(visibility.get(f"region:{region}", []) + clipped)
        if "clear_ranges_s" in entry:
            if streams[stream_id]["type"] != "audio":
                raise _bad(f"coverage.{stream_id}.clear_ranges_s is for audio streams")
            clear = _intersect(_ranges(entry["clear_ranges_s"], f"coverage.{stream_id}.clear_ranges_s"),
                               readable[stream_id])
            visibility["region:audio"] = _merge(visibility.get("region:audio", []) + clear)
    return {scope: [list(r) for r in ranges] for scope, ranges in visibility.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, required=True, help="an ARTS observations JSON file")
    parser.add_argument("--output", type=Path, required=True, help="the timeline file to write")
    args = parser.parse_args(argv)
    try:
        events, header = adapt(json.loads(args.input.read_text(encoding="utf-8")))
    except (TimelineError, OSError, json.JSONDecodeError) as error:
        print(f"Not converted: {error}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"header": header, "events": [e.to_dict() for e in events]}, indent=2) + "\n",
                           encoding="utf-8")
    print(f"{args.input} -> {args.output}: {len(events)} events, header for {header['recording_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
