"""A9 "charging" and A10 "applying gel", compulsory since the Ground-Truth Procedure Sequence v1.0 (D-133, D-134;
P-047); and the shock command removed (A5, D-135).

The full configs/rules.yaml with A9 and A10 approved (testing practice, methods.md). Synthetic timelines only;
command events carry their Whisper segment (D-125).
"""
import copy
import unittest

import yaml

from pipeline.config import ROOT
from rules import demo
from rules.config import RuleEngineConfig, load_rules_config
from rules.coverage import TimelineHeader
from rules.engine import assess
from rules.registry import discover
from schemas.event import Event

CATALOGUE = yaml.safe_load((ROOT / "configs/rules.yaml").read_text(encoding="utf-8"))
REGIONS = tuple(load_rules_config().engine.regions)
RULES = {"A9": "charging_command", "A10": "gel_announcement_command"}


def config():
    data = copy.deepcopy(CATALOGUE)
    for entry in data["rules"]:
        if entry["id"] in RULES:
            entry["status"] = "approved"
    return RuleEngineConfig.from_dict(data)


CONFIG = config()


def screen(t=15):
    return Event("shock_delivered_on_screen", t, t, "annotation", 1.0, event_id="shock")


def said(name, start, event_id="cmd", confidence=0.9):
    return Event(name, start, start + 1.0, "audio", confidence, event_id=event_id,
                 metadata={"text": "x", "confidence_kind": "asr_proxy"})


def header(clear=((0.0, 30.0),)):
    data = {"duration_seconds": 30.0, "analyses_run": {"video": True, "audio": True}}
    if clear is not None:
        data["visibility"] = {"region:audio": [list(c) for c in clear]}
    return TimelineHeader.from_dict(data, regions=REGIONS)


def outcome(rule_id, events, head=None):
    return assess(events, CONFIG, header=head if head is not None else header(), registry=discover()).outcome(rule_id)


class EachRule(unittest.TestCase):
    def test_said_before_the_shock_passes_with_no_time_limit(self):
        for rule_id, name in RULES.items():
            with self.subTest(rule_id):
                result = outcome(rule_id, [said(name, 8), screen()])
                self.assertEqual((result.kind, result.timing_checked, result.flags), ("pass_direct", None, ()))

    def test_said_only_after_the_shock_is_after_shock_with_clear_audio_before_it(self):
        for rule_id, name in RULES.items():
            with self.subTest(rule_id):
                self.assertEqual(outcome(rule_id, [screen(), said(name, 20)]).failure_code, "after_shock")
                unclear = outcome(rule_id, [screen(), said(name, 20)], header(((5.0, 30.0),)))   # D-128
                self.assertEqual(unclear.kind, "unable_to_verify")
                self.assertIn("correct_occurrence_unseen", unclear.flags)

    def test_missing_needs_clear_audio(self):
        for rule_id, name in RULES.items():
            with self.subTest(rule_id):
                self.assertEqual(outcome(rule_id, [screen()]).failure_code, "missing")
                self.assertEqual(outcome(rule_id, [screen()], header(None)).kind, "unable_to_verify")
                weak = said(name, 8, "weak", confidence=0.1)
                self.assertEqual(outcome(rule_id, [weak, screen()]).kind, "unable_to_verify")   # never a Fail

    def test_without_a_shock_time(self):
        for rule_id, name in RULES.items():
            with self.subTest(rule_id):
                seen = outcome(rule_id, [said(name, 8)])
                self.assertEqual((seen.kind, seen.blocked_by), ("not_evaluable", "R5"))
                gel = Event("Gel applied", 2, 2, "annotation", 1.0, event_id="gel")
                self.assertEqual(outcome(rule_id, [gel]).failure_code, "missing")   # clear audio throughout (D-121)


class Catalogue(unittest.TestCase):
    def test_each_owns_said_before_the_shock(self):
        order = CONFIG.procedure_order
        self.assertEqual({(r.before, r.after) for r in order.owned_by("A9")}, {("CHARGE", "R5")})
        self.assertEqual({(r.before, r.after) for r in order.owned_by("A10")}, {("GELCMD", "R5")})

    def test_pending_in_rules_yaml_and_approved_in_the_demo(self):
        real = assess([said("charging_command", 8), screen()], load_rules_config(), header=header(),
                      registry=discover())
        self.assertEqual({real.outcome(r).kind for r in RULES}, {"pending"})
        demo_rules = {r.id: r.status for r in demo.load_rules_config(demo.DEMO_CONFIG).rules}
        self.assertEqual((demo_rules["A9"], demo_rules["A10"]), ("approved", "approved"))

    def test_the_shock_command_rule_is_removed(self):
        """D-135: no rule, no catalogue entry, no step; the event name stays in the vocabulary."""
        self.assertNotIn("A5", discover())
        self.assertNotIn("A5", [r.id for r in load_rules_config().rules])
        self.assertIn("shock_command", load_rules_config().vocabulary.events)


if __name__ == "__main__":
    unittest.main()
