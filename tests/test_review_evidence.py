from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.review_evidence import ARTIFACT_DIR, prepare_review_evidence
from pipeline.reference_sequence import review_reference
from pipeline.review_observations import AUDIO_SUPPLEMENT, SESSION_CLOCK, STREAM_CLOCK, merge_observations, producer_documents
from pipeline.video_evidence import derive_video_evidence
from schemas.event import Event
from webApp.backend.presentation import review_demo


def build_saved_run(folder):
    def box(label, bounds, confidence=0.9):
        return {"label": label, "xyxy": bounds, "confidence": confidence}

    def raw(name, index, source="video"):
        return {"event_name": name, "start": index / 30, "end": index / 30, "source": source, "confidence": 0.9}

    frames = []
    for index in range(54):
        zones = [box("apical_placement_zone", [10, 10, 60, 50]), box("sternal_placement_zone", [120, 10, 170, 50])]
        if index == 0:
            zones.append(box("sternal_placement_zone", [121, 10, 170, 50], 0.7))
        apical = [20, 20, 40, 40] if index >= 24 else [20, 65, 40, 85]
        sternal = [130, 20, 150, 40] if index >= 42 else [130, 65, 150, 85]
        boxes = zones + [box("paddle_apical", apical), box("paddle_sternal", sternal)]
        if index < 23:
            bottle = [25, 30, 32, 40] if index < 11 else [130, 30, 137, 40]
            boxes.append(box("learner_hand", bottle))
        frames.append({"frame": index, "time_s": index / 30, "width": 200, "height": 100, "boxes": boxes})
    actions = [(0, 4), (0, 17), (2, 24), (4, 42), (6, 50)]
    names = ["gel_applied", "gel_applied", "paddles_firmly_on_chest", "shock_delivered_on_screen"]
    timeline = {"header": {"recording_id": "synthetic", "camera_angle": "LS", "duration_seconds": 1.8,
                           "analyses_run": {"video": True, "audio": True}},
                "events": [raw(name, frame) for name, (_, frame) in zip(names, [a for a in actions if a[0] != 2], strict=True)]
                          + [raw("stand_clear_command", 39, "audio")]}
    (folder / "timeline.json").write_text(json.dumps(timeline), encoding="utf-8")
    (folder / "boxes.jsonl").write_text("".join(json.dumps(frame) + "\n" for frame in frames), encoding="utf-8")
    (folder / "action_candidates.json").write_text(json.dumps({"predictions": [
        {"action_id": action, "frame_index": frame, "time_s": frame / 30, "score": 0.9} for action, frame in actions
    ]}), encoding="utf-8")
    (folder / "model_status.json").write_text(json.dumps({"audio": "complete"}), encoding="utf-8")


class ReviewEvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        build_saved_run(self.folder)

    def test_full_handoff_preserves_raw_objects_and_derives_paddles_and_gel(self):
        evidence = prepare_review_evidence(self.folder)
        target = self.folder / ARTIFACT_DIR
        master = json.loads((target / "master_observations.json").read_text(encoding="utf-8"))
        placements = {e["event_name"]: e for e in evidence["candidates"]}
        self.assertEqual(set(placements), {"apical_paddle_placed", "sternal_paddle_placed",
                                          "apical_gel_applied", "sternal_gel_applied"})
        self.assertAlmostEqual(placements["apical_paddle_placed"]["start"], 24 / 30)
        self.assertAlmostEqual(placements["sternal_paddle_placed"]["start"], 42 / 30)
        self.assertTrue(all(e["evidence_type"] == "inferred" for e in evidence["candidates"]))
        self.assertEqual(len(master["frames"][0]["detection_ids"]), 6)
        self.assertEqual(evidence["duplicates_collapsed_for_geometry"], {"sternal_placement_zone": 1})
        self.assertEqual(len(master["events"]), 6)
        self.assertTrue(all(s["coverage"] == "unknown" and not s["intervals_s"] for s in evidence["visibility"].values()))
        report = review_demo(target / "timeline.presentation.json")["report"]
        self.assertIn("demo_only", report["overall"]["flags"])
        order = next(r for r in report["rules"] if r["rule_id"] == "R8")
        self.assertEqual(order["kind"], "unable_to_verify")
        self.assertTrue({"geometry-apical-1", "geometry-sternal-1"}.issubset(order["evidence"]))

    def test_report_coverage_requires_reviewed_intervals_from_the_same_video(self):
        source = self.folder / "region_visibility.json"
        visibility = {"session_id": "synthetic", "stream_id": "video_1", "origin": "human_review",
                      "visibility": {"region:apical_zone": [[0.5, 1.0]]}}
        source.write_text(json.dumps(visibility), encoding="utf-8")
        result = prepare_review_evidence(self.folder)["visibility"]
        self.assertEqual(result["region:apical_zone"]["intervals_s"], ((0.5, 1.0),))
        self.assertFalse(result["region:sternal_zone"]["intervals_s"])
        visibility["visibility"] = {f"region:{paddle}_zone": [[0.0, 1.8]] for paddle in ("apical", "sternal")}
        source.write_text(json.dumps(visibility), encoding="utf-8")
        prepare_review_evidence(self.folder)
        document = review_demo(self.folder / ARTIFACT_DIR / "timeline.presentation.json")["report"]
        self.assertEqual(next(r["kind"] for r in document["rules"] if r["rule_id"] == "R8"), "pass_direct")
        visibility["session_id"] = "wrong"
        source.write_text(json.dumps(visibility), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "must match"):
            prepare_review_evidence(self.folder)

    def test_reference_audio_and_raw_placement_replay_without_changing_original_timeline(self):
        timeline = self.folder / "timeline.json"
        fixture = json.loads(timeline.read_text(encoding="utf-8"))
        fixture["events"][-1].update(start=0.05, end=0.07)
        timeline.write_text(json.dumps(fixture), encoding="utf-8")
        original = timeline.read_bytes()
        supplement = self.folder / AUDIO_SUPPLEMENT
        supplement.write_text(json.dumps({
            "session_id": "synthetic", "timebase": SESSION_CLOCK, "charging_status": "complete",
            "events": [
                Event("stop_compressions_command", 0.65, 0.7, "audio", 0.87, metadata={"text": "stop"}).to_dict(),
                Event("charging_sound", 0.1, 0.2, "audio", 0.95).to_dict(),
            ],
        }), encoding="utf-8")
        prepare_review_evidence(self.folder)
        result = review_reference(self.folder)["report"]
        self.assertEqual(result["rules"][4]["kind"], "pass_direct")
        self.assertEqual(result["rules"][6]["evidence"], ["reference-audio-0"])
        self.assertEqual(result["rules"][8]["evidence"], ["raw-action-2"])
        master = json.loads((self.folder / ARTIFACT_DIR / "master_observations.json").read_text(encoding="utf-8"))
        sound = next(event for event in master["events"] if event["event_name"] == "charging_sound")
        self.assertEqual(sound["kind"], "sound")
        self.assertEqual(sound["model_id"], "charging_sound_model")
        self.assertEqual(timeline.read_bytes(), original)

    def test_verified_stream_offset_is_applied_once(self):
        objects, actions, audio = deepcopy(producer_documents(self.folder))
        audio["recording"]["timebase"] = STREAM_CLOCK
        audio["streams"][0].update(sync_offset_s=0.05, sync_offset_verified=True)
        audio["events"][0]["confidence"] = None
        merged = merge_observations([objects, actions, audio])
        self.assertEqual(merged["recording"]["timebase"], SESSION_CLOCK)
        self.assertEqual(next(e["start_s"] for e in merged["events"] if e["source"] == "audio"), 1.35)
        self.assertIsNone(next(e["confidence"] for e in merged["events"] if e["source"] == "audio"))
        self.assertEqual(merge_observations([merged]), merged)
        audio["streams"][0]["sync_offset_verified"] = False
        with self.assertRaisesRegex(ValueError, "No verified clock"):
            merge_observations([objects, actions, audio])

    def test_invalid_references_and_duplicate_ids_are_rejected(self):
        objects, actions, audio = producer_documents(self.folder)
        actions["events"][0]["supporting_detection_ids"] = ["missing"]
        with self.assertRaisesRegex(ValueError, "Invalid evidence reference"):
            merge_observations([objects, actions, audio])
        actions["events"][1]["id"] = actions["events"][0]["id"]
        with self.assertRaisesRegex(ValueError, "Duplicate observation key"):
            merge_observations([objects, actions, audio])

    def test_occlusion_hides_the_transition_and_already_placed_is_not_a_transition(self):
        master = merge_observations(producer_documents(self.folder))
        for frame in master["frames"]:
            if frame["frame_index"] in (22, 23):
                frame["detection_ids"].remove(f"det-{frame['frame_index']}-2")
        for detection in master["object_detections"]:
            if detection["class_name"] == "paddle_sternal":
                detection["bbox_xyxy_px"] = [130, 20, 150, 40]
        derived = derive_video_evidence(master)
        self.assertEqual({e.event_name for e in derived["candidates"]}, {"apical_gel_applied", "sternal_gel_applied"})

    def test_disjoint_same_class_detections_stay_ambiguous(self):
        master = merge_observations(producer_documents(self.folder))
        duplicate = next(box for box in master["object_detections"] if box["id"] == "det-0-2")
        duplicate["bbox_xyxy_px"] = [175, 10, 195, 50]
        derived = derive_video_evidence(master)
        self.assertEqual(derived["ambiguous_frames_by_class"]["sternal_placement_zone"], 1)
        self.assertNotIn("sternal_placement_zone", derived["duplicates_collapsed_for_geometry"])

    def test_paddle_can_move_inside_zone_before_settling(self):
        master = merge_observations(producer_documents(self.folder))
        for box in master["object_detections"]:
            if box["class_name"] == "paddle_apical" and box["frame_index"] >= 24:
                x = 10 + 6 * min(box["frame_index"] - 24, 5)
                box["bbox_xyxy_px"] = [x, 20, x + 20, 40]
        evidence = derive_video_evidence(master)["candidates"]
        apical = next(event for event in evidence if event.event_name == "apical_paddle_placed")
        self.assertAlmostEqual(apical.metadata["entered_zone_s"], 24 / 30)
        self.assertAlmostEqual(apical.start, 29 / 30)
