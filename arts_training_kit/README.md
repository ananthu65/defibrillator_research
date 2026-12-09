# ARTS training kit v1

Training, verification and output-contract code for the ARTS defibrillation video models.
Linux-ready; every path is relative or passed on the command line.

```
arts_training_kit/
  requirements.txt            pinned versions (see header for CUDA install)
  yolov8n.pt                  COCO-pretrained YOLOv8n (same file as dataset v1); s/m/x/RT-DETR weights are
                              fetched by Ultralytics on first use, or copy them here if the server is offline
  configs/experiments.yaml    the planned experiment matrix with fixed seeds/splits
  run_experiments.sh          the exact commands, one experiment per line (edit DEVICE/paths)
  object/train_ultralytics.py YOLOv8n/s/m/x and RT-DETR (Ultralytics)
  object/train_faster_rcnn.py Faster R-CNN R50-FPN v2 (torchvision) on the COCO export
  action/extract_features.py  per-frame features (ResNet or the YOLO backbone, + optional detection evidence)
  action/train_action_spotting.py  PRIMARY action baseline: temporal event spotting (timestamps)
  action/train_action_clips.py     secondary baseline: R(2+1)D-18 multi-label clip classifier
  common/observations.py      writer for arts-observations-v1.0 (predictions vs human annotations kept distinct)
  tools/verify_extracted.py   dataset/package verification (run after extraction)
  tools/smoke_test.sh         tiny end-to-end CPU/GPU smoke test of every trainer
  UNIFIED_MODEL_PLAN.md       unified detector+action design; what is and is not implemented
```

## Setup on the Ada server

```bash
cd "$ARTS_DATA"                       # folder where all ARTS_*_v1.zip were extracted
python3 -m venv .venv && source .venv/bin/activate
pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu126
pip install -r arts_training_kit/requirements.txt
python arts_training_kit/tools/verify_extracted.py --root "$ARTS_DATA" --deep
bash arts_training_kit/tools/smoke_test.sh "$ARTS_DATA"
```

## Model readiness (as delivered)

| Family | Status | Notes |
|---|---|---|
| YOLOv8n/s/m/x | READY_TO_TRAIN | Same data.yaml/split/seed for all four. Old v1 YOLOv8n uses another class order. |
| RT-DETR (Ultralytics) | READY_WITH_WARNINGS | Smoke-tested from a random-init YAML only; pretrained `rtdetr-l.pt` is fetched on the server. |
| Faster R-CNN (torchvision) | READY_WITH_WARNINGS | Smoke-tested with random init; COCO-pretrained weights download on first use. |
| Action spotting | READY_WITH_WARNINGS | Small data (≈50 recording sets/class in train); expect wide confidence intervals. |
| Action clip classifier | READY_WITH_WARNINGS | Kinetics weights download on first use; event-centred clips favour recall over timing. |
| Unified multi-task | NOT IMPLEMENTED (data package) | Two-stage frozen-backbone variant runnable; joint training not built. |

## Rules that keep the comparison valid

- Never tune on `test`. All trainers select on `val`; `--final-test` / `--predict test` is for the frozen final model.
- Keep the same split files for every model (they are shared by every package).
- Report object and action metrics separately; do not turn model outputs into clinical pass/fail here.
