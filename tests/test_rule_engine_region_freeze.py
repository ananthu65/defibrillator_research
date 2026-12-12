"""D-138 (branch feature/rules-without-regions): the region freeze.

The model output gives no region visibility and no paddle-in-zone overlap yet (OQ-079, OQ-004), so
configs/rule_engine/engine.yaml freezes the placement zones, the paddle and gel regions, the events derived from
zone overlap, the annotation path, and R1 and R8. The code stays; unfrozen() lifts the freeze. Synthetic
timelines only.
"""
import contextlib
import copy
import io
from pathlib import Path
import tempfile
import unittest

import yaml

from annotation import audit_rule_engine_checks, export_rule_engine_records
from annotation.rule_engine_freeze import annotation_path_frozen, refuse_if_frozen
from pipeline.config import ROOT
from rules import demo
from rules.adapters import annotation as annotation_adapter
from rules.config import EngineSettings, RuleEngineConfig, load_rules_config
from rules.coverage import COVERED, FROZEN_BASIS, REGION_NOT_CHECKED, UNKNOWN, Coverage, TimelineHeader
from rules.engine import assess
from rules.errors import ConfigError
from rules.prepare import prepare_timeline
from rules.registry import discover
from rules.render import REPORT_VERSION, report
from schemas.event import Event

CATALOGUE = yaml.safe_load((ROOT / "configs/rules.yaml").read_text(encoding="utf-8"))
ENGINE = yaml.safe_load((ROOT / "configs/rule_engine/engine.yaml").read_text(encoding="utf-8"))
FROZEN = load_rules_config()
REGIONS = tuple(FROZEN.engine.regions)
ZONES = ("apical_zone", "sternal_zone", "apical_paddle", "sternal_paddle", "apical_gel", "sternal_gel")
OVERLAP_EVENTS = ("apical_paddle_placed", "sternal_paddle_placed", "apical_gel_applied", "sternal_gel_applied")


def approved(*rule_ids):
    """The real catalogue entries (with their parameters) approved: only these rules when given, else all."""
    data = copy.deepcopy(CATALOGUE)
    data["rules"] = [{**rule, "status": "approved"} for rule in data["rules"] if not rule_ids or rule["id"] in rule_ids]
    return RuleEngineConfig.from_dict(data)


def ev(label, t, event_id=None):
    return Event(label, t, t, "annotation", 1.0, event_id=event_id or f"{label}@{t}", camera_angle="LS")


def header(duration=20.0):
    """Every camera region, including the frozen ones, stated visible throughout: the freeze must ignore it."""
    visibility = {f"region:{r}": [[0.0, duration]] for r in REGIONS if r != "audio"}
    return TimelineHeader.from_dict({"recording_id": None, "camera_angle": "LS", "duration_seconds": duration,
                                     "analyses_run": {"video": True, "audio": False}, "coverage": {},
                                     "visibility": visibility}, regions=REGIONS)


R2_PASS = [ev("first_paddle_taken", 5), ev("first_paddle_firmly_on_the_chest", 7, "p1"), ev("second_paddle_taken", 9, "s2")]
R2_WRONG = [ev("first_paddle_taken", 5), ev("second_paddle_taken", 7), ev("first_paddle_firmly_on_the_chest", 9)]


class TheFreezeSetting(unittest.TestCase):
    def test_the_branch_freezes_the_zones_the_overlap_events_the_annotation_path_r1_and_r8(self):
        engine = FROZEN.engine
        self.assertEqual(set(engine.frozen_rules), {"R1", "R8"})
        self.assertEqual(set(engine.frozen_regions), set(ZONES))
        self.assertEqual(set(engine.frozen_events), set(OVERLAP_EVENTS))
        self.assertTrue(engine.annotation_path_frozen)
        self.assertNotIn("screen", engine.frozen_regions)   # R5's screen and the audio are not regions of the zones
        self.assertNotIn("audio", engine.frozen_regions)

    def test_frozen_rules_are_switched_off_even_when_approved(self):
        config = approved()
        self.assertEqual({r.id for r in config.rules if not r.enabled}, {"R1", "R8"})
        result = assess(R2_PASS, config, header=header(), registry=discover())
        self.assertFalse({o.rule_id for o in result.outcomes} & {"R1", "R8"})
        self.assertEqual(len(result.outcomes), 17)   # 19 rules less R1 and R8 (A11 in, D-139)

    def test_unfrozen_restores_the_configuration_as_written(self):
        lifted = approved().unfrozen()
        self.assertTrue(all(r.enabled for r in lifted.rules))
        self.assertEqual((lifted.engine.frozen_rules, lifted.engine.frozen_regions, lifted.engine.frozen_events,
                          lifted.engine.annotation_path_frozen), ((), (), (), False))
        data = copy.deepcopy(CATALOGUE)   # a rule rules.yaml itself disables stays disabled
        data["rules"] = [{"id": "R1", "status": "approved", "enabled": False}, {"id": "R2", "status": "approved"}]
        self.assertFalse(RuleEngineConfig.from_dict(data).unfrozen().rule("R1").enabled)

    def test_without_the_block_nothing_is_frozen(self):
        data = copy.deepcopy(ENGINE)
        data.pop("region_freeze")
        engine = EngineSettings.from_dict(data)
        self.assertEqual((engine.frozen_rules, engine.frozen_regions, engine.frozen_events,
                          engine.annotation_path_frozen), ((), (), (), False))

    def test_an_invalid_block_is_a_configuration_error(self):
        for key, value, message in (("regions", ["apical_zon"], "coverage_policy.regions"),
                                    ("rules", "R1", "region_freeze.rules"),
                                    ("events", [""], "region_freeze.events"),
                                    ("colour", ["x"], "region_freeze")):
            with self.subTest(key=key):
                data = copy.deepcopy(ENGINE)
                data["region_freeze"][key] = value
                with self.assertRaisesRegex(ConfigError, message):
                    EngineSettings.from_dict(data)


class FrozenEventsAndRegions(unittest.TestCase):
    def test_events_derived_from_zone_overlap_are_set_aside_never_evidence(self):
        events = [ev(name, 5 + i) for i, name in enumerate(OVERLAP_EVENTS)] + [ev("first_paddle_taken", 3)]
        prepared = prepare_timeline(events, FROZEN)
        self.assertEqual({e.event_name for e in prepared.frozen}, set(OVERLAP_EVENTS))
        self.assertEqual([e.event_name for e in prepared.events], ["first_paddle_taken"])
        lifted = prepare_timeline(events, FROZEN.unfrozen())
        self.assertEqual(lifted.frozen, ())
        self.assertEqual(len(lifted.events), 5)

    def test_a_frozen_region_is_unknown_and_flagged_whatever_the_header_says(self):
        coverage = Coverage(prepare_timeline([], FROZEN), FROZEN, header())
        for region in ZONES:
            with self.subTest(region=region):
                status = coverage.region_status(region, (1.0, 3.0))
                self.assertEqual((status.status, status.basis), (UNKNOWN, FROZEN_BASIS))
        missing = coverage.missing("apical_paddle_placed")   # governed by apical_zone
        self.assertEqual(missing.outcome, "unable_to_verify")
        self.assertIn(REGION_NOT_CHECKED, missing.flags)
        self.assertEqual(coverage.region_status("screen", (1.0, 3.0)).status, COVERED)   # not frozen

    def test_lifted_the_same_header_covers_the_zones(self):
        coverage = Coverage(prepare_timeline([], FROZEN.unfrozen()), FROZEN.unfrozen(), header())
        self.assertEqual(coverage.region_status("apical_zone", (1.0, 3.0)).status, COVERED)


class RegionDependentParts(unittest.TestCase):
    """R2/R3/R4/R6: the region-dependent part is not checked. A direct-evidence Pass stays a Pass, flagged; the
    overall result is Incomplete, never Pass (like an unset time limit). No evidence stays Unable to Verify."""

    def test_a_direct_pass_stays_a_pass_flagged_and_the_overall_result_is_incomplete(self):
        result = assess(R2_PASS, approved("R2"), header=header(), registry=discover())
        outcome = result.outcome("R2")
        self.assertEqual((outcome.kind, outcome.evidence), ("pass_direct", ("p1", "s2")))
        self.assertIn(REGION_NOT_CHECKED, outcome.flags)
        self.assertIn("frozen (D-138)", outcome.reason)
        self.assertEqual(result.overall.result, "incomplete")
        self.assertEqual([(i.rule_ids, i.category) for i in result.overall.incomplete], [(("R2",), "region not checked")])

    def test_lifted_the_same_pass_is_clean(self):
        outcome = assess(R2_PASS, approved("R2").unfrozen(), header=header(), registry=discover()).outcome("R2")
        self.assertEqual(outcome.kind, "pass_direct")
        self.assertNotIn(REGION_NOT_CHECKED, outcome.flags)

    def test_a_wrong_place_step_is_unable_to_verify_never_a_fail(self):
        outcome = assess(R2_WRONG, approved("R2"), header=header(), registry=discover()).outcome("R2")
        self.assertEqual(outcome.kind, "unable_to_verify")
        self.assertIn(REGION_NOT_CHECKED, outcome.flags)
        lifted = assess(R2_WRONG, approved("R2").unfrozen(), header=header(), registry=discover()).outcome("R2")
        self.assertEqual((lifted.kind, lifted.failure_code), ("fail", "taken_before_first_placed"))

    def test_a_missing_step_is_unable_to_verify_and_not_listed_as_incomplete(self):
        result = assess([ev("first_paddle_taken", 5)], approved("R3"), header=header(), registry=discover())
        outcome = result.outcome("R3")
        self.assertIn(outcome.kind, ("unable_to_verify", "not_evaluable"))
        self.assertIn(REGION_NOT_CHECKED, outcome.flags)
        self.assertNotIn("region not checked", [i.category for i in result.overall.incomplete])

    def test_the_report_has_no_r1_or_r8_and_the_new_version(self):
        document = report(assess(R2_PASS, approved(), header=header(), registry=discover()))
        self.assertEqual(REPORT_VERSION, 17)
        self.assertFalse({r["rule_id"] for r in document["rules"]} & {"R1", "R8"})


class TheAnnotationPathRefuses(unittest.TestCase):
    def test_the_setting_is_read_from_engine_yaml(self):
        self.assertTrue(annotation_path_frozen())
        self.assertIn("frozen on this branch", refuse_if_frozen("x"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "engine.yaml"
            path.write_text("schema_version: 1\n", encoding="utf-8")
            self.assertFalse(annotation_path_frozen(path))
            self.assertIsNone(refuse_if_frozen("x", path))

    def test_the_exporter_audit_and_adapter_exit_2_before_touching_any_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            for name, main, args in (
                    ("exporter", export_rule_engine_records.main, ["--backup-root", str(Path(tmp) / "none")]),
                    ("audit", audit_rule_engine_checks.main, ["--backup-root", str(Path(tmp) / "none")]),
                    ("adapter", annotation_adapter.main, ["--records", str(Path(tmp) / "none.jsonl")])):
                with self.subTest(name=name):
                    stderr = io.StringIO()
                    with contextlib.redirect_stderr(stderr):
                        self.assertEqual(main([*args, "--output", str(out)]), 2)
                    self.assertIn("D-138", stderr.getvalue())
                    self.assertFalse(out.exists())

    def test_the_demo_records_option_refuses(self):
        with self.assertRaisesRegex(ValueError, "frozen on this branch"):
            demo.run_records(Path("records.jsonl"), demo.DEV_OUTPUT_ROOT / "demo" / "x", out=lambda line: None)


if __name__ == "__main__":
    unittest.main()
