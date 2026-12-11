import pytest

from audio.commands.detect import detect_reference_commands
from pipeline.reference_sequence import evaluate_reference
from schemas.event import Event


def event(name, start, *, end=None, source="video", confidence=0.9, text=""):
    return Event(name, start, start if end is None else end, source, confidence,
                 metadata={"text": text}, event_id=f"{name}-{start}")


def by_step(report, number):
    return report["rules"][number - 1]


def test_reference_distinguishes_machine_sound_and_checks_gel_overlap():
    evidence = [
        event("charging_command", 2, source="audio", text="charging"),
        event("gel_announcement_command", 4, end=5, source="audio", text="applying gel"),
        event("gel_applied", 4.5),
        event("gel_applied", 7),
    ]
    report = evaluate_reference(evidence)
    assert by_step(report, 4)["kind"] == "pass_direct"
    assert by_step(report, 5)["kind"] == "not_evaluable"
    assert by_step(report, 6)["kind"] == "pass_direct"
    assert by_step(report, 6)["evidence"] == ["gel_announcement_command-4", "gel_applied-4.5"]
    sound = event("charging_sound", 3, end=3.5, source="audio")
    report = evaluate_reference([*evidence, sound], charging_status="complete")
    assert by_step(report, 5)["order"] == "verified"
    assert by_step(report, 6)["order"] == "verified"
    assert by_step(evaluate_reference([event("gel_applied", 8), evidence[1]]), 6)["kind"] == "unable_to_verify"


def test_both_paddles_bound_missing_step_times_and_do_not_hide_late_pickup():
    evidence = [event("first_paddle_firmly_on_the_chest", 6),
                event("second_paddle_taken", 7, confidence=0.21),
                event("sternal_paddle_placed", 7.2), event("paddles_firmly_on_chest", 8)]
    report = evaluate_reference(evidence)
    assert by_step(report, 9)["kind"] == "pass_direct"
    assert by_step(report, 10)["timestamps"] == {"inferred_by": 8}
    assert by_step(report, 11)["kind"] == "pass_inferred"
    assert "sternal_paddle_placed-7.2" in by_step(report, 11)["evidence"]
    assert by_step(report, 12)["order"] == "unverified"
    assert report["timeline"]["excluded"][0]["event_id"] == "second_paddle_taken-7"

    report = evaluate_reference([*evidence, event("second_paddle_taken", 9)])
    assert by_step(report, 12)["kind"] == "fail"
    assert by_step(report, 12)["order"] == "reversed"
    assert report["overall"]["result"] == "fail"
    # Conflicting candidates on both sides of the same step do not prove reversal.
    report = evaluate_reference([*evidence, event("second_paddle_taken", 9)], video=0.20)
    assert by_step(report, 12)["kind"] == "pass_direct"
    assert by_step(report, 12)["order"] == "unverified"


def test_start_depends_on_removal_and_screen_latency_has_no_assumed_limit():
    evidence = [event("both_paddle_buttons_pressed", 8), event("shock_delivered_on_screen", 8.25),
                event("shock_symbol_box", 8.25), event("paddles_removed_after_shock", 10),
                event("shock_command", 7, source="audio")]
    report = evaluate_reference([*evidence, event("start_compressions_command", 9, source="audio")])
    assert len(report["rules"]) == 16
    shock = by_step(report, 14)
    assert shock["timestamps"]["button_to_screen_delay"] == 0.25
    assert shock["flags"] == ["timing_not_checked"]
    assert "shock_symbol_box-8.25" in shock["evidence"]
    assert by_step(report, 16)["kind"] == "fail"
    report = evaluate_reference([*evidence, event("start_compressions_command", 10, source="audio")])
    assert by_step(report, 16)["order"] == "unverified"
    assert report["overall"]["result"] == "incomplete"


def test_saved_resume_alias_uses_words_and_exact_match_supersedes_fragment():
    fragment = event("oxygen_away_command", 1.1, end=1.5, source="audio", text="oxygen away")
    full = event("oxygen_away_command", 1, end=1.5, source="audio", text="free flowing oxygen away")
    report = evaluate_reference([fragment, full,
        event("resume_compressions_command", 3, source="audio", text="continue chest compressions"),
        event("resume_compressions_command", 4, source="audio")])
    assert by_step(report, 1)["evidence"] == [full.event_id]
    assert by_step(report, 3)["kind"] == "pass_direct"
    assert by_step(report, 16)["kind"] == "unable_to_verify"


@pytest.mark.parametrize("text,expected", [
    ("Stop.", "stop_compressions_command"), (" Start ", "start_compressions_command"),
    ("Don't stop", None), ("startled", None), ("We can start now", None),
    ("Free flowing oxygen away.", "oxygen_away_command"),
])
def test_reference_speech_keeps_source_times_and_requires_isolated_short_commands(text, expected):
    words = [{"text": text, "start": 2, "end": 3, "probability": 0.8}]
    result = detect_reference_commands(words, model="test")
    assert [item.event_name for item in result] == ([expected] if expected else [])
    if expected:
        assert (result[0].start, result[0].end, result[0].confidence) == (2, 3, 0.8)
