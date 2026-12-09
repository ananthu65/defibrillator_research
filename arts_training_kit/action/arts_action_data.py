"""Data loading for ARTS multi-label action models.

Video decoding uses OpenCV sequential reads (no seeking), so frame index i
is exactly the i-th decoded frame - the same convention as CVAT.
"""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

KINETICS_MEAN = (0.43216, 0.394666, 0.37645)
KINETICS_STD = (0.22803, 0.22145, 0.216989)


def read_frames(path: Path, keep: set[int] | None = None) -> dict[int, np.ndarray]:
    """Decode sequentially; return {frame_index: RGB uint8 array}."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise FileNotFoundError(path)
    out, i = {}, 0
    last = max(keep) if keep else None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if keep is None or i in keep:
            out[i] = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        i += 1
        if last is not None and i > last:
            break
    cap.release()
    return out


def count_frames(path: Path) -> int:
    cap = cv2.VideoCapture(str(path))
    n = 0
    while cap.grab():
        n += 1
    cap.release()
    return n


def load_split(root: Path, split: str) -> dict:
    return json.loads((Path(root) / "annotations" / f"{split}.json").read_text(encoding="utf-8"))


def load_timestamps(root: Path, rel: str) -> np.ndarray:
    with (Path(root) / rel).open(encoding="utf-8") as fh:
        return np.array([float(r["t_s"]) for r in csv.DictReader(fh)], dtype=np.float64)


def sample_positions(center: float, fps: float, frames: int, span_s: float, n_available: int) -> list[int]:
    """Uniform-in-time positions (frame offsets) centred on ``center``."""
    span = span_s * fps
    pos = [center - span / 2 + (k + 0.5) * span / frames for k in range(frames)]
    return [int(min(max(round(p), 0), n_available - 1)) for p in pos]


class ClipDataset(Dataset):
    """Event-centred / background clips with multi-hot targets and masks."""

    def __init__(self, root, split, frames=16, span_s=2.0, size=112, train=False, mask_key="mask",
                 jitter_s=0.1, limit=None, kinds=("event_centered", "background_candidate")):
        self.root = Path(root)
        data = load_split(self.root, split)
        self.clips = [c for c in data["clips"] if c["kind"] in kinds][: limit or None]
        self.frames, self.span_s, self.size, self.train = frames, span_s, size, train
        self.mask_key, self.jitter_s = mask_key, jitter_s

    def __len__(self):
        return len(self.clips)

    def targets(self) -> np.ndarray:
        return np.array([c["multi_hot"] for c in self.clips], dtype=np.float32)

    def masks(self) -> np.ndarray:
        return np.array([c[self.mask_key] for c in self.clips], dtype=np.float32)

    def __getitem__(self, i):
        c = self.clips[i]
        center = float(c["center_offset"])
        if self.train and self.jitter_s:
            center += random.uniform(-self.jitter_s, self.jitter_s) * c["fps"]
        pos = sample_positions(center, c["fps"], self.frames, self.span_s, c["clip_frames"])
        got = read_frames(self.root / c["clip_path"], set(pos))
        if not got:
            raise RuntimeError(f"cannot decode {c['clip_path']}")
        last = got[max(got)]
        imgs = [got.get(p, last) for p in pos]
        h, w = imgs[0].shape[:2]
        scale = self.size / min(h, w)
        nh, nw = max(self.size, round(h * scale)), max(self.size, round(w * scale))
        imgs = [cv2.resize(im, (nw, nh), interpolation=cv2.INTER_AREA) for im in imgs]
        if self.train:
            y0, x0 = random.randint(0, nh - self.size), random.randint(0, nw - self.size)
        else:
            y0, x0 = (nh - self.size) // 2, (nw - self.size) // 2
        arr = np.stack([im[y0:y0 + self.size, x0:x0 + self.size] for im in imgs]).astype(np.float32) / 255.0
        arr = (arr - np.array(KINETICS_MEAN, np.float32)) / np.array(KINETICS_STD, np.float32)
        x = torch.from_numpy(arr).permute(3, 0, 1, 2).contiguous()  # C,T,H,W
        # No horizontal flip: left/right position of paddles and zones is meaningful.
        return x, torch.tensor(c["multi_hot"], dtype=torch.float32), torch.tensor(c[self.mask_key], dtype=torch.float32)
