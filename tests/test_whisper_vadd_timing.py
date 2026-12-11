import unittest

from audio.asr.whisper_vadd import source_words
from audio.commands.detect import detect_timed_commands


class VadTimingTests(unittest.TestCase):
    def test_commands_are_timed_on_the_recording_and_cannot_cross_inserted_silence(self):
        spans = [(0, 16000, 64000), (20000, 36000, 160000)]
        result = {"segments": [{"words": [
            {"word": "stand", "start": 0.80, "end": 0.99, "probability": 0.9},
            {"word": "discard", "start": 1.03, "end": 1.18, "probability": 0.9},
            {"word": "clear", "start": 1.32, "end": 1.45, "probability": 0.9},
            {"word": "stand", "start": 1.50, "end": 1.65, "probability": 0.9},
            {"word": "clear", "start": 1.68, "end": 1.80, "probability": 0.8},
        ]}]}

        groups = source_words(result, spans)
        events = [event for words in groups for event in detect_timed_commands(
            words, {"stand_clear_command": ["stand clear"]},
        )]

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_name, "stand_clear_command")
        self.assertAlmostEqual(events[0].start, 10.25)
        self.assertAlmostEqual(events[0].end, 10.55)
        self.assertEqual(events[0].metadata["time_basis"], "word")
        self.assertEqual(events[0].confidence, 0.8)


if __name__ == "__main__":
    unittest.main()
