"""Writers for the ``arts-observations-v1.0`` contract.

Ground-truth annotations use ``origin="human_annotation"`` and
``confidence=None``; only model outputs use ``origin="model_prediction"``.
Point events keep ``start_s == end_s`` (no invented durations).
``track_id`` stays None until real tracking is implemented.
"""
from __future__ import annotations

import json
from pathlib import Path

from .arts_labels import ACTION_CLASSES, ACTION_SUBJECT, ACTION_SUBJECTS, OBJECT_CLASSES

SCHEMA = "arts-observations-v1.0"


def new_document(stream_id: str, video_id: str, camera_view: str, fps: float, frames: int,
                 timestamp_basis: str = "decoded_pts_relative_to_first_frame") -> dict:
    return dict(schema=SCHEMA, stream=dict(stream_id=stream_id, video_id=video_id, camera_view=camera_view,
                                           fps=fps, frames=frames, timestamp_basis=timestamp_basis),
                models=[], object_detections=[], action_predictions=[])


def add_model(doc: dict, model_id: str, kind: str, weights_sha256: str | None = None, **extra) -> None:
    doc["models"].append(dict(model_id=model_id, kind=kind, weights_sha256=weights_sha256, **extra))


def add_detection(doc: dict, *, model_id: str, frame_index: int, timestamp_s: float, class_id: int,
                  confidence: float | None, bbox_xyxy_px, polygon_xy_px=None, track_id=None,
                  origin: str = "model_prediction") -> str:
    det_id = f"{doc['stream']['stream_id']}:det:{len(doc['object_detections']):06d}"
    doc["object_detections"].append(dict(
        id=det_id, model_id=model_id, stream_id=doc["stream"]["stream_id"], frame_index=int(frame_index),
        timestamp_s=round(float(timestamp_s), 6), class_name=OBJECT_CLASSES[class_id], class_id=int(class_id),
        confidence=None if confidence is None else round(float(confidence), 6),
        bbox_xyxy_px=[round(float(v), 2) for v in bbox_xyxy_px], polygon_xy_px=polygon_xy_px,
        track_id=track_id, origin=origin))
    return det_id


def add_action(doc: dict, *, model_id: str | None, action_id: int, frame_index: int, timestamp_s: float,
               confidence: float | None, origin: str, source: str = "video",
               supporting_detection_ids=None) -> str:
    if origin == "model_prediction" and confidence is None:
        raise ValueError("model predictions need a model confidence")
    if origin != "model_prediction" and confidence is not None:
        raise ValueError("annotations must not carry an invented confidence")
    name = ACTION_CLASSES[action_id]
    act_id = f"{doc['stream']['stream_id']}:act:{len(doc['action_predictions']):05d}"
    doc["action_predictions"].append(dict(
        id=act_id, kind="action_event", event_name=name, action_id=int(action_id),
        subject_class=ACTION_SUBJECT[name], subject_classes=ACTION_SUBJECTS.get(name, [ACTION_SUBJECT[name]]),
        source=source, model_id=model_id, stream_id=doc["stream"]["stream_id"], frame_index=int(frame_index),
        start_s=round(float(timestamp_s), 6), end_s=round(float(timestamp_s), 6),
        confidence=None if confidence is None else round(float(confidence), 6), origin=origin,
        supporting_detection_ids=list(supporting_detection_ids or [])))
    return act_id


def finalize(doc: dict) -> dict:
    """Sort chronologically; simultaneous events keep their relative order."""
    doc["object_detections"].sort(key=lambda d: (d["frame_index"], d["class_id"]))
    doc["action_predictions"].sort(key=lambda a: (a["frame_index"], a["action_id"]))
    return doc


def write(doc: dict, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(finalize(doc), indent=1), encoding="utf-8")
