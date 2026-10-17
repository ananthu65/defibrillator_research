"""Build a versioned YOLO dataset from owner-selected corrected CVAT backups.

Source archives are read-only. This entry point supports a new random,
recording-grouped split without changing historical Phase 3 artifacts.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

from annotation import build_yolo_video_dataset as base


QUARANTINE = {
    "P50_T": "Historical invalid ground truth; revised track awaits visual sign-off.",
    "P42_LL": "Five object-named tags without geometry; annotation completeness uncertain.",
    "GT04_LS": "Object-named shock_symbol tag without geometry; completeness uncertain.",
}


def recording_id(name: str) -> str:
    match = re.search(
        r"(P+_?|GT[_ ]?)0*(\d+)[_ -]*(LL|LS|TOP|T)(?:mp4)?(?:\.[a-z0-9]+)*\.?$",
        name, re.I,
    )
    if not match:
        raise ValueError(f"Unrecognized recording name: {name!r}")
    prefix = "GT" if match[1].upper().startswith("GT") else "P"
    view = "T" if match[3].upper() == "TOP" else match[3].upper()
    return f"{prefix}{int(match[2]):02d}_{view}"


def grouped_split(rows: list[dict], seed: int = 42) -> dict[str, str]:
    """Randomize P recording groups; keep unknown repeated doctors together.

    Target 70/15/15 by eligible video count. Whole recording groups can make
    achieved ratios differ slightly. GT is one conservative training block.
    """
    groups = defaultdict(list)
    for row in rows:
        groups[row["participant_id"]].append(row["canonical_task_id"])
    p_groups = sorted(g for g in groups if not g.startswith("GT"))
    random.Random(seed).shuffle(p_groups)
    result = {g: "train" for g in groups if g.startswith("GT")}
    target = len(rows) * .15
    remaining = p_groups
    for split in ("val", "test"):
        count = 0
        leftover = []
        for group in remaining:
            size = len(groups[group])
            if abs(target - count - size) < abs(target - count):
                result[group] = split
                count += size
            else:
                leftover.append(group)
        remaining = leftover
    result.update({g: "train" for g in remaining})
    if any(not any(result[g] == split for g in groups) for split in base.SPLITS):
        raise ValueError("Insufficient independent recording groups for three splits")
    return result


def inspect_sources(root: Path, owner_csv: Path) -> tuple[list[dict], list[dict]]:
    """Reopen selected archives; never use old/external media as fallback."""
    owners = base.read_csv(owner_csv)
    if len({r["video_id"] for r in owners}) != len(owners):
        raise ValueError("Duplicate IDs in owner selection")
    selected = {(r["video_id"], r["candidate_archives"]): r for r in owners}
    rows, exclusions, seen = [], [], set()
    for relative in sorted({r["candidate_archives"] for r in owners}):
        path = (root / relative).resolve()
        path.relative_to(root.resolve())
        with zipfile.ZipFile(path) as archive:
            for entry in archive.namelist():
                if entry == "task.json" or entry.endswith("/task.json"):
                    task = base.read_json_entry(archive, entry)
                    prefix = entry[:-len("task.json")]
                    media = [i for i in archive.infolist()
                             if i.filename.startswith(prefix + "data/")
                             and Path(i.filename).suffix.lower() in {".mp4", ".mov", ".avi", ".mkv", ".webm"}]
                    name = Path(media[0].filename).name if len(media) == 1 else task["name"]
                    ident = recording_id(name)
                    if (ident, relative) not in selected:
                        continue
                    if ident in seen:
                        raise ValueError(f"Multiple selected source tasks for {ident}")
                    seen.add(ident)
                    owner = selected[(ident, relative)]["owner_from_user_register"]
                    row = dict(canonical_task_id=ident, participant_id=ident.rsplit("_", 1)[0],
                               camera_view=ident.rsplit("_", 1)[1], archive=relative,
                               task_path=prefix.rstrip("/") or ".", media_name=name,
                               annotation_source=owner, frame_count=int(task["data"]["stop_frame"]) + 1,
                               source_kind="json_backup", raw_task_name=task["name"])
                    if int(task["data"].get("start_frame", 0)) != 0 or task["data"].get("frame_filter"):
                        raise ValueError(f"Non-default source frame mapping needs explicit support: {ident}")
                    if task["data"].get("deleted_frames"):
                        raise ValueError(f"Deleted source frames need explicit support: {ident}")
                    names = [label["name"] for label in task["labels"]]
                    if set(names) != set(base.CLASS_NAMES + base.EVENT_LABELS) or len(names) != 15:
                        raise ValueError(f"Unexpected label schema in {ident}")
                    annotation_bytes = archive.read(prefix + "annotations.json")
                    row["annotation_sha256"] = hashlib.sha256(annotation_bytes).hexdigest()
                    if len(media) != 1:
                        exclusions.append({**row, "reason": "Expected exactly one embedded video"})
                    elif ident in QUARANTINE:
                        exclusions.append({**row, "reason": QUARANTINE[ident]})
                    else:
                        rows.append(row)
                elif entry == "annotations.xml" or entry.endswith("/annotations.xml"):
                    import xml.etree.ElementTree as ET
                    data = archive.read(entry)
                    task = ET.fromstring(data).find("./meta/task")
                    ident = recording_id(task.findtext("source") or task.findtext("name"))
                    if (ident, relative) not in selected:
                        continue
                    if ident in seen:
                        raise ValueError(f"Multiple selected source tasks for {ident}")
                    seen.add(ident)
                    exclusions.append(dict(canonical_task_id=ident,
                        participant_id=ident.rsplit("_", 1)[0], archive=relative,
                        annotation_source=selected[(ident, relative)]["owner_from_user_register"],
                        source_kind="xml_export", annotation_sha256=hashlib.sha256(data).hexdigest(),
                        reason="Corrected XML has no matching video inside the authorized source; no fallback used."))
    missing = {r["video_id"] for r in owners} - seen
    if missing:
        raise ValueError(f"Selected source IDs not found: {sorted(missing)}")
    return rows, exclusions


class CheckedBuilder(base.DatasetBuilder):
    """Reuse tested CVAT geometry and reports; encode samples natively in FFmpeg."""

    def convert_video(self, archive: zipfile.ZipFile, row: dict[str, str]) -> None:
        task, jobs = base.load_cvat_task(archive, row["task_path"])
        tags, shapes, tracks = base.collect_annotations(jobs)
        if any(str(t.get("label", "")) in base.CLASS_TO_ID for t in tags):
            raise ValueError(f"Unreviewed object-named tag reached conversion: {row['canonical_task_id']}")
        prefix = base.task_entry_prefix(row["task_path"])
        entry = base.locate_media_entry(archive, prefix, row["media_name"])
        start, stop = 0, int(task["data"]["stop_frame"])
        ident, split = row["canonical_task_id"], row["split"]
        with tempfile.TemporaryDirectory(prefix="decode_", dir=self.output_root / "work") as temporary:
            temp = Path(temporary)
            video = temp / ("source" + Path(row["media_name"]).suffix)
            with archive.open(entry) as source, video.open("wb") as target:
                shutil.copyfileobj(source, target, 1024 * 1024)
            reader = self.imageio_ffmpeg.read_frames(str(video), pix_fmt="rgb24")
            try:
                info = next(reader)
            finally:
                reader.close()
            fps = float(info["fps"])
            width, height = map(int, info["size"])
            if fps <= 0 or min(width, height) <= 0:
                raise ValueError(f"Invalid video metadata: {ident}")
            manifest_name = prefix + "data/manifest.jsonl"
            if manifest_name in archive.namelist():
                for line in archive.read(manifest_name).decode("utf-8-sig").splitlines():
                    properties = json.loads(line).get("properties", {})
                    if properties.get("resolution") and tuple(properties["resolution"]) != (width, height):
                        raise ValueError(f"CVAT/decoded resolution disagreement: {ident}")
            reasons, interval = base.build_sample_reasons(start_frame=start, stop_frame=stop,
                fps=fps, sample_fps=self.sample_fps, event_context_seconds=self.event_context_seconds,
                tags=tags, standalone_shapes=shapes, tracks=tracks)
            frames = sorted(reasons)
            expression = "+".join(f"eq(n\\,{frame})" for frame in frames)
            filter_file = temp / "select.filter"
            filter_file.write_text("showinfo=checksum=0,select='" + expression + "'", encoding="utf-8")
            result = subprocess.run([self.imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner",
                "-threads", "4", "-i", str(video), "-an", "-sn", "-dn",
                "-filter_threads", "4", "-filter_script:v", str(filter_file),
                "-fps_mode", "vfr", "-q:v", "3", "-threads", "4", "-start_number", "0",
                str(temp / "sample_%06d.jpg")], stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=900)
            if result.returncode:
                raise RuntimeError(f"FFmpeg failed for {ident}: {result.stderr[-3000:]}")
            decoded = [int(n) for n in re.findall(r"\[Parsed_showinfo_\d+[^\]]*\]\s+n:\s*(\d+)", result.stderr)]
            if not decoded or max(decoded) + 1 != stop + 1:
                raise ValueError(f"Source frame count disagrees for {ident}: decoded={max(decoded)+1 if decoded else 0}, CVAT={stop+1}")
            images = sorted(temp.glob("sample_*.jpg"))
            if len(images) != len(frames):
                raise ValueError(f"Selected frame count mismatch for {ident}: {len(images)} vs {len(frames)}")
            shapes_by_frame = defaultdict(list)
            for shape in shapes:
                shapes_by_frame[int(shape["frame"])].append(shape)
            labelled = box_total = clipped_total = skipped_total = 0
            for frame, image in zip(frames, images):
                boxes, clipped, skipped = base.frame_boxes(frame, tracks, shapes_by_frame, width, height)
                image_rel = Path("images") / split / f"{ident}_f{frame:06d}.jpg"
                label_rel = Path("labels") / split / f"{ident}_f{frame:06d}.txt"
                image.replace(self.output_root / image_rel)
                lines = [base.yolo_line(base.CLASS_TO_ID[label], box, width, height) for label, box in boxes]
                (self.output_root / label_rel).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
                self.sample_records.append(base.SampleRecord(split=split, participant_id=row["participant_id"],
                    canonical_task_id=ident, camera_view=row["camera_view"], source_frame=frame,
                    timestamp_seconds=frame/fps, image_path=image_rel.as_posix(), label_path=label_rel.as_posix(),
                    object_count=len(boxes), class_names=";".join(sorted({label for label, _ in boxes})),
                    sample_reasons=";".join(sorted(reasons[frame]))))
                for label, _ in boxes:
                    self.class_counts[(split, label)] += 1
                labelled += bool(boxes)
                box_total += len(boxes)
                clipped_total += clipped
                skipped_total += skipped
        if skipped_total:
            self.add_issue("review", "degenerate_boxes_skipped", row, details=f"count={skipped_total}")
        events = [dict(label=t["label"], frame=int(t["frame"]), timestamp_seconds=int(t["frame"])/fps)
                  for t in tags if t["label"] in base.EVENT_LABELS]
        self.events.append(dict(split=split, participant_id=row["participant_id"], canonical_task_id=ident,
                                camera_view=row["camera_view"], fps=fps, events=events))
        self.video_records.append(base.VideoConversionRecord(split=split, participant_id=row["participant_id"],
            canonical_task_id=ident, camera_view=row["camera_view"], annotation_source=row["annotation_source"],
            archive=row["archive"], media_name=row["media_name"], source_frame_count_cvat=stop+1,
            decoded_frame_count=max(decoded)+1, fps=fps, width=width, height=height,
            regular_sample_interval=interval, sampled_frames=len(frames), labelled_frames=labelled,
            empty_frames=len(frames)-labelled, boxes=box_total, clipped_boxes=clipped_total,
            skipped_boxes=skipped_total, event_tags=len(events)))


def plan(root: Path, owners: Path, seed: int) -> dict:
    rows, exclusions = inspect_sources(root, owners)
    assignments = grouped_split(rows, seed)
    for row in rows:
        row["split"] = assignments[row["participant_id"]]
    return dict(schema_version=1, status="planned", seed=seed, target_ratios=dict(train=.70,val=.15,test=.15),
        split_unit="P recording set; all GT sets form one training-only doctor block",
        prior_split_replaced_by_explicit_user_request=True,
        evaluation_limit="Some newly assigned test sets appeared in older pilot development; not a pristine unseen holdout.",
        available_source_ids=len(rows)+len(exclusions), eligible_videos=len(rows),
        videos_by_split=dict(Counter(r["split"] for r in rows)), assignments=assignments,
        reserved_missing_test_ids=[f"P{n:02d}_{v}" for n in (9,10,11) for v in ("LL","LS","T")],
        selected_sources=rows, exclusions=exclusions,
        source_root=str(root), source_selection_sha256=base.sha256_file(owners))


def build(args: argparse.Namespace) -> None:
    root, output = args.source.resolve(), args.output.resolve()
    output.relative_to(root)
    if output == root:
        raise ValueError("Output must be a new child folder, never the source root")
    build_plan = plan(root, args.owners, args.seed)
    if args.plan_only:
        print(json.dumps(build_plan, indent=2))
        return
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output is not empty; use a new dataset version")
    output.mkdir(parents=True, exist_ok=True)
    reports = output / "reports"
    reports.mkdir()
    manifest = output / "metadata" / "source_manifest.csv"
    rows = build_plan["selected_sources"]
    base.write_csv(manifest, rows, list(rows[0]))
    config = output / "metadata" / "build_config.json"
    config.write_text(json.dumps(build_plan, indent=2)+"\n", encoding="utf-8")
    # Kept for compatibility with the independent validator/report schema.
    fingerprint = hashlib.sha256(json.dumps(build_plan,sort_keys=True).encode()).hexdigest()
    split_config = output / "metadata" / "split_config.json"
    split_config.write_text(json.dumps(dict(phase1_dataset_digest_sha256=fingerprint,
        seed=args.seed, assignments=build_plan["assignments"]),indent=2)+"\n",encoding="utf-8")
    builder = CheckedBuilder(backup_root=root, split_manifest=manifest, split_config=split_config,
        output_root=output, report_root=reports, sample_fps=5, event_context_seconds=.10,
        jpeg_quality=85, include_test=True)
    # Metadata exists already; create remaining directories without base's empty-output check.
    for split in base.SPLITS:
        (output/"images"/split).mkdir(parents=True,exist_ok=True)
        (output/"labels"/split).mkdir(parents=True,exist_ok=True)
    (output/"work").mkdir()
    (output/"metadata"/"source_annotations").mkdir()
    hashes = {relative: base.sha256_file(root/relative) for relative in sorted({r["archive"] for r in rows})}
    (output/"metadata"/"source_archive_sha256.json").write_text(json.dumps(hashes,indent=2)+"\n",encoding="utf-8")
    started = time.monotonic()
    for index, row in enumerate(rows,1):
        tick=time.monotonic()
        with zipfile.ZipFile(root/row["archive"]) as archive:
            prefix=base.task_entry_prefix(row["task_path"])
            raw=archive.read(prefix+"annotations.json")
            if hashlib.sha256(raw).hexdigest()!=row["annotation_sha256"]:
                raise ValueError("Source annotation changed after planning")
            (output/"metadata"/"source_annotations"/(row["canonical_task_id"]+".json")).write_bytes(raw)
            builder.convert_video(archive,row)
        print(f"[{index}/{len(rows)}] {row['split']} {row['canonical_task_id']} "
              f"{builder.video_records[-1].sampled_frames} images {time.monotonic()-tick:.1f}s",flush=True)
    builder.write_dataset_files(fingerprint,base.sha256_file(split_config))
    # Correct provenance: JPEG encoding is native FFmpeg qscale 3, not Pillow quality 85.
    report=json.loads((reports/"dataset_manifest.json").read_text(encoding="utf-8"))
    report["sampling"].pop("jpeg_quality",None)
    report["sampling"]["jpeg_encoding"]="FFmpeg MJPEG qscale 3, native resolution"
    report["build_duration_seconds"]=round(time.monotonic()-started,2)
    (reports/"dataset_manifest.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    fields=sorted({key for row in build_plan["exclusions"] for key in row})
    base.write_csv(output/"metadata"/"exclusions.csv",build_plan["exclusions"],fields)
    base.write_csv(output/"metadata"/"reserved_unannotated_test.csv",
        [dict(canonical_task_id=i, split="test",annotation_status="missing",included_in_scored_dataset=False)
         for i in build_plan["reserved_missing_test_ids"]],
        ["canonical_task_id","split","annotation_status","included_in_scored_dataset"])
    build_plan["status"]="built_pending_validation"
    config.write_text(json.dumps(build_plan,indent=2)+"\n",encoding="utf-8")
    print(f"Built {len(builder.sample_records)} images; validation still required.",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--owners",required=True,type=Path)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--plan-only",action="store_true")
    build(parser.parse_args())


if __name__=="__main__":
    main()
