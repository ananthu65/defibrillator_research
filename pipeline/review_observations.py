"""Build the producer documents and synchronized Master JSON for a saved review."""

import argparse
from collections import defaultdict, deque
from copy import deepcopy
import json
import math
from pathlib import Path
from statistics import median

from dataclasses import replace

from arts_training_kit.common.arts_labels import ACTION_CLASSES, ACTION_SUBJECT, OBJECT_CLASSES
from arts_training_kit.common.observations import SCHEMA
from audio.commands.detect import REFERENCE_PHRASES
from rules.run import load_timeline
from schemas.event import Event

SESSION_CLOCK = "seconds_from_session_start"
STREAM_CLOCK = "seconds_from_stream_start"
CHARGING_LABELS = ("charge_sound", "charging_sound")
AUDIO_SUPPLEMENT = "reference_audio_events.json"
AUDIO_LABELS = frozenset({
    "oxygen_away_command", "continue_compressions_command", "stand_clear_command", "stop_compressions_command",
    "start_compressions_command", "resume_compressions_command", "shock_command", "charging_command",
    "gel_announcement_command", *CHARGING_LABELS,
})
LEGACY_MODELS = {"detector": "yolov8m", "action": "spot_yolov8m", "audio": "turbo"}
PRODUCER_FILES = ("video_objects.json", "video_actions.json", "audio_events.json")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _reference_audio(folder, header, used):
    path = folder / AUDIO_SUPPLEMENT
    if not path.is_file():
        return [], "unavailable"
    supplemental = load_json(path)
    status = supplemental["charging_status"]
    if (supplemental["session_id"] != header["recording_id"]
            or supplemental["timebase"] != SESSION_CLOCK
            or status not in {"complete", "failed", "unavailable"}):
        raise ValueError("Reference audio needs valid processing status and the recording's session clock.")
    extras = []
    for index, record in enumerate(supplemental["events"]):
        event = Event.from_dict(record)
        event_id = f"reference-audio-{index}"
        if (event.source != "audio" or event.event_name not in (*REFERENCE_PHRASES, *CHARGING_LABELS)
                or event.end > header["duration_seconds"] or event_id in used):
            raise ValueError("Invalid reference audio evidence.")
        extras.append(replace(event, event_id=event_id))
    return extras, status


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Observation times and coordinates must be finite numbers.")
    return value


def _shift(record, fields, offset, duration):
    previous = None
    for field in fields:
        value = round(_number(record[field]) + offset, 9)
        if value < 0 or value > duration + 1e-6 or (previous is not None and value < previous):
            raise ValueError("Observation time is outside the synchronized session.")
        record[field] = value
        previous = value


def _index(items, key):
    result = {}
    for item in items:
        value = item[key]
        if key == "id" and (not isinstance(value, str) or not value.strip()):
            raise ValueError("An observation ID must be a nonempty string.")
        if value in result:
            raise ValueError(f"Duplicate observation key {value}.")
        result[value] = item
    return result


def merge_observations(documents):
    """Align explicitly scoped producer clocks and preserve every raw observation."""
    if not documents:
        raise ValueError("Supply at least one observation document.")
    recording = deepcopy(documents[0]["recording"])
    session = recording["session_id"]
    if not isinstance(session, str) or not session.strip() or recording.get("label_vocabulary_version") != "arts-labels-v1":
        raise ValueError("A recording ID and the frozen ARTS vocabulary are required.")
    durations = {_number(doc["recording"]["duration_s"]) for doc in documents if "duration_s" in doc["recording"]}
    if len(durations) != 1 or (duration := durations.pop()) <= 0:
        raise ValueError("Producers must provide one consistent session duration.")
    recording.update(timebase=SESSION_CLOCK, duration_s=duration)
    streams, models, coverage = {}, {}, {}
    frames, detections, events = [], [], []
    for doc in deepcopy(documents):
        rec = doc["recording"]
        if (doc["schema_version"] != SCHEMA or rec["session_id"] != session
                or rec.get("label_vocabulary_version") != recording.get("label_vocabulary_version")
                or rec["timebase"] not in {SESSION_CLOCK, STREAM_CLOCK}):
            raise ValueError("Observation producers must agree on session, vocabulary and clock format.")
        for target, field in ((streams, "streams"), (models, "models")):
            for item in doc[field]:
                if item["id"] in target and target[item["id"]] != item:
                    raise ValueError(f"Conflicting {field} metadata for {item['id']}.")
                target[item["id"]] = item

        def offset(stream_id):
            stream = streams[stream_id]
            if rec["timebase"] == SESSION_CLOCK:
                return 0
            if not stream.get("sync_offset_verified"):
                raise ValueError(f"No verified clock offset for {stream_id}.")
            return _number(stream["sync_offset_s"])

        for target, field, keys in ((frames, "frames", ("timestamp_s",)),
                                    (detections, "object_detections", ("timestamp_s",)),
                                    (events, "events", ("start_s", "end_s"))):
            for item in doc.get(field, []):
                _shift(item, keys, offset(item["stream_id"]), duration)
                target.append(item)
        for stream_id, ranges in doc.get("coverage", {}).items():
            delta = offset(stream_id)
            for field in ("analyzed_ranges_s", "unreadable_ranges_s"):
                for span in ranges.get(field, []):
                    bounds = dict(zip(("start", "end"), span, strict=True))
                    _shift(bounds, ("start", "end"), delta, duration)
                    span[:] = [bounds["start"], bounds["end"]]
            if stream_id in coverage and coverage[stream_id] != ranges:
                raise ValueError(f"Conflicting processing coverage for {stream_id}.")
            coverage[stream_id] = ranges

    by_id = _index(detections + events, "id")
    by_frame = _index([dict(frame, key=(frame["stream_id"], frame["frame_index"])) for frame in frames], "key")
    for frame in frames:
        refs = frame.get("detection_ids", [])
        if len(refs) != len(set(refs)) or (refs and not frame["analyzed"]):
            raise ValueError("Invalid frame detection references.")
        for ref in refs:
            item = by_id.get(ref, {})
            if ("class_name" not in item or item["stream_id"] != frame["stream_id"]
                    or item["frame_index"] != frame["frame_index"]):
                raise ValueError(f"Frame references a detection on another frame or stream: {ref}.")
    for box in detections:
        frame = by_frame[(box["stream_id"], box["frame_index"])]
        if (box["class_name"] not in OBJECT_CLASSES or box["model_id"] not in models
                or box["id"] not in frame["detection_ids"] or box["timestamp_s"] != frame["timestamp_s"]):
            raise ValueError(f"Invalid detection label, model, or frame for {box['id']}.")
        if box.get("class_id") is not None and box["class_id"] != OBJECT_CLASSES.index(box["class_name"]):
            raise ValueError(f"Detection class ID differs from the frozen label order for {box['id']}.")
        x1, y1, x2, y2 = map(_number, box["bbox_xyxy_px"])
        stream = streams[box["stream_id"]]
        if not (0 <= x1 < x2 <= stream["width"] and 0 <= y1 < y2 <= stream["height"]):
            raise ValueError(f"Invalid pixel bounds for {box['id']}.")
    for event in events:
        labels = ACTION_CLASSES if event["source"] == "video" else AUDIO_LABELS
        if (event["source"] not in {"video", "audio"} or event["event_name"] not in labels
                or streams[event["stream_id"]]["type"] != event["source"] or event["model_id"] not in models):
            raise ValueError(f"Unknown event label, stream or model for {event['id']}.")
        for ref in event.get("supporting_detection_ids", []):
            item = by_id.get(ref, {})
            if "class_name" not in item or item["stream_id"] != event["stream_id"]:
                raise ValueError(f"Invalid evidence reference {ref}.")
    for item in detections + events:
        confidence = item.get("confidence")
        if confidence is not None and not 0 <= _number(confidence) <= 1:
            raise ValueError(f"Invalid confidence for {item['id']}.")
    return {
        "schema_version": SCHEMA, "recording": recording, "streams": list(streams.values()), "models": list(models.values()),
        "frames": sorted(frames, key=lambda frame: (frame["timestamp_s"], frame["stream_id"], frame["frame_index"])),
        "object_detections": sorted(detections, key=lambda box: box["timestamp_s"]),
        "events": sorted(events, key=lambda event: event["start_s"]), "coverage": coverage,
    }


def producer_documents(folder: Path):
    events, header = load_timeline(folder / "timeline.json")
    frames = [json.loads(line) for line in (folder / "boxes.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    actions = load_json(folder / "action_candidates.json")
    metadata = load_json(folder / "model_status.json")
    if not frames:
        raise ValueError("The review has no analyzed video frames.")
    models = metadata.get("models", LEGACY_MODELS)
    recording = {"session_id": header["recording_id"], "duration_s": header["duration_seconds"],
                 "timebase": SESSION_CLOCK, "label_vocabulary_version": "arts-labels-v1"}
    camera = header.get("camera_angle")
    video_id, audio_id = "video_1", "audio_1"
    first = frames[0]
    deltas = [b["time_s"] - a["time_s"] for a, b in zip(frames, frames[1:])]
    if any(dt <= 0 for dt in deltas) or any(b["frame"] <= a["frame"] for a, b in zip(frames, frames[1:])):
        raise ValueError("Saved video frames must be strictly ordered.")
    step = median(deltas) if deltas else recording["duration_s"]
    video = {"id": video_id, "type": "video", "camera": camera, "fps": None,
             "width": first["width"], "height": first["height"], "timestamp_method": "decoded_pts",
             "sync_offset_s": 0.0, "frame_stride": 1}
    if deltas and max(abs(dt - step) for dt in deltas) < 0.001:
        video["fps"] = round(1 / step, 3)
    audio = {"id": audio_id, "type": "audio", "sample_rate_hz": 16000, "sync_offset_s": 0.0}
    def base():
        return {"schema_version": SCHEMA, "recording": dict(recording)}

    objects = {**base(), "streams": [dict(video)], "supported_labels": list(OBJECT_CLASSES),
               "models": [{"id": "object_model", "name": models["detector"],
               "task": "object_detection", "checkpoint_hash": first.get("checkpoint_sha256")}],
               "frames": [], "object_detections": [], "events": [], "coverage": {}}
    ranges = []
    for index, frame in enumerate(frames):
        if (frame["width"], frame["height"]) != (video["width"], video["height"]):
            raise ValueError("Saved video frame dimensions changed within one stream.")
        ts, frame_id = frame["time_s"], frame["frame"]
        if not ranges or frame_id != frames[index - 1]["frame"] + 1 or ts - frames[index - 1]["time_s"] > 1.5 * step:
            ranges.append([ts, ts])
        ranges[-1][1] = min(ts + step, recording["duration_s"])
        refs = []
        for number, box in enumerate(frame["boxes"]):
            det_id = f"det-{frame_id}-{number}"
            refs.append(det_id)
            objects["object_detections"].append({
                "id": det_id, "model_id": "object_model", "stream_id": video_id, "frame_index": frame_id,
                "timestamp_s": ts, "class_name": box["label"], "class_id": OBJECT_CLASSES.index(box["label"]),
                "confidence": box["confidence"], "bbox_xyxy_px": box["xyxy"], "polygon_xy_px": None, "track_id": None,
            })
        objects["frames"].append({"stream_id": video_id, "frame_index": frame_id, "timestamp_s": ts,
                                  "analyzed": True, "detection_ids": refs})
    objects["coverage"][video_id] = {"analyzed_ranges_s": ranges, "unreadable_ranges_s": []}
    mapped = defaultdict(deque)
    for event in events:
        if event.source == "video":
            mapped[(event.event_name, event.start, event.confidence)].append(event)
    video_actions = {**base(), "streams": [dict(video)], "supported_labels": list(ACTION_CLASSES),
                     "models": [{"id": "action_model", "name": models["action"],
                      "task": "action_recognition", "checkpoint_hash": actions.get("checkpoint_sha256")}], "events": []}
    for number, candidate in enumerate(actions["predictions"]):
        name, ts, score = ACTION_CLASSES[candidate["action_id"]], candidate["time_s"], candidate["score"]
        matches = mapped[(name, ts, score)]
        match = matches.popleft() if matches else None
        video_actions["events"].append({
            "id": match.event_id if match else f"raw-action-{number}", "kind": "action", "event_name": name,
            "subject_class": ACTION_SUBJECT.get(name), "source": "video", "model_id": "action_model",
            "stream_id": video_id, "start_s": ts, "end_s": ts, "frame_index": candidate["frame_index"],
            "confidence": score, "origin": "model_prediction", "supporting_detection_ids": [],
            "metadata": {"included_in_original_timeline": match is not None},
        })
    audio_events = {**base(), "streams": [audio], "supported_labels": sorted(AUDIO_LABELS),
                    "models": [{"id": "audio_model", "name": f"whisper_{models['audio']}",
                     "task": "speech_recognition", "checkpoint_hash": None}], "events": [],
                    "coverage": {audio_id: {"analyzed_ranges_s": metadata.get("audio_analyzed_ranges_s", []), "unreadable_ranges_s": [],
                                            "processing_status": metadata["audio"]}}}
    extras, charging_status = _reference_audio(folder, header, {event.event_id for event in events})
    audio_events["coverage"][audio_id]["charging_status"] = charging_status
    audio_candidates = [event for event in (*events, *extras) if event.source == "audio"]
    if any(event.event_name in CHARGING_LABELS for event in audio_candidates):
        audio_events["models"].append({"id": "charging_sound_model", "name": "charging_sound_classifier",
                                      "task": "sound_classification", "checkpoint_hash": None})
    for event in audio_candidates:
        sound = event.event_name in CHARGING_LABELS
        audio_events["events"].append({
            "id": event.event_id, "kind": "sound" if sound else "command", "event_name": event.event_name,
            "source": "audio", "model_id": "charging_sound_model" if sound else "audio_model",
            "stream_id": audio_id, "start_s": event.start, "end_s": event.end,
            "confidence": event.confidence, "origin": "model_prediction", "metadata": event.metadata,
        })
    return objects, video_actions, audio_events


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("objects", "actions", "audio", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--duration-seconds", type=float, help="verified duration when the producer files omit it")
    args = parser.parse_args(argv)
    try:
        documents = [load_json(path) for path in (args.objects, args.actions, args.audio)]
        if args.duration_seconds is not None:
            documents[0]["recording"].setdefault("duration_s", args.duration_seconds)
            if documents[0]["recording"]["duration_s"] != args.duration_seconds:
                raise ValueError("The supplied duration conflicts with the objects recording.")
        master = merge_observations(documents)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(master, output, indent=2, allow_nan=False)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Could not merge observations. {error}\n")


if __name__ == "__main__":
    main()
