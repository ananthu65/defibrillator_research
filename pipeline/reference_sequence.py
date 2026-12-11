"""Evaluate the ARTS 16-step ground-truth recording reference."""

from collections import defaultdict
from dataclasses import replace
from pathlib import Path
import re

from audio.commands.detect import REFERENCE_PHRASES
from pipeline.review_evidence import ARTIFACT_DIR
from pipeline.review_observations import CHARGING_LABELS, load_json
from rules.run import load_timeline
from schemas.event import Event

# Names are the producer vocabulary. The individual sternal placement does not
# have its own class in the current action spotter.
STEPS = (
    ("Free flowing oxygen away", "audio", ("oxygen_away_command",)),
    ("All stand clear", "audio", ("stand_clear_command",)),
    ("Continue chest compressions", "audio", ("continue_compressions_command",)),
    ("Charging", "audio", ("charging_command",)),
    ("Machine charging sound", "audio", CHARGING_LABELS),
    ("Announce and apply gel together", "mixed", ("gel_announcement_command", "gel_applied")),
    ("Stop", "audio", ("stop_compressions_command",)),
    ("Apical paddle taken", "video", ("first_paddle_taken",)),
    ("Apical paddle firmly on chest", "video", ("first_paddle_firmly_on_the_chest", "first_paddle_placed")),
    ("Sternal paddle taken", "video", ("second_paddle_taken",)),
    ("Sternal paddle firmly on chest", "video", ("sternal_paddle_firmly_on_the_chest",)),
    ("Both paddles firmly on chest", "video", ("paddles_firmly_on_chest",)),
    ("Both discharge buttons pressed", "video", ("both_paddle_buttons_pressed",)),
    ("Shock symbol appears on screen", "video", ("shock_delivered_on_screen",)),
    ("Both paddles removed", "video", ("paddles_removed_after_shock",)),
    ("Start", "audio", ("start_compressions_command",)),
)


def _name(event):
    if event.event_name != "resume_compressions_command":
        return event.event_name
    text = event.metadata.get("text", "")
    first = re.findall(r"[a-z]+", text.lower())
    return {"continue": "continue_compressions_command", "start": "start_compressions_command"}.get(
        first[0] if first else None, event.event_name)


def _unique(events):
    """Keep one occurrence per exact span for order checks, retaining all evidence IDs in the report."""
    spans = {}
    for event in events:
        spans.setdefault((event.start, event.end), event)
    return tuple(spans.values())


def _prefer_exact(events, label):
    phrase = REFERENCE_PHRASES.get(label)
    exact = [event for event in events if phrase and event.metadata.get("text") == phrase]
    return tuple(event for event in events if event in exact or not any(
        max(event.start, full.start) <= min(event.end, full.end) for full in exact))


def _state(events, *, low=(), reason=None, kind=None):
    occurrences = _unique(events)
    if kind is None:
        kind = "pass_direct" if events else "unable_to_verify"
    if reason is None:
        if not events:
            reason = ("Candidates were below the confidence cutoff." if low
                      else "No matching evidence was available for this step.")
        elif len(occurrences) > 1:
            reason = "Multiple qualifying candidates were found. Check the evidence for the exact occurrence."
        else:
            reason = "Qualifying model evidence was found."
    return {"kind": kind, "reason": reason, "events": events or low, "occurrences": occurrences}


def _gel(announcements, actions, low):
    pairs = [(speech, action) for speech in announcements for action in actions
             if max(speech.start, action.start) <= min(speech.end, action.end)]
    if pairs:
        evidence = tuple(dict.fromkeys(event.event_id for pair in pairs for event in pair))
        by_id = {event.event_id: event for event in (*announcements, *actions)}
        result = _state(tuple(by_id[event_id] for event_id in evidence),
                        reason="A qualifying gel action falls within the spoken gel announcement.")
        result["occurrences"] = _unique(tuple(
            replace(action, start=min(speech.start, action.start), end=max(speech.end, action.end))
            for speech, action in pairs))
        return result
    return _state((), low=(*announcements, *actions, *low),
                  reason=("The qualifying speech and video candidates have disjoint timestamps. "
                          "Verify their alignment in the recording." if announcements and actions
                          else "Both the gel announcement and a qualifying gel action are needed."))


def _order(current, previous):
    if not current or not previous:
        return "unverified"
    if max(event.end for event in current) < min(event.start for event in previous):
        return "reversed"
    if max(event.end for event in previous) < min(event.start for event in current):
        return "verified"
    return "unverified"


def evaluate_reference(events, *, video=0.5, audio=0.5, charging_status="unavailable"):
    """Separate observed occurrences, bounded inference, order and unconfigured timing."""
    cutoffs = {"video": video, "audio": audio}
    if any(not 0 <= cutoff <= 1 for cutoff in cutoffs.values()):
        raise ValueError("Confidence cutoffs must be between zero and one.")
    retained, excluded = [], []
    matched, below = defaultdict(list), defaultdict(list)
    for event in sorted(events, key=lambda event: event.start):
        key = (event.source, _name(event))
        threshold = cutoffs[event.source]
        if event.confidence >= threshold:
            retained.append(event.to_dict())
            matched[key].append(event)
        else:
            excluded.append({**event.to_dict(), "threshold": threshold})
            below[key].append(event)

    states = []
    for index, (_, source, names) in enumerate(STEPS, 1):
        if source == "mixed":
            speech, action = ("audio", names[0]), ("video", names[1])
            states.append(_gel(_prefer_exact(matched[speech], names[0]), matched[action],
                               (*below[speech], *below[action])))
            continue
        direct = tuple(event for name in names for event in _prefer_exact(matched[source, name], name))
        low = tuple(event for name in names for event in below[source, name])
        state = _state(direct, low=low)
        if index == 5 and not direct and not low:
            if charging_status == "complete":
                state["reason"] = "The charging-sound classifier returned no qualifying detections."
            else:
                state = _state((), kind="not_evaluable", reason=(
                    "The charging-sound classifier did not complete for this recording."
                    if charging_status == "failed"
                    else "No machine-sound classifier result was supplied for this recording."))
        states.append(state)

    both = states[11]["occurrences"]
    sternal_geometry = matched["video", "sternal_paddle_placed"]
    if sternal_geometry and not states[10]["occurrences"]:
        states[10]["events"] = (*states[10]["events"], *sternal_geometry)
        states[10]["reason"] = "Sustained sternal paddle and zone overlap was detected. Firm placement remains unverified."
    # Both paddles were individually taken and placed by the combined event.
    # That event does not establish the order, onset, or duration of either paddle's motion.
    if len(both) == 1:
        for index in range(7, 11):
            state = states[index]
            if state["occurrences"]:
                continue
            geometry_supports = index == 10 and any(event.start <= both[0].start for event in sternal_geometry)
            states[index] = {
                "kind": "pass_inferred", "occurrences": (),
                "reason": "Both paddles were detected firmly on the chest. This step is inferred by that time. "
                          "Its own timestamp and order are unknown."
                          + (" Sustained sternal paddle and zone overlap also supports it." if geometry_supports else ""),
                "events": (*both, *state["events"]),
                "by": both[0].start,
            }

    results = []
    for index, ((title, _, names), state) in enumerate(zip(STEPS, states, strict=True)):
        kind, reason = state["kind"], state["reason"]
        occurrences = state["occurrences"]
        timestamps = {}
        if len(occurrences) == 1:
            timestamps = {"start": occurrences[0].start, "end": occurrences[0].end}
        if "by" in state:
            timestamps["inferred_by"] = state["by"]
        evidence = list(state["events"])
        flags = []
        order = "first" if index == 0 else _order(occurrences, states[index - 1]["occurrences"])
        # Contradictions require positive evidence. Check against earlier observed
        # steps even when an intervening step is missing or only inferred.
        earlier = next((prior for prior in range(index - 1, -1, -1)
                        if _order(occurrences, states[prior]["occurrences"]) == "reversed"), None)
        if earlier is not None:
            order = "reversed"
            kind = "fail"
            reason += f" Its qualifying evidence is entirely before step {earlier + 1:02d}."
            evidence.extend(states[earlier]["occurrences"])
        elif index and order != "verified" and kind.startswith("pass"):
            flags.append("order_not_checked")
            reason += f" Order relative to step {index:02d} could not be verified."
        if index == 13:
            flags.append("timing_not_checked")
            buttons = states[index - 1]["occurrences"]
            if order == "verified" and len(buttons) == len(occurrences) == 1:
                timestamps["button_to_screen_delay"] = occurrences[0].start - buttons[0].end
                evidence.extend(buttons)
                reason += " The observed delay is shown below. The reference gives no maximum delay."
            else:
                reason += " The button-to-screen delay could not be measured unambiguously."
            if len(occurrences) == 1:
                boxes = [event for event in matched["video", "shock_symbol_box"]
                         if event.start == occurrences[0].start]
                evidence.extend(boxes)
                reason += (" A shock-symbol box corroborates the action in the same frame." if boxes
                           else " The action prediction has no qualifying shock-symbol box in its frame.")
        phrase = REFERENCE_PHRASES.get(names[0])
        if phrase and occurrences and not any(event.metadata.get("text") == phrase for event in state["events"]):
            flags.append("wording_not_checked")
            reason += " The recognized command matches the step, but the saved evidence does not verify the full wording."
        results.append({"rule_id": f"{index + 1:02d}", "title": title, "kind": kind, "reason": reason,
                        "evidence": list(dict.fromkeys(event.event_id for event in evidence)),
                        "timestamps": timestamps, "flags": flags, "order": order,
                        "evaluated": kind != "not_evaluable"})

    return {
        "kind": "reference_sequence_report", "report_version": 1,
        "demo_notice": "ARTS ground-truth sequence · training reference",
        "rules": results,
        "overall": {
            "result": "fail" if any(row["kind"] == "fail" for row in results) else "incomplete",
            "summary": "Step badges show occurrence or a demonstrated ordering conflict. "
                       "The full reference includes order checks and an unspecified screen delay limit.",
            "flags": ["reference_only"],
        },
        "timeline": {"events": retained, "excluded": excluded, "unresolved_labels": [], "anomalies": []},
    }


def review_reference(folder: Path, *, video=0.5, audio=0.5):
    events, _ = load_timeline(folder / "timeline.json")
    master = load_json(folder / ARTIFACT_DIR / "master_observations.json")
    used = {event.event_id for event in events}
    status = master["coverage"]["audio_1"]["charging_status"]
    extras = []
    shock_frames = {}
    for raw in master["events"]:
        if raw["event_name"] == "shock_delivered_on_screen":
            shock_frames[raw["frame_index"]] = raw["start_s"]
        if raw["id"] in used:
            continue
        metadata = dict(raw.get("metadata", {}))
        if "frame_index" in raw:
            metadata["frame_index"] = raw["frame_index"]
        extras.append(Event(raw["event_name"], raw["start_s"], raw["end_s"], raw["source"], raw["confidence"],
                            event_id=raw["id"], metadata=metadata))
    geometry = load_json(folder / ARTIFACT_DIR / "visual_evidence.json")
    extras.extend(Event.from_dict(event) for event in geometry["candidates"]
                  if event["event_name"] == "sternal_paddle_placed")
    for box in master["object_detections"]:
        frame = box["frame_index"]
        if box["class_name"] != "shock_symbol" or frame not in shock_frames:
            continue
        timestamp = shock_frames[frame]
        extras.append(Event("shock_symbol_box", timestamp, timestamp, "video", box["confidence"],
                            event_id=box["id"], metadata={"frame_index": frame, "bbox_xyxy_px": box["bbox_xyxy_px"]}))
    return {
        "report": evaluate_reference([*events, *extras], video=video, audio=audio, charging_status=status),
        "engine_settings": {"source": "reference", "confidence_thresholds": {
            "video": {"value": video, "placeholder": True}, "audio": {"value": audio, "placeholder": True},
        }},
        "reference_candidates": [event.to_dict() for event in extras],
    }
