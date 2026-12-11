"""Build a development timeline from one video with the existing trained models."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import numpy as np
import torch

from annotation.arts_ready.probe_media import SCALE, parse_showinfo
from arts_training_kit.action.extract_features import YoloBackbone, sha256
from arts_training_kit.action.train_action_spotting import SpotNet, frame_grid, infer
from arts_training_kit.common.arts_labels import ACTION_CLASSES, OBJECT_CLASSES
from pipeline.review_models import ACTION_PROFILES, AUDIO_CHECKPOINTS
from schemas.event import Event

CANDIDATE_FLOOR = 0.05  # Existing export floor, pending validation for operational use.


def make_proxy(ffmpeg, video, proxy):
    run = subprocess.run([
        ffmpeg, "-nostdin", "-hide_banner", "-copyts", "-i", str(video), "-map", "0:v:0",
        "-an", "-sn", "-dn", "-vf", "showinfo=checksum=0," + SCALE,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0", "-g", "16",
        "-keyint_min", "16", "-sc_threshold", "0", "-pix_fmt", "yuv420p",
        "-fps_mode", "passthrough", "-movflags", "+faststart", "-threads", "2", str(proxy),
    ], capture_output=True, text=True, check=True)
    frames = parse_showinfo(run.stderr)
    pts = np.array([frame[1] for frame in frames])
    if len(pts) < 2 or np.any(np.diff(pts) <= 0) or [f[0] for f in frames] != list(range(len(pts))):
        raise ValueError("Video must have at least two frames with sequential, increasing timestamps.")
    return float(pts[0]), pts - pts[0]


def frame_batches(path):
    capture = cv2.VideoCapture(str(path))
    batch = []
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            batch.append(frame)
            if len(batch) == 4:
                yield batch
                batch = []
        if batch:
            yield batch
    finally:
        capture.release()


def write_boxes(detector, video, timestamps, path, device, checkpoint_hash):
    index = 0
    with path.open("w", encoding="utf-8") as output:
        for batch in frame_batches(video):
            results = detector.yolo.predict(batch, device=device, imgsz=640, conf=CANDIDATE_FLOOR, verbose=False)
            for result in results:
                if index >= len(timestamps):
                    raise ValueError("Detector and proxy frame counts differ.")
                boxes = result.boxes
                detections = []
                if boxes is not None:
                    for label, confidence, coords in zip(boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxy.tolist()):
                        detections.append(dict(label=OBJECT_CLASSES[int(label)], confidence=confidence, xyxy=coords))
                height, width = result.orig_shape
                output.write(json.dumps(dict(frame=index, time_s=float(timestamps[index]), width=width,
                                             height=height, checkpoint_sha256=checkpoint_hash,
                                             boxes=detections)) + "\n")
                index += 1
    if index != len(timestamps):
        raise ValueError("Detector and proxy frame counts differ.")


def spot_actions(detector, proxy, timestamps, checkpoint_path, feature_names, device):
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    if tuple(checkpoint["features"]) != feature_names:
        raise ValueError(f"Action checkpoint does not match the configured features: {feature_names}.")
    batches = []
    for batch in frame_batches(proxy):
        frames = [cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame in batch]
        batches.append(np.concatenate((detector(frames), detector.detections(frames)), axis=1))
    if sum(len(batch) for batch in batches) != len(timestamps):
        raise ValueError("Action model features and timestamps do not align.")
    # Reproduce training's float16 feature storage before converting back to float32.
    features = np.concatenate(batches).astype(np.float16).astype(np.float32)
    if checkpoint["d_in"] != features.shape[1]:
        raise ValueError("Extracted feature dimensions do not match the action checkpoint.")
    model = SpotNet(checkpoint["d_in"], checkpoint["hidden"]).to(device)
    model.load_state_dict(checkpoint["model"])
    grid, indices = frame_grid(timestamps, checkpoint["rate"])
    item = dict(video={"video_id": "recording"}, X=features[indices], grid=grid, frame_of_step=indices, ts=timestamps)
    return infer(model, [item], device, checkpoint["mean"], checkpoint["std"], CANDIDATE_FLOOR, 1.0)


def audio_events(ffmpeg, video, wav, origin, duration, python, model_dir, device, commands, model):
    run = subprocess.run([
        ffmpeg, "-nostdin", "-v", "error", "-copyts", "-i", str(video), "-map", "0:a:0",
        "-af", f"asetpts=PTS-({origin})/TB,aresample=async=1:first_pts=0", "-t", str(duration),
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav),
    ], capture_output=True, text=True)
    if run.returncode:
        message = "No audio track was available." if "matches no streams" in run.stderr else "Audio extraction failed."
        return [], message
    if not python.is_file():
        return [], "Ada's Whisper and Silero audio environment is unavailable."
    if not (model_dir / AUDIO_CHECKPOINTS[model]).is_file():
        return [], f"Ada's Whisper {model} checkpoint is unavailable."
    output = wav.with_name("transcription.json")
    run = subprocess.run([
        str(python), "-m", "audio.asr.whisper_vadd", "--audio", str(wav), "--model-dir", str(model_dir),
        "--commands", str(commands), "--output", str(output), "--device", device, "--model", model,
    ])
    if run.returncode:
        return [], "Whisper transcription failed. Check the Ada job log."
    events = json.loads(output.read_text(encoding="utf-8"))["events"]
    return [Event.from_dict(event) for event in events], "complete"


def write_stage(output, stage):
    temporary = output / "stage.tmp"
    temporary.write_text(stage, encoding="utf-8")
    temporary.replace(output / "stage.txt")


def write_reference_audio(output, recording_id, duration, audio_status, charging_model):
    wav = output / "audio.wav"
    events = []
    charging_status = "unavailable"
    if audio_status == "complete":
        transcript = json.loads((output / "transcription.json").read_text(encoding="utf-8"))
        events.extend(transcript["reference_events"])
    if charging_model is not None and wav.is_file():
        from audio.charging_sound.predict import ChargingClassifier

        try:
            sounds = ChargingClassifier(charging_model).detect(wav)
            events.extend(event.to_dict() for event in sounds)
            charging_status = "complete"
        except Exception as error:
            # The optional classifier should never discard otherwise complete model results.
            print(f"Charging-sound classification failed: {error}", file=sys.stderr)
            charging_status = "failed"
    (output / "reference_audio_events.json").write_text(json.dumps({
        "session_id": recording_id, "timebase": "seconds_from_session_start",
        "events": [event for event in events if event["end"] <= duration],
        "charging_status": charging_status,
    }), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--detector", type=Path, required=True)
    parser.add_argument("--spotter", type=Path, required=True)
    parser.add_argument("--action-profile", choices=ACTION_PROFILES, default="spot_yolov8m")
    parser.add_argument("--action-backbone", type=Path)
    parser.add_argument("--audio-model", choices=AUDIO_CHECKPOINTS, default="turbo")
    parser.add_argument("--audio-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--whisper-model-dir", type=Path, default=Path.home() / ".cache/whisper")
    parser.add_argument("--commands", type=Path, required=True)
    parser.add_argument("--charging-model", type=Path, help="Trusted trained charging-sound classifier")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--ffmpeg", default=shutil.which("ffmpeg"))
    args = parser.parse_args()
    backbone_path = args.action_backbone or args.detector
    _, feature_names = ACTION_PROFILES[args.action_profile]
    if not args.ffmpeg:
        parser.error("FFmpeg is required. Set --ffmpeg to its executable.")
    if args.device.startswith("cuda") and not torch.cuda.is_available():
        parser.error("The selected CUDA GPU is unavailable.")
    args.output.mkdir(parents=True, exist_ok=True)
    write_stage(args.output, "preparing")
    if "YOLO_CONFIG_DIR" not in os.environ:
        config_dir = args.output.resolve() / "ultralytics"
        config_dir.mkdir(exist_ok=True)
        os.environ["YOLO_CONFIG_DIR"] = str(config_dir)
    proxy = args.output / "proxy.mp4"
    origin, timestamps = make_proxy(args.ffmpeg, args.video, proxy)
    duration = float(timestamps[-1] + np.median(np.diff(timestamps)))
    write_stage(args.output, "detecting")
    detector = YoloBackbone(args.detector, args.device)
    detector_hash = sha256(args.detector)
    write_boxes(detector, args.video, timestamps, args.output / "boxes.jsonl", args.device, detector_hash)
    write_stage(args.output, "spotting")
    if backbone_path != args.detector:
        del detector
        detector = YoloBackbone(backbone_path, args.device)
    predictions = spot_actions(detector, proxy, timestamps, args.spotter, feature_names, args.device)
    spotter_hash = sha256(args.spotter)
    events = []
    for prediction in predictions:
        label = ACTION_CLASSES[prediction["action_id"]]
        # Keep the ambiguous placement tag as a candidate until the mapping is confirmed.
        if label == "first_paddle_firmly_on_the_chest":
            continue
        time = prediction["time_s"]
        events.append(Event(label, time, time, "video", prediction["score"], metadata={
            "confidence_kind": "uncalibrated_spotting_candidate", "frame_index": prediction["frame_index"],
            "model": args.action_profile, "original_label": label, "checkpoint_sha256": spotter_hash,
        }))
    del detector
    if args.device.startswith("cuda"):
        torch.cuda.empty_cache()
    write_stage(args.output, "transcribing")
    audio, audio_status = audio_events(args.ffmpeg, args.video, args.output / "audio.wav", origin, duration,
                                       args.audio_python, args.whisper_model_dir, args.device, args.commands,
                                       args.audio_model)
    audio_span = []
    if audio_status == "complete":
        with wave.open(str(args.output / "audio.wav"), "rb") as decoded_audio:
            audio_span = [[0.0, min(duration, decoded_audio.getnframes() / decoded_audio.getframerate())]]
    write_stage(args.output, "timeline")
    header = dict(recording_id=args.video.resolve().parent.name, duration_seconds=duration,
                  analyses_run={"video": True, "audio": audio_status == "complete"},
                  coverage={"modality:video": "unknown", "modality:audio": "unknown"})
    write_reference_audio(args.output, header["recording_id"], duration, audio_status, args.charging_model)
    (args.output / "timeline.json").write_text(json.dumps({
        "header": header, "events": [event.to_dict() for event in events + audio],
    }), encoding="utf-8")
    (args.output / "model_status.json").write_text(json.dumps({
        "audio": audio_status,
        "audio_analyzed_ranges_s": audio_span,
        "object_candidate_floor": CANDIDATE_FLOOR,
        "models": {
            "detector": args.detector.parent.parent.name.removesuffix("_arts_v1"),
            "action": args.action_profile,
            "action_backbone": backbone_path.parent.parent.name.removesuffix("_arts_v1"),
            "audio": args.audio_model,
        },
        "evidence": {"video_candidates": len(events), "audio_candidates": len(audio)},
        "checkpoints": {
            "detector_sha256": detector_hash,
            "action_backbone_sha256": detector_hash if backbone_path == args.detector else sha256(backbone_path),
            "spotter_sha256": spotter_hash,
            "audio_file": AUDIO_CHECKPOINTS[args.audio_model] if audio_status == "complete" else None,
        },
    }), encoding="utf-8")
    (args.output / "action_candidates.json").write_text(json.dumps({
        "checkpoint_sha256": spotter_hash, "candidate_floor": CANDIDATE_FLOOR, "predictions": predictions,
    }), encoding="utf-8")


if __name__ == "__main__":
    main()
