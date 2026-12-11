"""Prepare auditable video evidence and a separate demo timeline for an Ada review."""

from dataclasses import asdict
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from pipeline.review_observations import PRODUCER_FILES, load_json, merge_observations, producer_documents
from pipeline.video_evidence import PLACEMENTS, derive_video_evidence
from rules.config import load_rules_config
from rules.coverage import TimelineHeader
from rules.run import load_timeline

ARTIFACT_DIR = "review_evidence"


def _write_json(path, value):
    output = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            json.dump(value, output, allow_nan=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _visibility(folder, header, stream, regions):
    """Use explicitly reviewed visibility intervals. Zone geometry alone is insufficient."""
    scopes = {f"region:{name}_zone" for name in PLACEMENTS}
    visibility = dict(header.get("visibility", {}))
    coverage = dict(header.get("coverage", {}))
    provenance = {key: "saved timeline" for key in visibility}
    path = folder / "region_visibility.json"
    if path.is_file():
        source = load_json(path)
        if (source["session_id"] != header["recording_id"] or source["stream_id"] != stream["id"]
                or source["origin"] != "human_review" or set(source["visibility"]) - scopes):
            raise ValueError("Reviewed visibility must match this session, stream and placement regions.")
        for scope, intervals in source["visibility"].items():
            if not intervals:
                raise ValueError("Provide explicit visible intervals for a reviewed region.")
            if scope in visibility and intervals != visibility[scope]:
                raise ValueError(f"Conflicting reviewed visibility for {scope}.")
            visibility[scope] = intervals
            provenance[scope] = "human_review"
    # Region intervals may be partial. Leave recording-wide coverage unknown.
    for scope in scopes:
        coverage.setdefault(scope, "unknown")
    for name in PLACEMENTS:
        # Select the per-zone gel path while retaining uncertainty when an association is missing.
        coverage.setdefault(f"region:{name}_gel", "unknown")
    parsed = TimelineHeader.from_dict({**header, "coverage": coverage, "visibility": visibility}, regions=regions)
    if any(end > parsed.duration_seconds for spans in parsed.visibility.values() for _, end in spans):
        raise ValueError("Visibility extends beyond the recording.")
    return parsed, provenance


def prepare_review_evidence(folder: Path):
    """Write the three producers, raw Master JSON and reviewable demo evidence."""
    producers = producer_documents(folder)
    master = merge_observations(producers)
    experimental = derive_video_evidence(master)
    candidates = experimental.pop("candidates")
    events, original = load_timeline(folder / "timeline.json")
    stream = next(stream for stream in master["streams"] if stream["type"] == "video")
    header, provenance = _visibility(folder, original, stream, load_rules_config().engine.regions)
    by_id = {event.event_id for event in events}
    if any(event.event_id in by_id for event in candidates):
        raise ValueError("A derived event ID already exists in the original timeline.")
    prepared = {"header": asdict(header), "events": [event.to_dict() for event in (*events, *candidates)]}
    evidence = {**experimental, "candidates": [event.to_dict() for event in candidates],
                "visibility": {scope: {"intervals_s": header.visibility.get(scope, []),
                                       "coverage": header.coverage.get(scope, "unknown"),
                                       "source": provenance.get(scope)}
                               for scope in ("region:apical_zone", "region:sternal_zone")}}
    target = folder / ARTIFACT_DIR
    target.mkdir(exist_ok=True)
    for name, producer in zip(PRODUCER_FILES, producers, strict=True):
        _write_json(target / name, producer)
    _write_json(target / "master_observations.json", master)
    _write_json(target / "timeline.presentation.json", prepared)
    _write_json(target / "visual_evidence.json", evidence)
    return evidence
