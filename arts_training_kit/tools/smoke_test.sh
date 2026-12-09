#!/usr/bin/env bash
# Tiny end-to-end smoke test of every ARTS trainer (minutes, not a real training run).
# Usage: bash arts_training_kit/tools/smoke_test.sh "$ARTS_DATA" [cpu|0]
set -euo pipefail
ROOT="$(cd "${1:?ARTS data root}" && pwd)"
DEV="${2:-cpu}"
KIT="$ROOT/arts_training_kit"
WORK="$ROOT/smoke_runs"
mkdir -p "$WORK"
cd "$KIT"
PYDEV=$([ "$DEV" = "cpu" ] && echo cpu || echo cuda)

# Small YOLO subset (64 train / 32 val images) so validation stays quick.
OD="$ROOT/object_detection"
ls "$OD/images/train" | sed -n "1,64p" | sed 's#^#./images/train/#' > "$OD/smoke_train.txt"
ls "$OD/images/val"   | sed -n "1,32p" | sed 's#^#./images/val/#'   > "$OD/smoke_val.txt"
python - "$OD" <<'EOF'
import sys, yaml, pathlib
od = pathlib.Path(sys.argv[1]); d = yaml.safe_load(open(od / "data.yaml"))
d.update(train="smoke_train.txt", val="smoke_val.txt"); d.pop("test", None)
yaml.safe_dump(d, open(od / "smoke_data.yaml", "w"), sort_keys=False)
EOF
python object/train_ultralytics.py --data "$OD/smoke_data.yaml" --model yolov8n.pt --epochs 1 --batch 8 --imgsz 320 \
  --workers 0 --device "$DEV" --allow-cpu --project "$WORK/object" --name yolov8n_smoke
python object/train_ultralytics.py --data "$OD/smoke_data.yaml" --model rtdetr-l.yaml --epochs 1 --batch 4 --imgsz 320 \
  --workers 0 --device "$DEV" --allow-cpu --project "$WORK/object" --name rtdetr_smoke
python object/train_faster_rcnn.py --coco-dir "$ROOT/coco_detection/annotations" --image-root "$OD" --no-pretrained \
  --limit 8 --epochs 1 --max-steps 2 --batch 2 --workers 0 --device "$PYDEV" --out "$WORK/object/frcnn_smoke"
AR="$ROOT/action_recognition"
python action/train_action_clips.py --data-root "$AR" --no-pretrained --limit 16 --frames 8 --span-s 1.0 --epochs 1 \
  --max-steps 2 --batch 4 --workers 0 --device "$PYDEV" --out "$WORK/action/clips_smoke"
python action/extract_features.py --data-root "$AR" --backbone resnet18 --no-pretrained --limit-videos 3 \
  --device "$PYDEV" --name resnet18_smoke
python action/train_action_spotting.py --data-root "$AR" --features resnet18_smoke --limit-videos 3 --epochs 2 \
  --device "$PYDEV" --out "$WORK/action/spotting_smoke"
python action/train_action_spotting.py --data-root "$AR" --features resnet18_smoke --limit-videos 3 --predict val \
  --checkpoint "$WORK/action/spotting_smoke/best.pt" --write-observations --device "$PYDEV" --out "$WORK/action/spotting_smoke"
BEST="$WORK/object/yolov8n_smoke/weights/best.pt"
python action/extract_features.py --data-root "$AR" --backbone yolo --yolo-weights "$BEST" --with-detections \
  --limit-videos 2 --splits val --device "$PYDEV" --name yolo_smoke
rm -rf "$AR/features/resnet18_smoke" "$AR/features/yolo_smoke" "$AR/features/yolo_smoke_detections" \
  "$OD/smoke_train.txt" "$OD/smoke_val.txt" "$OD/smoke_data.yaml"
echo "SMOKE TEST PASSED"
