"""A11: the defibrillator's charging tone (the Ground-Truth Procedure Sequence v1.0, step 5; D-139, P-049).

The tone comes from Sanjeevan's charging-tone classifier (event charging_sound). A11 owns "tone before the shock";
the tone's place after "Charging" and before the gel phase is S1's (the tone is not a spoken command, so it is
outside A7's audio scope). A shock on the screen proves the charge, so with the shock A11 never fails.

The full configs/rules.yaml with A11 approved (testing practice, methods.md). Synthetic timelines only.
"""
import copy
import json
import unittest

import yaml

from pipeline.config import ROOT
from rules import demo
from rules.adapters.observations import adapt
from rules.config import RuleEngineConfig, load_rules_config
from rules.coverage import TimelineHeader
from rules.engine import assess
from rules.registry import discover
from schemas.event import Event

CATALOGUE = yaml.safe_load((ROOT / "configs/rules.yaml").read_text(encoding="utf-8"))
REGIONS = tuple(load_rules_config().engine.regions)


def config():
    data = copy.deepcopy(CATALOGUE)
    for entry in data["rules"]:
        if entry["id"] == "A11":
            entry["status"] = "approved"
    return RuleEngineConfig.from_dict(data)


CONFIG = config()


def screen(t=15.0):
    return Event("shock_delivered_on_screen", t, t, "annotation", 1.0, event_id="shock")


def tone(start, event_id="tone", confidence=1.0, length=1.7):
    """A charging tone as the classifier reports it: its start and end, from the audio of the LS camera."""
    return Event("charging_sound", start, start + length, "audio", confidence, event_id=event_id,
                 metadata={"model_id": "tone_detect_v1"})


def header(clear=((0.0, 30.0),)):
    data = {"duration_seconds": 30.0, "analyses_run": {"video": True, "audio": True}}
    if clear is not None:
        data["visibility"] = {"region:audio": [list(c) for c in clear]}
    return TimelineHeader.from_dict(data, regions=REGIONS)


def outcome(events, head=None):
    return assess(events, CONFIG, header=head if head is not None else header(), registry=discover()).outcome("A11")


class WithTheShockOnScreen(unittest.TestCase):
    def test_a_tone_before_the_shock_passes(self):
        result = outcome([tone(8.0), screen()])
        self.assertEqual((result.kind, result.evidence, result.flags), ("pass_direct", ("tone", "shock"), ()))
        self.assertEqual(result.timestamps, {"charging_sound": 8.0, "shock_delivered_on_screen": 15.0})
        self.assertIn("before the shock", result.reason)

    def test_a_tone_running_into_the_shock_is_not_after_it(self):
        result = outcome([tone(14.0), screen()])   # 14.0-15.7 s: overlaps the shock, a tie never breaks an order
        self.assertEqual(result.kind, "pass_direct")
        self.assertIn("at (within the tolerance of) the shock", result.reason)

    def test_any_one_tone_before_the_shock_counts(self):
        result = outcome([tone(8.0, "early"), tone(22.0, "recharge"), screen()])
        self.assertEqual((result.kind, result.evidence), ("pass_direct", ("early", "shock")))

    def test_no_tone_with_clear_audio_contradicts_the_shock_and_is_never_a_fail(self):
        result = outcome([screen()])
        self.assertEqual(result.kind, "unable_to_verify")
        self.assertIn("contradictory", result.flags)
        self.assertIn("shows the defibrillator was charged", result.reason)

    def test_no_tone_without_clear_audio_is_unable_to_verify(self):
        result = outcome([screen()], header(None))
        self.assertEqual(result.kind, "unable_to_verify")
        self.assertNotIn("contradictory", result.flags)
        self.assertIn("the audio was not clear throughout", result.reason)

    def test_a_low_confidence_tone_is_unable_to_verify(self):
        result = outcome([tone(8.0, "weak", confidence=0.1), screen()])
        self.assertEqual((result.kind, result.evidence), ("unable_to_verify", ("weak",)))
        self.assertIn("low_confidence_evidence", result.flags)

    def test_a_tone_only_after_the_shock_contradicts_it_and_is_never_a_fail(self):
        result = outcome([screen(), tone(20.0)])
        self.assertEqual((result.kind, result.evidence), ("unable_to_verify", ("tone", "shock")))
        self.assertIn("contradictory", result.flags)

    def test_never_a_fail_whatever_the_audio(self):
        for events in ([screen()], [screen(), tone(20.0)], [tone(8.0, confidence=0.1), screen()]):
            for head in (header(), header(None), header(((5.0, 30.0),))):
                with self.subTest(events=[e.event_id for e in events]):
                    self.assertNotEqual(outcome(events, head).kind, "fail")


class WithoutAShockTime(unittest.TestCase):
    def test_a_tone_heard_is_not_evaluable_because_of_r5(self):
        result = outcome([tone(8.0)])
        self.assertEqual((result.kind, result.blocked_by, result.evidence), ("not_evaluable", "R5", ("tone",)))

    def test_no_tone_with_clear_audio_throughout_is_missing(self):
        """D-121: no charge (and no shock) is judged on A11's own evidence."""
        result = outcome([Event("Gel applied", 2, 2, "annotation", 1.0, event_id="gel")])
        self.assertEqual((result.kind, result.failure_code), ("fail", "missing"))

    def test_no_tone_without_clear_audio_is_not_evaluable(self):
        gel = Event("Gel applied", 2, 2, "annotation", 1.0, event_id="gel")
        self.assertEqual(outcome([gel], header(None)).kind, "not_evaluable")
        self.assertEqual(outcome([gel, tone(8.0, "weak", confidence=0.1)]).kind, "not_evaluable")   # never a Fail


class Catalogue(unittest.TestCase):
    def test_a11_owns_tone_before_the_shock_and_s1_its_place_in_the_procedure(self):
        order = CONFIG.procedure_order
        self.assertEqual({(r.before, r.after) for r in order.owned_by("A11")}, {("TONE", "R5")})
        self.assertLessEqual({("CHARGE", "TONE"), ("TONE", "R1"), ("TONE", "GELCMD")},
                             {(r.before, r.after) for r in order.owned_by("S1")})

    def test_the_tone_is_not_in_a7s_audio_scope(self):
        order = CONFIG.procedure_order
        self.assertFalse(order.step("TONE").scoped)
        self.assertFalse([r for r in order.owned_by("A7") if "TONE" in (r.before, r.after)])

    def test_the_classifier_label_maps_to_the_event(self):
        vocabulary = CONFIG.vocabulary
        self.assertEqual(vocabulary.modality("charging_sound"), "audio")
        self.assertFalse(vocabulary.is_unused("audio", "charging_sound"))
        self.assertIn("charging_sound", CONFIG.engine.regions["audio"])   # judged on the clear-audio intervals

    def test_pending_in_rules_yaml_and_approved_in_the_demo(self):
        real = assess([tone(8.0), screen()], load_rules_config(), header=header(), registry=discover())
        self.assertEqual(real.outcome("A11").kind, "pending")
        demo_rules = {r.id: r.status for r in demo.load_rules_config(demo.DEMO_CONFIG).rules}
        self.assertEqual(demo_rules["A11"], "approved")

    def test_a_charging_sound_from_the_master_json_reaches_a11(self):
        """The classifier gives no confidence: the adapter's placeholder, marked not_reported (OQ-080)."""
        data = json.loads((ROOT / "tests/fixtures/rule_engine/arts_observations_example.json").read_text())
        data["models"].append({"id": "tone_model", "name": "tone_detect_v1", "task": "sound_event_detection"})
        data["events"].append({"id": "E900", "kind": "sound", "event_name": "charging_sound", "source": "audio",
                               "model_id": "tone_model", "stream_id": "audio_1", "start_s": 5.0, "end_s": 6.7,
                               "confidence": None, "origin": "model_prediction"})
        events, _ = adapt(data)
        tone_event = next(e for e in events if e.event_id == "E900")
        self.assertEqual((tone_event.event_name, tone_event.source), ("charging_sound", "audio"))
        self.assertEqual(tone_event.metadata["confidence_kind"], "not_reported")
        self.assertEqual(outcome([tone_event, screen()]).kind, "pass_direct")


if __name__ == "__main__":
    unittest.main()
