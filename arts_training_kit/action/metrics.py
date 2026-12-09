"""Metrics for multi-label clips and temporal event spotting."""
from __future__ import annotations

import numpy as np


def masked_average_precision(scores: np.ndarray, targets: np.ndarray, masks: np.ndarray) -> list[float | None]:
    """Per-class AP over entries with mask=1 (None when a class has no positive)."""
    out = []
    for c in range(targets.shape[1]):
        m = masks[:, c] > 0
        y, s = targets[m, c], scores[m, c]
        if y.sum() == 0:
            out.append(None)
            continue
        order = np.argsort(-s)
        y = y[order]
        tp = np.cumsum(y)
        prec = tp / np.arange(1, len(y) + 1)
        out.append(float((prec * y).sum() / y.sum()))
    return out


def spotting_ap(preds: list[dict], gts: list[dict], tolerance_s: float, n_classes: int) -> list[float | None]:
    """Tolerance-based AP per class.

    preds: dicts(video_id, action_id, time_s, score); gts: dicts(video_id, action_id, time_s).
    A prediction is a true positive when an unmatched ground-truth event of the
    same class and video lies within ``tolerance_s``; each GT matches once.
    """
    aps = []
    for c in range(n_classes):
        g = [x for x in gts if x["action_id"] == c]
        if not g:
            aps.append(None)
            continue
        by_vid = {}
        for x in g:
            by_vid.setdefault(x["video_id"], []).append([x["time_s"], False])
        p = sorted((x for x in preds if x["action_id"] == c), key=lambda x: -x["score"])
        tps = []
        for x in p:
            best, bd = None, tolerance_s
            for item in by_vid.get(x["video_id"], []):
                d = abs(item[0] - x["time_s"])
                if not item[1] and d <= bd:
                    best, bd = item, d
            if best is not None:
                best[1] = True
                tps.append(1)
            else:
                tps.append(0)
        if not tps:
            aps.append(0.0)
            continue
        tps = np.array(tps, dtype=np.float64)
        tp = np.cumsum(tps)
        prec = tp / np.arange(1, len(tps) + 1)
        aps.append(float((prec * tps).sum() / len(g)))
    return aps


def mean_defined(values) -> float | None:
    v = [x for x in values if x is not None]
    return float(np.mean(v)) if v else None
