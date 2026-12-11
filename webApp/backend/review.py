"""Send one recording to Ada and render its returned timeline locally."""

import asyncio
from dataclasses import dataclass, field
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
from time import monotonic
from uuid import uuid4
from zipfile import ZipFile

import asyncssh
from fastapi import HTTPException, Request
from starlette.requests import ClientDisconnect

from pipeline.review_models import ACTION_PROFILES, AUDIO_CHECKPOINTS, VIDEO_DETECTORS
from pipeline.review_evidence import prepare_review_evidence
from pipeline.run import assess_timeline
from rules.render import report as rule_report

ROOT = Path(__file__).resolve().parents[2]
LOCAL_REVIEWS = ROOT / "data/outputs/ada-reviews"
ADA_ROOT = "/scratch1/e21-fyp-arts/e21031"
ADA_PYTHON = f"{ADA_ROOT}/envs/yolov8/bin/python"
ADA_AUDIO_PYTHON = f"{ADA_ROOT}/envs/whisper_vadd/bin/python"
ADA_WHISPER_MODELS = f"{ADA_ROOT}/models/whisper"
ADA_ACTION = f"{ADA_ROOT}/datasets/ARTS_v1/action_recognition"
WORKER_FILES = (
    "pipeline/video_review.py", "pipeline/review_models.py",
    "annotation/arts_ready/probe_media.py", "annotation/arts_ready/common.py",
    "arts_training_kit/action/arts_action_data.py", "arts_training_kit/action/extract_features.py",
    "arts_training_kit/action/train_action_spotting.py", "arts_training_kit/action/metrics.py",
    "arts_training_kit/common/arts_labels.py", "arts_training_kit/common/observations.py",
    "audio/asr/whisper_vadd.py", "audio/commands/detect.py", "schemas/event.py", "schemas/transcript.py",
    "audio/charging_sound/predict.py", "audio/charging_sound/features.py",
    "configs/video_review_audio.yaml",
)
ANALYSIS_STAGES = {
    "preparing": "Preparing the video on Ada.",
    "detecting": "Running object detection on Ada.",
    "spotting": "Running action recognition on Ada.",
    "transcribing": "Running Whisper audio analysis on Ada.",
    "timeline": "Assembling the evidence timeline on Ada.",
}
COLLECTING_REPORT = "Retrieving evidence and building the rules report."


def detector_path(model):
    return f"{ADA_ROOT}/datasets/ARTS_v1/arts_training_kit/runs/object/{model}_arts_v1/weights/best.pt"


def action_path(model):
    return f"{ADA_ROOT}/runs/arts_v1/{model}/best.pt"


def readable(path):
    return shlex.join(["test", "-r", path])


def model_checks():
    return {
        "detector": {name: (label, [readable(detector_path(name))])
                     for name, label in VIDEO_DETECTORS.items()},
        "action": {name: (f"{name} ({VIDEO_DETECTORS[backbone]} features)",
                          [readable(action_path(name)), readable(detector_path(backbone))])
                   for name, (backbone, _) in ACTION_PROFILES.items()},
        "audio": {name: (f"Whisper {name} + prompt2 / Silero vadD",
                         [shlex.join(["test", "-x", ADA_AUDIO_PYTHON]),
                          readable(f"{ADA_WHISPER_MODELS}/{filename}")])
                  for name, filename in AUDIO_CHECKPOINTS.items()},
    }


async def review_models(request: Request):
    session = request.app.state.ada_session
    checks = model_checks()
    available = set()
    if session.connected:
        command = "\n".join(
            f"if {' && '.join(tests)}; then printf '%s\\n' {shlex.quote(f'{group}:{name}')}; fi"
            for group, options in checks.items() for name, (_, tests) in options.items()
        )
        try:
            result = await session.ada.run(command, check=True, timeout=10)
        except (asyncssh.Error, OSError):
            raise HTTPException(502, "Could not check model files on Ada. Reopen Review to retry.") from None
        available = set(result.stdout.splitlines())
    return {"connected": session.connected, "options": {
        group: [{"value": name, "label": label, "available": f"{group}:{name}" in available}
                for name, (label, _) in options.items()]
        for group, options in checks.items()
    }}


async def inspect_ada(request: Request):
    session = request.app.state.ada_session
    if not session.connected:
        raise HTTPException(409, "Connect to Ada from the app first.")
    connection = session.ada
    checks = {
        "training_python": f"test -x {shlex.quote(ADA_PYTHON)}",
        "yolov8m_checkpoint": readable(detector_path("yolov8m")),
        "spotter_checkpoint": readable(action_path("spot_yolov8m")),
        "spotter_features": f"test -d {shlex.quote(ADA_ACTION + '/features/yolo_v8m')}",
        "spotter_detection_features": f"test -d {shlex.quote(ADA_ACTION + '/features/yolo_v8m_detections')}",
        "audio_python": f"test -x {shlex.quote(ADA_AUDIO_PYTHON)}",
        "whisper_checkpoint": f"test -r {shlex.quote(ADA_WHISPER_MODELS + '/large-v3-turbo.pt')}",
        "whisper_package": shlex.join([
            ADA_AUDIO_PYTHON, "-c", "import importlib.util; raise SystemExit(importlib.util.find_spec('whisper') is None)",
        ]),
        "silero_vad_package": shlex.join([
            ADA_AUDIO_PYTHON, "-c", "import importlib.util; raise SystemExit(importlib.util.find_spec('silero_vad') is None)",
        ]),
        "ffmpeg": "command -v ffmpeg >/dev/null",
    }
    gpu_query = "nvidia-smi --query-gpu=index,name,memory.free,memory.total --format=csv,noheader"
    try:
        results = await asyncio.gather(*(connection.run(command, timeout=15) for command in checks.values()),
                                       connection.run(gpu_query, timeout=15))
    except (asyncssh.Error, OSError):
        raise HTTPException(502, "Ada inspection could not finish. Check the connection and retry.") from None
    return {
        "available": {name: result.exit_status == 0 for name, result in zip(checks, results[:-1])},
        "gpus": results[-1].stdout.splitlines() if results[-1].exit_status == 0 else [],
    }


def worker_bundle():
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for filename in WORKER_FILES:
            archive.write(ROOT / filename, filename)
    return buffer.getvalue()


def launch_detached(folder, script):
    finish = f"bash -c {shlex.quote(script)}; rc=$?; printf '%s\\n' \"$rc\" > exit.tmp; mv exit.tmp exit.status"
    return (f"umask 077; cd {shlex.quote(folder)} && touch started && "
            f"(nohup bash -c {shlex.quote(finish)} </dev/null >run.log 2>&1 &)")


async def audio_setup_status(request: Request):
    folder = request.app.state.audio_setup_folder
    if not folder:
        return {"phase": "idle"}
    session = request.app.state.ada_session
    if not session.connected:
        raise HTTPException(409, "Reconnect to Ada to check the audio installation.")
    try:
        result = await session.ada.run(f"cat {shlex.quote(folder + '/exit.status')}", timeout=10)
    except (asyncssh.Error, OSError):
        raise HTTPException(502, "Ada did not return the audio setup status.") from None
    phase = "running"
    if result.exit_status == 0:
        phase = "done" if result.stdout.strip() == "0" else "failed"
    return {"phase": phase, "log": f"{folder}/run.log"}


async def start_audio_setup(request: Request):
    state = request.app.state
    session = state.ada_session
    async with session.lock:
        if not session.connected:
            raise HTTPException(409, "Connect to Ada first.")
        current = await audio_setup_status(request)
        if current["phase"] == "running":
            return current
        folder = f"{ADA_ROOT}/arts_audio_setup/{uuid4().hex}"
        try:
            await session.ada.run(f"umask 077; mkdir -p {shlex.quote(folder)}", check=True, timeout=15)
            async with session.ada.start_sftp_client() as sftp:
                setup_script = (ROOT / "webApp/backend/setup_ada_audio.sh").read_text(encoding="utf-8")
                async with sftp.open(f"{folder}/setup.sh", "wb") as remote_script:
                    await remote_script.write(setup_script.encode("utf-8"))
            await session.ada.run(launch_detached(folder, "bash setup.sh"), check=True, timeout=15)
        except (asyncssh.Error, OSError):
            raise HTTPException(502, "Could not launch Ada's audio setup.") from None
        state.audio_setup_folder = folder
        return {"phase": "running", "log": f"{folder}/run.log"}


def worker_command(folder, models):
    python = shlex.quote(ADA_PYTHON)
    charging_model = os.environ.get("ARTS_ADA_CHARGING_MODEL")
    inference = shlex.join([
        ADA_PYTHON, "-m", "pipeline.video_review", "--video", "../input.video", "--output", "../results",
        "--detector", detector_path(models["detector"]), "--spotter", action_path(models["action"]),
        "--action-profile", models["action"], "--action-backbone", detector_path(models["action_backbone"]),
        "--commands", "configs/video_review_audio.yaml", "--audio-python", ADA_AUDIO_PYTHON,
        "--whisper-model-dir", ADA_WHISPER_MODELS, "--audio-model", models["audio"],
        *(["--charging-model", charging_model] if charging_model else []),
    ])
    script = (
        "set -euo pipefail\n"
        "gpu=$(nvidia-smi --query-gpu=index,memory.free --format=csv,noheader,nounits | "
        "awk -F, '$2+0>free {free=$2+0; id=$1} END {print id}')\n"
        'test -n "$gpu"\n'
        f"{python} -m zipfile -e worker.zip code\n"
        "cd code\n"
        f"export TIKTOKEN_CACHE_DIR={shlex.quote(ADA_ROOT + '/arts_audio_setup/cache/tiktoken')}\n"
        f'CUDA_VISIBLE_DEVICES="$gpu" {inference}\n'
    )
    return launch_detached(folder, script)


@dataclass
class ReviewJob:
    id: str = field(default_factory=lambda: uuid4().hex)
    phase: str = "uploading"
    message: str = "Sending the video to Ada."
    document: dict | None = None
    audio: str | None = None
    models: dict = field(default_factory=dict)
    evidence: dict | None = None
    collecting: asyncio.Lock = field(default_factory=asyncio.Lock)
    started_at: float = field(default_factory=monotonic)
    finished_at: float | None = None
    transfer_started_at: float | None = None
    total_bytes: int | None = None
    sent_bytes: int = 0

    @property
    def folder(self):
        return f"{ADA_ROOT}/arts_review/{self.id}"

    def status(self):
        now = monotonic()
        transfer = None
        if self.phase == "uploading" and self.transfer_started_at is not None:
            transfer = dict(sent_bytes=self.sent_bytes, total_bytes=self.total_bytes,
                            elapsed_seconds=now - self.transfer_started_at)
        return dict(id=self.id, phase=self.phase, message=self.message, report=self.document, audio=self.audio,
                    models=self.models, evidence=self.evidence,
                    elapsed_seconds=(self.finished_at or now) - self.started_at, transfer=transfer)

    def finish(self, phase, message):
        self.phase, self.message = phase, message
        self.finished_at = monotonic()

    async def start(self, connection, request: Request):
        preflight = " && ".join([
            "command -v ffmpeg >/dev/null", "command -v nvidia-smi >/dev/null",
            f"test -x {shlex.quote(ADA_PYTHON)}",
        ])
        if (await connection.run(preflight, timeout=20)).exit_status != 0:
            raise HTTPException(503, "Ada needs FFmpeg, the CUDA tools and the training environment.")
        for group, options in model_checks().items():
            label, tests = options[self.models[group]]
            if (await connection.run(" && ".join(tests), timeout=10)).exit_status != 0:
                raise HTTPException(503, f"{label} is unavailable in the configured Ada folders.")
        await connection.run(f"umask 077; mkdir -p {shlex.quote(self.folder)}", check=True, timeout=20)
        async with connection.start_sftp_client() as sftp:
            async with sftp.open(f"{self.folder}/worker.zip", "wb") as worker:
                await worker.write(worker_bundle())
            async with sftp.open(f"{self.folder}/input.video", "wb") as video:
                self.transfer_started_at = monotonic()
                async for chunk in request.stream():
                    if chunk:
                        await video.write(chunk)
                        self.sent_bytes += len(chunk)
        if not self.sent_bytes:
            raise HTTPException(400, "Select a video with content.")
        try:
            await connection.run(worker_command(self.folder, self.models), check=True, timeout=20)
        except (asyncssh.ConnectionLost, asyncssh.DisconnectError):
            self.phase = "running"
            raise
        self.phase, self.message = "running", "Ada is running the models."

    async def refresh(self, connection):
        if self.phase != "running" or self.collecting.locked():
            return
        if connection is None:
            self.message = "Reconnect to Ada to retrieve this job."
            return
        try:
            async with self.collecting, connection.start_sftp_client() as sftp:
                if not await sftp.isfile(f"{self.folder}/started"):
                    self.finish("failed", "The Ada job did not start.")
                    return
                if not await sftp.isfile(f"{self.folder}/exit.status"):
                    self.message = "Ada is running the models."
                    try:
                        async with sftp.open(f"{self.folder}/results/stage.txt", "r") as progress:
                            self.message = ANALYSIS_STAGES.get((await progress.read()).strip(), self.message)
                    except asyncssh.SFTPError:
                        pass  # The worker may not have opened its results folder yet.
                    return
                async with sftp.open(f"{self.folder}/exit.status", "r") as completion:
                    code = (await completion.read()).strip()
                if code != "0":
                    self.finish("failed", f"The Ada run failed. See {self.folder}/run.log.")
                    return
                if self.message != COLLECTING_REPORT:
                    self.message = COLLECTING_REPORT
                    return
                local = LOCAL_REVIEWS / self.id
                local.mkdir(parents=True, exist_ok=True)
                for name in ("timeline.json", "boxes.jsonl", "action_candidates.json", "model_status.json"):
                    await sftp.get(f"{self.folder}/results/{name}", local / name)
                reference_audio = f"{self.folder}/results/reference_audio_events.json"
                if await sftp.isfile(reference_audio):
                    await sftp.get(reference_audio, local / "reference_audio_events.json")
                assessment = assess_timeline(local / "timeline.json")
                document = rule_report(assessment)
                metadata = model_results(local)
                try:
                    await asyncio.to_thread(prepare_review_evidence, local)
                    message = "Assessment report ready."
                except (OSError, ValueError, KeyError):
                    message = "Assessment report ready. The video evidence export failed validation."
                (local / "rule_engine_settings.json").write_text(json.dumps({
                    "source": "applied",
                    "confidence_thresholds": {
                        source: {"value": setting.value, "placeholder": setting.placeholder}
                        for source, setting in assessment.config.engine.confidence_thresholds.items()
                    },
                }), encoding="utf-8")
                pending_report = local / "report.tmp"
                pending_report.write_text(json.dumps(document, indent=2), encoding="utf-8")
                pending_report.replace(local / "report.json")
                self.audio, self.models, self.evidence = metadata["audio"], metadata["models"], metadata["evidence"]
                self.document = document
                self.finish("done", message)
        except (asyncssh.ConnectionLost, asyncssh.DisconnectError):
            self.message = "Reconnect to Ada to retrieve this job."
        except (asyncssh.Error, OSError, ValueError, KeyError) as error:
            self.finish("failed", f"Could not collect the Ada report ({type(error).__name__}).")


async def start_review(request: Request):
    state = request.app.state
    if not state.ada_session.connected:
        raise HTTPException(409, "Connect to Ada before running a video.")
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/octet-stream":
        raise HTTPException(415, "Send a video file from the Review page.")
    if state.review_job and state.review_job.phase in {"uploading", "running"}:
        raise HTTPException(409, "A review is already in progress.")
    models = {}
    for group, options in model_checks().items():
        choice = request.query_params.get(group, next(iter(options)))
        if choice not in options:
            raise HTTPException(400, f"Choose a supported {group} model.")
        models[group] = choice
    models["action_backbone"] = ACTION_PROFILES[models["action"]][0]
    length = request.headers.get("content-length", "")
    job = state.review_job = ReviewJob(models=models, total_bytes=int(length) if length.isdecimal() else None)
    try:
        await job.start(state.ada_session.ada, request)
    except HTTPException as error:
        job.finish("failed", error.detail)
        raise
    except (asyncssh.ConnectionLost, asyncssh.DisconnectError):
        if job.phase == "running":
            job.message = "Reconnect to Ada to check this job."
        else:
            job.finish("failed", "Ada disconnected during the upload. Reconnect and retry.")
    except (asyncssh.Error, OSError, ClientDisconnect):
        job.finish("failed", "The video could not be sent to Ada. Check the connection and retry.")
    return job.status()


def model_results(folder):
    metadata = json.loads((folder / "model_status.json").read_text(encoding="utf-8"))
    if "models" in metadata:
        return metadata
    # The original Ada worker used a fixed set. Its model status only stored the audio outcome.
    timeline = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
    return {**metadata,
            "models": {"detector": "yolov8m", "action": "spot_yolov8m", "action_backbone": "yolov8m", "audio": "turbo"},
            "evidence": {f"{source}_candidates": sum(event["source"] == source for event in timeline["events"])
                         for source in ("video", "audio")}}


def latest_saved_review():
    for path in sorted(LOCAL_REVIEWS.glob("*/report.json"), key=lambda file: file.stat().st_mtime_ns, reverse=True):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            metadata = model_results(path.parent)
        except (OSError, ValueError, KeyError):
            continue
        return {"id": path.parent.name, "phase": "done", "message": "Saved assessment report ready.",
                "report": report, "audio": metadata["audio"], "models": metadata["models"],
                "evidence": metadata["evidence"]}
    return {"phase": "idle"}


async def review_status(request: Request):
    state = request.app.state
    job = state.review_job
    if job is None:
        return state.saved_review
    await job.refresh(state.ada_session.ada if state.ada_session.connected else None)
    return job.status()
