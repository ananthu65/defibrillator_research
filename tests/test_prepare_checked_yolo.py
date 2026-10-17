import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from annotation import build_yolo_video_dataset as base
from annotation.prepare_checked_yolo import CheckedBuilder, grouped_split, recording_id


class CorrectedSplitTests(unittest.TestCase):
    def test_random_split_keeps_views_and_unknown_doctors_together(self):
        rows = [dict(participant_id=f"P{n:02d}", canonical_task_id=f"P{n:02d}_{v}")
                for n in range(1, 25) for v in ("LL", "LS", "T")]
        rows += [dict(participant_id=f"GT{n:02d}", canonical_task_id=f"GT{n:02d}_{v}")
                 for n in range(1, 6) for v in ("LL", "LS", "T")]
        split = grouped_split(rows, 42)
        self.assertEqual(split, grouped_split(list(reversed(rows)), 42))
        self.assertNotEqual(split, grouped_split(rows, 43))
        self.assertEqual(set(split.values()), {"train", "val", "test"})
        self.assertTrue(all(split[f"GT{n:02d}"] == "train" for n in range(1, 6)))

    def test_aliases_keep_gt_separate_from_p(self):
        self.assertEqual(recording_id("Copy of GT04_TOP.MOV"), "GT04_T")
        self.assertEqual(recording_id("GT03_LSmp4.mp4"), "GT03_LS")
        self.assertEqual(recording_id("P04_T.MOV"), "P04_T")


class NativeFrameConversionTests(unittest.TestCase):
    def test_selected_frame_alignment_new_tag_and_occluded_polygon(self):
        try:
            import imageio_ffmpeg
            from PIL import Image, ImageChops, ImageStat
        except ImportError:
            self.skipTest("Image dependencies are required for the native decode test")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "P01_LL.mkv"
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi",
                "-i", "testsrc=size=64x48:rate=10:duration=0.5", "-c:v", "ffv1", str(video)],
                check=True, capture_output=True)
            task = dict(name="P01_LL", data=dict(start_frame=0, stop_frame=4),
                        labels=[dict(name=n, type="any") for n in base.CLASS_NAMES + base.EVENT_LABELS])
            annotations = [dict(tags=[dict(label="first_paddle_firmly_on_the_chest",frame=1)],
                shapes=[], tracks=[dict(label="sternal_placement_zone",shapes=[
                    dict(frame=0,type="polygon",points=[2,2,30,2,30,30,2,30],outside=False,occluded=True),
                    dict(frame=4,type="polygon",points=[2,2,30,2,30,30,2,30],outside=False,occluded=True)])])]
            archive_path = root / "task.zip"
            with zipfile.ZipFile(archive_path,"w") as archive:
                archive.writestr("task.json",json.dumps(task))
                archive.writestr("annotations.json",json.dumps(annotations))
                archive.write(video,"data/P01_LL.mkv")
            output = root / "dataset"
            builder = CheckedBuilder(backup_root=root,split_manifest=root/"unused.csv",
                split_config=root/"unused.json",output_root=output,report_root=output/"reports",
                sample_fps=5,event_context_seconds=0,jpeg_quality=85,include_test=True)
            builder.prepare_output()
            (output/"work").mkdir()
            row=dict(split="train",participant_id="P01",canonical_task_id="P01_LL",camera_view="LL",
                     annotation_source="fixture",archive="task.zip",task_path=".",media_name="P01_LL.mkv")
            with zipfile.ZipFile(archive_path) as archive:
                builder.convert_video(archive,row)
            self.assertEqual([r.source_frame for r in builder.sample_records],[0,1,2,4])
            self.assertEqual(builder.video_records[0].decoded_frame_count,5)
            self.assertEqual(builder.events[0]["events"][0]["frame"],1)
            self.assertTrue(all(r.class_names=="sternal_placement_zone" for r in builder.sample_records))
            reader=imageio_ffmpeg.read_frames(str(video),pix_fmt="rgb24")
            metadata=next(reader)
            try:
                for index,frame in enumerate(reader):
                    if index not in {0,1,2,4}:
                        continue
                    original=Image.frombytes("RGB",metadata["size"],frame)
                    with Image.open(output/"images/train"/f"P01_LL_f{index:06d}.jpg") as encoded:
                        difference=ImageStat.Stat(ImageChops.difference(original,encoded.convert("RGB"))).mean
                        self.assertLess(sum(difference)/3,15)
            finally:
                reader.close()


if __name__=="__main__":
    unittest.main()
