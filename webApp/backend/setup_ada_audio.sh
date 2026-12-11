#!/usr/bin/env bash
# One-time installation under the ARTS account's approved project directory.
set -euo pipefail
umask 077

project=/scratch1/e21-fyp-arts/e21031
audio_env="$project/envs/whisper_vadd"
models="$project/models/whisper"
cache="$project/arts_audio_setup/cache"
mkdir -p "$cache/pip" "$cache/tmp" "$cache/tiktoken" "$models"
export PIP_CACHE_DIR="$cache/pip" TMPDIR="$cache/tmp" TIKTOKEN_CACHE_DIR="$cache/tiktoken"
exec 9>"$cache/setup.lock"
flock -n 9

if [ ! -x "$audio_env/bin/python" ]; then
    "$project/envs/yolov8/bin/python" -m venv "$audio_env"
fi
python="$audio_env/bin/python"
"$python" -m pip install --disable-pip-version-check torch==2.7.1 torchaudio==2.7.1 \
    --index-url https://download.pytorch.org/whl/cu126
"$python" -m pip install --disable-pip-version-check openai-whisper silero-vad PyYAML

checkpoint=large-v3-turbo.pt
checksum=aff26ae408abcba5fbf8813c21e62b0941638c5f6eebfb145be0c9839262a19a
if [ ! -f "$models/$checkpoint" ]; then
    candidate=$(mktemp "$models/download.XXXXXX")
    trap 'rm -f "$candidate"' EXIT
    curl --fail --location --silent --show-error \
        "https://openaipublic.azureedge.net/main/whisper/models/$checksum/$checkpoint" -o "$candidate"
    printf '%s  %s\n' "$checksum" "$candidate" | sha256sum --check
    mv -n "$candidate" "$models/$checkpoint"
fi
printf '%s  %s\n' "$checksum" "$models/$checkpoint" | sha256sum --check
"$python" -c 'import torch, whisper; from silero_vad import load_silero_vad; load_silero_vad(); print(torch.__version__)'
