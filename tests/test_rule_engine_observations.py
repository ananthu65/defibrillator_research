"""The ARTS observations adapter (P-048, D-137): arts_master.json -> shared Events + TimelineHeader.

Synthetic documents only: the fixture is the DEMO_001 example from the format specification (no participant
data). Engine runs use the full configs/rules.yaml or its demo copy (testing practice, methods.md).
"""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from pipeline.config import ROOT
from rules import demo
from rules.adapters import observations
from rules.config import load_rules_config
from rules.coverage import TimelineHeader
from rules.engine import assess
from rules.errors import TimelineError
from rules.registry import discover
from rules.run import load_timeline

EXAMPLE_PATH = ROOT / "tests/fixtures/rule_engine/arts_observations_example.json"
EXAMPLE = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
CONFIG = load_rules_config()
REGIONS = tuple(CONFIG.engine.regions)


def changed(**changes):
    data = copy.deepcopy(EXAMPLE)
    for path, value in changes.items():
        target = data
        *parents, last = path.split("__")
        for key in parents:
            target = target[int(key)] if key.isdigit() else target[key]
        target[int(last) if last.isdigit() else last] = value
    return data


class Conversion(unittest.TestCase):
    def setUp(self):
        self.events, self.header = observations.adapt(copy.deepcopy(EXAMPLE))

    def test_events(self):
        self.assertEqual([(e.event_id, e.event_name, e.source, e.camera_angle) for e in self.events],
                         [("E001", "first_paddle_taken", "video", "LL"), ("E002", "second_paddle_taken", "video", "LL"),
                          ("E003", "stand_clear_command", "audio", None)])
        self.assertEqual((self.events[2].start, self.events[2].end), (12.1, 12.8))   # the Whisper segment (D-125)

    def test_metadata_keeps_the_rest(self):
        video, audio = self.events[0], self.events[2]
        self.assertEqual((video.metadata["subject_class"], video.metadata["supporting_detection_ids"],
                          video.metadata["frame_index"], video.metadata["confidence_kind"]),
                         ("paddle_apical", ["D001"], 262, "model"))
        self.assertEqual((audio.metadata["text"], audio.metadata["kind"]), ("all stand clear", "command"))

    def test_a_null_confidence_is_marked_not_reported(self):
        self.assertEqual((self.events[2].confidence, self.events[2].metadata["confidence_kind"]), (1.0, "not_reported"))

    def test_header(self):
        self.assertEqual(self.header, {"recording_id": "DEMO_001", "camera_angle": "LL", "duration_seconds": 18.0,
                                       "analyses_run": {"video": True, "audio": True},
                                       "coverage": {"modality:video": "unknown"}})
        TimelineHeader.from_dict(self.header, regions=REGIONS)   # a valid header

    def test_the_labels_are_known(self):
        result = assess(self.events, CONFIG, header=TimelineHeader.from_dict(self.header, regions=REGIONS),
                        registry=discover())
        self.assertNotIn("unknown_labels_present", [a.code for a in result.prepared.anomalies])


class NoFalseFailFromAnalysedVideo(unittest.TestCase):
    """A model having run says nothing about whether the screen or a zone was in view (D-128): no missing Fail."""

    def test_without_stated_visibility_a_missing_shock_is_unable_to_verify(self):
        events, header = load_timeline(EXAMPLE_PATH)
        result = assess(events, demo.load_rules_config(demo.DEMO_CONFIG),
                        header=TimelineHeader.from_dict(header, regions=REGIONS), registry=discover())
        self.assertEqual(result.outcome("R5").kind, "unable_to_verify")
        self.assertNotEqual(result.outcome("R3").kind, "fail")


class RunCommand(unittest.TestCase):
    def test_rules_run_reads_the_format_itself(self):
        events, header = load_timeline(EXAMPLE_PATH)
        self.assertEqual((len(events), header["recording_id"]), (3, "DEMO_001"))

    def test_the_adapter_command_writes_a_timeline_rules_run_reads(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "timeline.json"
            self.assertEqual(observations.main(["--input", str(EXAMPLE_PATH), "--output", str(out)]), 0)
            events, header = load_timeline(out)
            self.assertEqual(([e.event_id for e in events], header["camera_angle"]), (["E001", "E002", "E003"], "LL"))


class Validation(unittest.TestCase):
    CASES = {
        "schema version": changed(schema_version="arts-observations-v9.9"),
        "timebase": changed(recording__timebase="frames"),
        "label vocabulary": changed(recording__label_vocabulary_version="arts-labels-v0"),
        "duration": changed(recording__duration_s=0),
        "unknown stream": changed(events__0__stream_id="cam_T"),
        "unknown model": changed(events__0__model_id="other_model"),
        "unknown detection": changed(events__0__supporting_detection_ids=["D999"]),
        "frame detection": changed(frames__0__detection_ids=["D999"]),
        "end before start": changed(events__0__end_s=1.0),
        "confidence above 1": changed(events__0__confidence=1.5),
        "source and stream": changed(events__2__source="video"),
        "duplicate ids": changed(events__1__id="E001"),
        "coverage of an unknown stream": changed(coverage={"cam_T": {"analyzed_ranges_s": [[0.0, 18.0]]}}),
    }

    def test_each_problem_is_refused_before_any_assessment(self):
        for case, data in self.CASES.items():
            with self.subTest(case):
                with self.assertRaises(TimelineError) as caught:
                    observations.adapt(data)
                self.assertEqual(caught.exception.code, "invalid_observations")

    def test_two_cameras_are_refused(self):
        data = changed()
        data["streams"].append({"id": "cam_T", "type": "video", "camera": "T", "sync_offset_s": 0.0})
        with self.assertRaisesRegex(TimelineError, "D-032"):
            observations.adapt(data)

    def test_a_new_version_is_a_settings_change(self):
        settings = observations.load_settings()
        settings["supported_schema_versions"] = [*settings["supported_schema_versions"], "arts-observations-v1.1"]
        events, _ = observations.adapt(changed(schema_version="arts-observations-v1.1"), settings)
        self.assertEqual(len(events), 3)


class Origins(unittest.TestCase):
    def test_a_human_origin_becomes_annotation_evidence(self):
        events, _ = observations.adapt(changed(events__0__origin="annotation"))
        self.assertEqual(events[0].source, "annotation")


class ProposedCoverageFields(unittest.TestCase):
    """OQ-079: region visibility and clear-audio intervals, read when present, clipped to readable time."""

    def test_regions_and_clear_audio(self):
        data = changed()
        data["coverage"]["cam_LL"] = {"analyzed_ranges_s": [[0.0, 18.0]], "unreadable_ranges_s": [[5.0, 6.0]],
                                      "regions": {"screen": [[0.0, 18.0]], "apical_zone": [[2.0, 10.0]],
                                                  "sternal_zone": []}}
        data["coverage"]["audio_1"] = {"analyzed_ranges_s": [[0.0, 18.0]], "clear_ranges_s": [[0.0, 9.0], [11.0, 18.0]]}
        _, header = observations.adapt(data)
        self.assertEqual(header["visibility"], {"region:screen": [[0.0, 5.0], [6.0, 18.0]],
                                                "region:apical_zone": [[2.0, 5.0], [6.0, 10.0]],
                                                "region:sternal_zone": [],
                                                "region:audio": [[0.0, 9.0], [11.0, 18.0]]})
        self.assertEqual(header["coverage"], {"modality:video": "unknown", "region:screen": "unknown",
                                              "region:apical_zone": "unknown", "region:sternal_zone": "not_covered"})
        TimelineHeader.from_dict(header, regions=REGIONS)

    def test_a_region_in_view_throughout_is_covered(self):
        data = changed()
        data["coverage"]["cam_LL"]["regions"] = {"screen": [[0.0, 18.0]]}
        _, header = observations.adapt(data)
        self.assertEqual(header["coverage"]["region:screen"], "covered")

    def test_clear_audio_on_a_video_stream_is_refused(self):
        data = changed()
        data["coverage"]["cam_LL"]["clear_ranges_s"] = [[0.0, 18.0]]
        with self.assertRaises(TimelineError):
            observations.adapt(data)


if __name__ == "__main__":
    unittest.main()
