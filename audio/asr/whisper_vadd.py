"""Run Sanjeevan's Whisper turbo + prompt2 + Silero vadD on one recording."""

import argparse
from bisect import bisect_right
import hashlib
import json
from pathlib import Path

from audio.commands.detect import detect_reference_commands, detect_timed_commands
from pipeline.review_models import AUDIO_CHECKPOINTS


HINT = ("Free flowing oxygen away. All stand clear. Continue chest compressions. "
        "Charging. Applying gel. Stop. Start.")
SAMPLE_RATE = 16000
GAP_SAMPLES = SAMPLE_RATE // 4
CHECKPOINT_SHA256 = "aff26ae408abcba5fbf8813c21e62b0941638c5f6eebfb145be0c9839262a19a"


def speech_clip(wav, spans):
    """Return the compressed audio and its (clip start, clip end, source start) spans."""
    import numpy as np

    if not spans:
        return wav, [(0, len(wav), 0)]
    gap = np.zeros(GAP_SAMPLES, dtype=np.float32)
    parts, mapping = [], []
    position = 0
    for span in spans:
        start, end = span["start"], span["end"]
        piece = wav[start:end]
        mapping.append((position, position + len(piece), start))
        parts.extend((piece, gap))
        position += len(piece) + len(gap)
    return np.concatenate(parts), mapping


def source_words(result, mapping):
    """Map the word times to the recording, leaving each VAD piece independent."""
    starts = [span[0] for span in mapping]
    groups = [[] for _ in mapping]
    for segment in result["segments"]:
        for word in segment.get("words", []):
            start = round(word["start"] * SAMPLE_RATE)
            end = round(word["end"] * SAMPLE_RATE)
            index = bisect_right(starts, start) - 1
            if index < 0:
                continue
            clip_start, clip_end, source_start = mapping[index]
            if not clip_start <= start < end <= clip_end:
                continue  # A word that overlaps inserted silence has no reliable source time.
            groups[index].append({
                "text": word["word"], "probability": word["probability"],
                "start": (source_start + start - clip_start) / SAMPLE_RATE,
                "end": (source_start + end - clip_start) / SAMPLE_RATE,
            })
    return groups


def transcribe(wav_path, model_dir, device, phrases, model_name="turbo"):
    import torch
    import whisper
    from silero_vad import get_speech_timestamps, load_silero_vad

    filename = AUDIO_CHECKPOINTS[model_name]
    expected_hash = CHECKPOINT_SHA256
    if model_name != "turbo":
        _, expected_hash, official_filename = whisper._MODELS[model_name].rsplit("/", 2)
        if official_filename != filename:
            raise ValueError(f"Unexpected checkpoint filename for Whisper {model_name}.")
    with (model_dir / filename).open("rb") as checkpoint:
        if hashlib.file_digest(checkpoint, "sha256").hexdigest() != expected_hash:
            raise ValueError(f"Whisper {model_name} checkpoint failed its hash check.")
    wav = whisper.load_audio(str(wav_path))
    spans = get_speech_timestamps(
        torch.from_numpy(wav), load_silero_vad(), sampling_rate=SAMPLE_RATE,
        threshold=0.3, min_silence_duration_ms=500, speech_pad_ms=500, min_speech_duration_ms=150,
    )
    clip, mapping = speech_clip(wav, spans)
    model = whisper.load_model(model_name, device=device, download_root=str(model_dir))
    result = model.transcribe(
        clip, language="en", temperature=0.0, condition_on_previous_text=False,
        fp16=device.startswith("cuda"), initial_prompt=HINT, word_timestamps=True,
    )
    groups = source_words(result, mapping)
    model_id = f"whisper_{model_name}_prompt2_vadd"
    events = [event.to_dict() for group in groups
              for event in detect_timed_commands(group, phrases, model=model_id)]
    reference_events = [event.to_dict() for group in groups
                        for event in detect_reference_commands(group, model=model_id)]
    return {"text": result["text"], "events": events, "reference_events": reference_events}


def main():
    import yaml

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--commands", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--model", choices=AUDIO_CHECKPOINTS, default="turbo")
    args = parser.parse_args()
    phrases = yaml.safe_load(args.commands.read_text(encoding="utf-8"))
    result = transcribe(args.audio, args.model_dir, args.device, phrases, args.model)
    args.output.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()
