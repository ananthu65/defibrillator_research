# Unified object + action model — design and implementation gap

Status: **NOT IMPLEMENTED as an end-to-end model.** The datasets and manifests needed for it
exist (`unified_multitask/`). A two-stage, shared-backbone variant is runnable (below).

## Why not "just YOLO"

A YOLOv8 `detect` model scores one image at a time. The eight ARTS actions are defined by change
over time (taken -> placed -> pressed -> removed) and are annotated as single-frame events.
A detector cannot learn them without a temporal component, and adding them as extra box classes would
be wrong: tags have no geometry.

## Target architecture (Option A)

```
frames t-k..t+k ──► shared YOLOv8 backbone+neck (per frame)
                         │                     │
                  detection head          global/ROI pooling of P3-P5 per frame
                  (7 classes, per frame)        │  + detection evidence (paddles vs zones, screen/shock)
                         │                temporal module (dilated TCN / BiGRU / small transformer)
                         │                     │
                  box losses (Ultralytics)   8 sigmoid curves (multi-label), masked BCE on Gaussian targets
                         └───────── joint inference ──► arts-observations-v1.0 (detections + action events)
```

- Losses: `L = L_det (v8 box/cls/DFL on frames with boxes) + λ · L_act (masked BCE on spotting targets)`.
  Frames without box labels contribute only to `L_act`; sequences without events still give inferred negatives
  under the dataset mask policy.
- Batching: clips of T frames (e.g. 16 frames over 2 s) where some frames have YOLO labels
  (`frame_links.csv` gives, per labelled frame, its clip ids and signed distance to every event).
- Staging: (1) train the detector (done for v1: YOLOv8n/s/m/x); (2) freeze backbone, train temporal head
  (**implemented**: `extract_features.py --backbone yolo --with-detections` + `train_action_spotting.py`);
  (3) unfreeze neck with a small λ and low LR for joint fine-tuning (**not implemented**).

## Implementation gap for stage 3

1. A video sampler that yields T-frame clips with per-frame YOLO targets (variable count of labelled frames).
2. A wrapper around `ultralytics.nn.tasks.DetectionModel` that returns intermediate feature maps and the
   detection loss in one forward pass (Ultralytics' trainer assumes single images; a custom loop is needed).
3. Mixed-precision memory budgeting: T=16 frames at 640 px with v8m on a 48 GB RTX 6000 Ada is feasible at
   batch 2-4 clips; v8x likely needs gradient checkpointing.
4. Evaluation that reports detection mAP (frames) and spotting AP (tolerances) separately, against the same
   frozen splits, and compares with the two-model baseline (Option B).

## Option B (baseline, keep)

Separate YOLO detector + temporal action model, merged into one `arts-observations-v1.0` document per stream.
Any unified model must beat this baseline on the same validation split before it is preferred.
