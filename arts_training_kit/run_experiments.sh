#!/usr/bin/env bash
# ARTS v1 experiment matrix. Run ONE line at a time on an allocated GPU (they are long jobs).
# Usage: export ARTS_DATA=/path/where/zips/were/extracted ; export DEVICE=0 ; then copy a line.
# All runs: same splits (shared split_manifest.csv), seed 42, selection on validation only.
set -euo pipefail
: "${ARTS_DATA:?set ARTS_DATA}"; DEVICE="${DEVICE:-0}"
cd "$ARTS_DATA/arts_training_kit"
OD="$ARTS_DATA/object_detection/data.yaml"
AR="$ARTS_DATA/action_recognition"

case "${1:-help}" in
  yolov8n)  python object/train_ultralytics.py --data "$OD" --model yolov8n.pt --name yolov8n_arts_v1 --device "$DEVICE" ;;
  yolov8s)  python object/train_ultralytics.py --data "$OD" --model yolov8s.pt --name yolov8s_arts_v1 --device "$DEVICE" ;;
  yolov8m)  python object/train_ultralytics.py --data "$OD" --model yolov8m.pt --name yolov8m_arts_v1 --device "$DEVICE" ;;
  yolov8x)  python object/train_ultralytics.py --data "$OD" --model yolov8x.pt --name yolov8x_arts_v1 --device "$DEVICE" --batch 8 ;;
  rtdetr)   python object/train_ultralytics.py --data "$OD" --model rtdetr-l.pt --name rtdetr_l_arts_v1 --device "$DEVICE" --batch 8 ;;
  frcnn)    python object/train_faster_rcnn.py --coco-dir "$ARTS_DATA/coco_detection/annotations" --image-root "$ARTS_DATA/object_detection" --device cuda ;;
  feat_resnet)  python action/extract_features.py --data-root "$AR" --backbone resnet50 --device cuda ;;
  spot_resnet)  python action/train_action_spotting.py --data-root "$AR" --features resnet50 --device cuda ;;
  # Shared-backbone variant: needs a checkpoint trained on THIS package (frozen class order), e.g. yolov8s best.pt
  feat_yolo)    python action/extract_features.py --data-root "$AR" --backbone yolo --yolo-weights "${YOLO_WEIGHTS:?}" --with-detections --device cuda ;;
  spot_yolo)    python action/train_action_spotting.py --data-root "$AR" --features "yolo_$(basename "${YOLO_WEIGHTS%.pt}")" "yolo_$(basename "${YOLO_WEIGHTS%.pt}")_detections" --device cuda ;;
  clips)        python action/train_action_clips.py --data-root "$AR" --frames 16 --span-s 2.0 --pos-weight --balanced-sampler --device cuda ;;
  *) echo "usage: $0 {yolov8n|yolov8s|yolov8m|yolov8x|rtdetr|frcnn|feat_resnet|spot_resnet|feat_yolo|spot_yolo|clips}" ;;
esac
