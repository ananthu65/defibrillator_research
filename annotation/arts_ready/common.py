"""Shared constants, CVAT geometry and I/O helpers for the ARTS v1 package.

The CVAT track interpolation here is written independently of
``annotation.build_yolo_video_dataset`` so that the October dataset-v1 labels
can be cross-checked against a second implementation.
"""
from __future__ import annotations

import bisect
import csv
import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Frozen label contracts (user specification, 24 November 2026)
# ---------------------------------------------------------------------------
OBJECT_CLASSES: tuple[str, ...] = (
    "paddle_apical",            # 0
    "paddle_sternal",           # 1
    "learner_hand",             # 2  historical name; mostly the gel-bottle target
    "defibrillator_screen",     # 3
    "apical_placement_zone",    # 4
    "sternal_placement_zone",   # 5
    "shock_symbol",             # 6
)
OBJECT_TO_ID = {name: i for i, name in enumerate(OBJECT_CLASSES)}

# Class order used by dataset v1 (17 October 2026) and the existing YOLOv8n run.
V1_OBJECT_CLASSES: tuple[str, ...] = (
    "paddle_sternal", "paddle_apical", "defibrillator_screen", "learner_hand",
    "sternal_placement_zone", "apical_placement_zone", "shock_symbol",
)
V1_TO_NEW_ID = {i: OBJECT_TO_ID[n] for i, n in enumerate(V1_OBJECT_CLASSES)}

ACTION_CLASSES: tuple[str, ...] = (
    "gel_applied",                        # 0
    "first_paddle_taken",                 # 1 apical paddle taken
    "first_paddle_firmly_on_the_chest",   # 2 apical paddle on chest
    "second_paddle_taken",                # 3 sternal paddle taken
    "paddles_firmly_on_chest",            # 4
    "both_paddle_buttons_pressed",        # 5
    "shock_delivered_on_screen",          # 6
    "paddles_removed_after_shock",        # 7
)
ACTION_TO_ID = {name: i for i, name in enumerate(ACTION_CLASSES)}
# Raw CVAT tag string -> standardized action name.  Only exact strings map.
RAW_ACTION_MAP = {
    "Gel applied": "gel_applied",
    **{name: name for name in ACTION_CLASSES if name != "gel_applied"},
}
ACTION_MEANING = {
    "gel_applied": "Student applies gel",
    "first_paddle_taken": "Apical paddle taken (paddle identity, not proof of order)",
    "first_paddle_firmly_on_the_chest": "Apical paddle placed on chest",
    "second_paddle_taken": "Sternal paddle taken (paddle identity, not proof of order)",
    "paddles_firmly_on_chest": "Both paddles placed on chest",
    "both_paddle_buttons_pressed": "Both paddle buttons pressed",
    "shock_delivered_on_screen": "Shock indication observed on screen",
    "paddles_removed_after_shock": "Paddles removed after shock",
}
OBJECT_MEANING = {
    "paddle_apical": "Apical defibrillator paddle",
    "paddle_sternal": "Sternal defibrillator paddle",
    "learner_hand": "Historical CVAT class; user-confirmed gel-bottle target (not a generic hand detector)",
    "defibrillator_screen": "Defibrillator display",
    "apical_placement_zone": "Apical placement region (polygon, kept when covered)",
    "sternal_placement_zone": "Sternal placement region (polygon, kept when covered)",
    "shock_symbol": "Shock indication on the defibrillator screen",
}
# Expected maximum simultaneously active instances in one frame/view.
MAX_ACTIVE = {
    "paddle_apical": 1, "paddle_sternal": 1, "apical_placement_zone": 1,
    "sternal_placement_zone": 1, "defibrillator_screen": 1, "shock_symbol": 1,
}
SPLITS = ("train", "val", "test")
VIDEO_SUFFIXES = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

DEFAULT_SOURCE = Path(r"D:\ARTS - Defibrillation\Anotated New\Checked ALL")
DEFAULT_V1 = DEFAULT_SOURCE / "YOLOv8n_dataset_v1_2026-10-17"
DEFAULT_OUT = Path(r"D:\ARTS - Defibrillation\ARTS_Training_Ready")


# ---------------------------------------------------------------------------
# I/O helpers
# ---------------------------------------------------------------------------
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: Iterable[dict[str, Any]], fieldnames: list[str] | None = None) -> int:
    rows = list(rows)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def write_json(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


# ---------------------------------------------------------------------------
# CVAT geometry (independent implementation)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class BBox:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def w(self) -> float:
        return self.x2 - self.x1

    @property
    def h(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return max(0.0, self.w) * max(0.0, self.h)

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2

    def clip(self, width: float, height: float) -> "BBox":
        return BBox(min(max(self.x1, 0.0), width), min(max(self.y1, 0.0), height),
                    min(max(self.x2, 0.0), width), min(max(self.y2, 0.0), height))

    def as_list(self, ndigits: int = 2) -> list[float]:
        return [round(self.x1, ndigits), round(self.y1, ndigits), round(self.x2, ndigits), round(self.y2, ndigits)]


def iou(a: BBox, b: BBox) -> float:
    ix = max(0.0, min(a.x2, b.x2) - max(a.x1, b.x1))
    iy = max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))
    inter = ix * iy
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0


def containment(inner: BBox, outer: BBox) -> float:
    """Fraction of ``inner`` area lying inside ``outer``."""
    ix = max(0.0, min(inner.x2, outer.x2) - max(inner.x1, outer.x1))
    iy = max(0.0, min(inner.y2, outer.y2) - max(inner.y1, outer.y1))
    return (ix * iy) / inner.area if inner.area > 0 else 0.0


def _rect_corners(points: list[float], rotation_deg: float) -> list[tuple[float, float]]:
    x1, y1, x2, y2 = (float(v) for v in points)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    hw, hh = abs(x2 - x1) / 2, abs(y2 - y1) / 2
    a = math.radians(rotation_deg)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for dx, dy in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
        out.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
    return out


def shape_polygon(shape: dict[str, Any]) -> list[tuple[float, float]] | None:
    """Return the shape outline in pixel coordinates (rectangles -> 4 corners)."""
    pts = [float(v) for v in (shape.get("points") or [])]
    kind = shape.get("type")
    if kind == "rectangle":
        if len(pts) != 4:
            return None
        return _rect_corners(pts, float(shape.get("rotation", 0) or 0))
    if len(pts) < 2 or len(pts) % 2:
        return None
    return list(zip(pts[0::2], pts[1::2]))


def poly_bbox(poly: list[tuple[float, float]]) -> BBox:
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return BBox(min(xs), min(ys), max(xs), max(ys))


def polygon_area(poly: list[tuple[float, float]]) -> float:
    s = 0.0
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def _segments_intersect(p1, p2, p3, p4) -> bool:
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(p1, p2, p3), orient(p1, p2, p4), orient(p3, p4, p1), orient(p3, p4, p2)
    return o1 * o2 < 0 and o3 * o4 < 0


def polygon_self_intersects(poly: list[tuple[float, float]]) -> bool:
    n = len(poly)
    if n < 4:
        return False
    edges = [(poly[i], poly[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _segments_intersect(*edges[i], *edges[j]):
                return True
    return False


@dataclass
class CvatTrack:
    track_id: str
    label: str
    shapes: list[dict[str, Any]]
    frames: list[int] = field(init=False)

    def __post_init__(self) -> None:
        self.shapes = sorted(self.shapes, key=lambda s: int(s.get("frame", 0)))
        self.frames = [int(s.get("frame", 0)) for s in self.shapes]

    def state_at(self, frame: int) -> tuple[list[tuple[float, float]] | None, str, bool]:
        """Return (outline, mode, occluded) at ``frame`` following CVAT semantics.

        mode is ``keyframe``, ``interpolated``, ``held`` (after the last keyframe),
        ``approx_bbox`` (polygon vertex count changed between keyframes) or
        ``inactive``.  An ``outside`` keyframe ends visibility until the next
        keyframe; frames before the first keyframe are inactive.
        """
        if not self.shapes:
            return None, "inactive", False
        pos = bisect.bisect_right(self.frames, frame) - 1
        if pos < 0:
            return None, "inactive", False
        left = self.shapes[pos]
        if bool(left.get("outside", False)):
            return None, "inactive", False
        occluded = bool(left.get("occluded", False))
        if self.frames[pos] == frame:
            return shape_polygon(left), "keyframe", occluded
        if pos + 1 >= len(self.shapes):
            return shape_polygon(left), "held", occluded
        right = self.shapes[pos + 1]
        f0, f1 = self.frames[pos], self.frames[pos + 1]
        r = (frame - f0) / (f1 - f0)
        lp, rp = left.get("points") or [], right.get("points") or []
        if left.get("type") == right.get("type") and len(lp) == len(rp):
            pts = [float(a) + (float(b) - float(a)) * r for a, b in zip(lp, rp)]
            rot0, rot1 = float(left.get("rotation", 0) or 0), float(right.get("rotation", 0) or 0)
            rot = rot0 + ((rot1 - rot0 + 180.0) % 360.0 - 180.0) * r
            return shape_polygon({"type": left.get("type"), "points": pts, "rotation": rot}), "interpolated", occluded
        # Different vertex counts: CVAT re-samples contours; we only approximate the bbox.
        a, b = shape_polygon(left), shape_polygon(right)
        if not a or not b:
            return (a or b), "approx_bbox", occluded
        ba, bb = poly_bbox(a), poly_bbox(b)
        box = BBox(*(u + (v - u) * r for u, v in zip(ba.as_list(6), bb.as_list(6))))
        return [(box.x1, box.y1), (box.x2, box.y1), (box.x2, box.y2), (box.x1, box.y2)], "approx_bbox", occluded


def load_annotation_jobs(data: Any) -> tuple[list[dict], list[dict], list[CvatTrack]]:
    """Flatten a CVAT ``annotations.json`` payload into (tags, shapes, tracks)."""
    jobs = data if isinstance(data, list) else [data] if isinstance(data, dict) else []
    tags, shapes, tracks = [], [], []
    for j, job in enumerate(jobs):
        if not isinstance(job, dict):
            continue
        tags.extend(job.get("tags") or [])
        shapes.extend(job.get("shapes") or [])
        for t, track in enumerate(job.get("tracks") or []):
            tid = str(track.get("id", f"j{j}t{t}"))
            tracks.append(CvatTrack(tid, str(track.get("label", "")), list(track.get("shapes") or [])))
    return tags, shapes, tracks
