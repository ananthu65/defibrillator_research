"""Probe every selected source video and build frame-exact proxy videos.

For each selected CVAT task (dataset-v1 selection plus the three quarantined
tasks) this script:

1. streams the embedded video out of its CVAT backup ZIP (read-only) while
   computing the media SHA-256;
2. decodes *every* frame with FFmpeg ``showinfo`` to record the real
   presentation timestamp of each decoded frame (CVAT frame index == decode
   order index);
3. writes a 320-px-short-side H.264 proxy (all frames, timestamps passed
   through, no B-frames, GOP 16) for temporal action models; and
4. decodes the proxy again and checks frame count and timestamps.

Outputs (under ``--out``):
  work/media/<ID>.json                         probe record
  datasets/action_recognition/videos/<ID>.mp4  proxy video
  datasets/action_recognition/timestamps/<ID>.csv  frame_index,pts_s,t_s

Usage:
  python -m annotation.arts_ready.probe_media [--workers 3] [--only P14_LL]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath

from annotation.arts_ready import common as C

SHOWINFO = re.compile(r"\[Parsed_showinfo_\d+[^\]]*\]\s+n:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:\s*(-?[\d.eE+-]+).*?\ss:(\d+)x(\d+)")
STREAM = re.compile(r"Stream #0:\d+[^:]*: Video: (\w+)[^\n]*?, (\d{2,5})x(\d{2,5})[^\n]*?(?:, ([\d.]+) fps)?(?:, ([\d.k]+) tbr)?")
ROTATION = re.compile(r"rotation of (-?[\d.]+) degrees")
SCALE = "scale=w='if(gt(iw,ih),-2,320)':h='if(gt(iw,ih),320,-2)':flags=area"


def ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def selected_tasks(v1: Path) -> list[dict]:
    build = C.read_json(v1 / "metadata" / "build_config.json")
    rows = [dict(r, object_status="v1_converted") for r in build["selected_sources"]]
    for r in build["exclusions"]:
        if r.get("source_kind") == "json_backup":
            rows.append(dict(r, split=build["assignments"].get(r["participant_id"], ""),
                             object_status="v1_quarantined"))
    approved_excl = {e["canonical_task_id"] for e in build.get("training_view_exclusions", [])
                     if isinstance(e, dict) and "canonical_task_id" in e}
    for r in rows:
        if r["canonical_task_id"] in approved_excl:
            r["object_status"] = "v1_excluded_from_training_view"
    return sorted(rows, key=lambda r: r["canonical_task_id"])


def parse_showinfo(stderr: str) -> list[tuple[int, float, int, int]]:
    return [(int(n), float(t), int(w), int(h)) for n, _, t, w, h in SHOWINFO.findall(stderr)]


def probe_one(row: dict, source: Path, out: Path, exe: str, threads: int) -> dict:
    ident = row["canonical_task_id"]
    rec_path = out / "work" / "media" / f"{ident}.json"
    if rec_path.exists():
        old = C.read_json(rec_path)
        if old.get("status") == "ok":
            return old
    t0 = time.monotonic()
    rec = {k: row.get(k, "") for k in ("canonical_task_id", "participant_id", "camera_view", "archive",
                                        "task_path", "media_name", "annotation_source", "split",
                                        "object_status", "annotation_sha256")}
    rec["cvat_frame_count"] = int(row["frame_count"])
    proxy = out / "datasets" / "action_recognition" / "videos" / f"{ident}.mp4"
    stamps = out / "datasets" / "action_recognition" / "timestamps" / f"{ident}.csv"
    proxy.parent.mkdir(parents=True, exist_ok=True)
    stamps.parent.mkdir(parents=True, exist_ok=True)
    work = out / "work" / "tmp"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"{ident}_", dir=work) as tmp:
        tmp = Path(tmp)
        prefix = "" if row["task_path"] in ("", ".") else row["task_path"].rstrip("/") + "/"
        with zipfile.ZipFile(source / row["archive"]) as zf:
            cands = [i for i in zf.infolist() if i.filename.startswith(prefix + "data/")
                     and PurePosixPath(i.filename).name.lower() == row["media_name"].lower()]
            if len(cands) != 1:
                raise RuntimeError(f"{ident}: expected one media entry, found {len(cands)}")
            info = cands[0]
            src = tmp / ("source" + Path(row["media_name"]).suffix.lower())
            digest = hashlib.sha256()
            with zf.open(info) as fin, src.open("wb") as fout:
                for chunk in iter(lambda: fin.read(4 * 1024 * 1024), b""):
                    digest.update(chunk)
                    fout.write(chunk)
            rec.update(media_entry=info.filename, media_bytes=info.file_size,
                       media_crc32=f"{info.CRC:08x}", media_sha256=digest.hexdigest())
        tmp_proxy = tmp / "proxy.mp4"
        cmd = [exe, "-nostdin", "-hide_banner", "-threads", str(threads), "-i", str(src),
               "-map", "0:v:0", "-an", "-sn", "-dn", "-vf", "showinfo=checksum=0," + SCALE,
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-bf", "0", "-g", "16",
               "-keyint_min", "16", "-sc_threshold", "0", "-pix_fmt", "yuv420p",
               "-fps_mode", "passthrough", "-movflags", "+faststart", "-threads", str(threads), str(tmp_proxy)]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace", timeout=3600)
        if res.returncode:
            raise RuntimeError(f"{ident}: ffmpeg failed: {res.stderr[-2000:]}")
        header = res.stderr.split("Stream mapping", 1)[0]
        m = STREAM.search(header)
        rot = ROTATION.search(header)
        line = header[m.start():].split("\n", 1)[0] if m else ""
        fps_m = re.search(r", ([\d.]+) fps", line)
        rec.update(codec=m.group(1) if m else "", coded_width=int(m.group(2)) if m else 0,
                   coded_height=int(m.group(3)) if m else 0,
                   nominal_fps=float(fps_m.group(1)) if fps_m else None,
                   rotation_deg=float(rot.group(1)) if rot else 0.0,
                   container=Path(row["media_name"]).suffix.lower().lstrip("."))
        frames = parse_showinfo(res.stderr)
        idx = [f[0] for f in frames]
        if idx != list(range(len(frames))):
            raise RuntimeError(f"{ident}: non-sequential showinfo frame numbering")
        pts = [f[1] for f in frames]
        rec["decoded_frame_count"] = len(frames)
        rec["width"], rec["height"] = (frames[0][2], frames[0][3]) if frames else (0, 0)
        rec["resolution_changes"] = len({(f[2], f[3]) for f in frames}) > 1
        deltas = [b - a for a, b in zip(pts, pts[1:])]
        rec["pts_first_s"] = pts[0] if pts else None
        rec["non_monotonic_pts"] = sum(1 for d in deltas if d <= 0)
        if deltas:
            med = statistics.median(deltas)
            rec["median_frame_interval_s"] = med
            rec["min_frame_interval_s"] = min(deltas)
            rec["max_frame_interval_s"] = max(deltas)
            rec["frame_interval_cv"] = statistics.pstdev(deltas) / statistics.mean(deltas) if statistics.mean(deltas) > 0 else None
            rec["irregular_intervals"] = sum(1 for d in deltas if med > 0 and abs(d - med) > 0.25 * med)
            rec["effective_fps"] = 1.0 / med if med > 0 else None
            rec["mean_fps"] = (len(pts) - 1) / (pts[-1] - pts[0]) if pts[-1] > pts[0] else None
            rec["duration_s"] = pts[-1] - pts[0] + med
            rec["variable_frame_rate"] = bool(rec["irregular_intervals"] > max(2, 0.01 * len(deltas))
                                             or (rec["frame_interval_cv"] or 0) > 0.05)
        rec["frame_count_matches_cvat"] = len(frames) == rec["cvat_frame_count"]
        with stamps.open("w", encoding="utf-8", newline="") as fh:
            fh.write("frame_index,pts_s,t_s\n")
            for n, p in enumerate(pts):
                fh.write(f"{n},{p:.6f},{p - pts[0]:.6f}\n")
        # Verify the proxy.
        ver = subprocess.run([exe, "-nostdin", "-hide_banner", "-i", str(tmp_proxy), "-map", "0:v:0",
                              "-vf", "showinfo=checksum=0", "-f", "null", "-"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace", timeout=1800)
        pf = parse_showinfo(ver.stderr)
        ppts = [f[1] for f in pf]
        offset = (ppts[0] - pts[0]) if ppts and pts else 0.0
        rec["proxy"] = dict(path=f"datasets/action_recognition/videos/{ident}.mp4",
                            frames=len(pf), width=pf[0][2] if pf else 0, height=pf[0][3] if pf else 0,
                            frame_count_matches_source=len(pf) == len(frames),
                            max_abs_pts_error_s=(max(abs((b - offset) - a) for a, b in zip(pts, ppts))
                                                 if len(pf) == len(frames) and pf else None),
                            bytes=tmp_proxy.stat().st_size, sha256=C.sha256_file(tmp_proxy))
        shutil.move(str(tmp_proxy), proxy)
    ok = rec["frame_count_matches_cvat"] and rec["proxy"]["frame_count_matches_source"]
    rec["status"] = "ok" if ok else "frame_count_mismatch"
    rec["probe_seconds"] = round(time.monotonic() - t0, 1)
    C.write_json(rec_path, rec)
    return rec


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", type=Path, default=C.DEFAULT_SOURCE)
    ap.add_argument("--v1", type=Path, default=C.DEFAULT_V1)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--only", action="append", default=[])
    args = ap.parse_args()
    rows = selected_tasks(args.v1)
    if args.only:
        rows = [r for r in rows if r["canonical_task_id"] in set(args.only)]
    exe = ffmpeg_exe()
    print(f"Probing {len(rows)} videos with {args.workers} workers", flush=True)
    failures = []
    started = time.monotonic()
    with ThreadPoolExecutor(args.workers) as pool:
        futs = {pool.submit(probe_one, r, args.source, args.out, exe, args.threads): r for r in rows}
        for i, fut in enumerate(as_completed(futs), 1):
            ident = futs[fut]["canonical_task_id"]
            try:
                rec = fut.result()
                print(f"[{i}/{len(rows)}] {ident} {rec['status']} frames={rec['decoded_frame_count']} "
                      f"fps={rec.get('effective_fps') or 0:.3f} vfr={rec.get('variable_frame_rate')} "
                      f"{rec.get('probe_seconds')}s elapsed={time.monotonic()-started:.0f}s", flush=True)
            except Exception as exc:  # keep going; report at end
                failures.append((ident, repr(exc)))
                print(f"[{i}/{len(rows)}] {ident} FAILED {exc!r}", flush=True)
    C.write_json(args.out / "work" / "probe_failures.json", failures)
    print(f"Done. failures={len(failures)}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
