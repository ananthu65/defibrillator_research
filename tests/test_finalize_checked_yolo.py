import json
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from annotation import build_yolo_video_dataset as base
from annotation.finalize_checked_yolo import finalize
from annotation.create_checked_training_view import create_view


class PortableDatasetTests(unittest.TestCase):
    def test_validation_and_launcher_after_moving_package(self):
        try:
            from PIL import Image
            import imageio_ffmpeg  # noqa: F401
        except ImportError:
            self.skipTest("Preparation image dependencies required")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dataset = root / "original"
            manifest = dataset / "metadata/source_manifest.csv"
            builder = base.DatasetBuilder(backup_root=root, split_manifest=manifest,
                split_config=root/"unused", output_root=dataset, report_root=dataset/"reports",
                sample_fps=5, event_context_seconds=.1, jpeg_quality=85, include_test=True)
            builder.prepare_output()
            source_rows=[]
            for n, split in enumerate(('train', 'train', 'val', 'test'),1):
                participant=f"P{n:02d}"
                ident=participant+"_LL"
                source_rows.append(dict(split=split, participant_id=participant, canonical_task_id=ident))
                for frame in (0,1):
                    image=f"images/{split}/{ident}_f{frame:06d}.jpg"
                    label=f"labels/{split}/{ident}_f{frame:06d}.txt"
                    Image.new('RGB',(64,48),'gray').save(dataset/image)
                    (dataset/label).write_text(''.join(f'{i} 0.5 0.5 0.25 0.25\n' for i in range(7)),encoding='utf-8')
                    builder.sample_records.append(base.SampleRecord(split,participant,ident,'LL',frame,frame/30,
                        image,label,7,';'.join(sorted(base.CLASS_NAMES)),'regular'))
                builder.events.append(dict(split=split,participant_id=participant,canonical_task_id=ident,
                    camera_view='LL',fps=30,events=[dict(label='first_paddle_firmly_on_the_chest',frame=0,timestamp_seconds=0)]))
                builder.video_records.append(base.VideoConversionRecord(split=split,participant_id=participant,
                    canonical_task_id=ident,camera_view='LL',annotation_source='fixture',archive='fixture.zip',
                    media_name=ident+'.mp4',source_frame_count_cvat=2,decoded_frame_count=2,fps=30,width=64,height=48,
                    regular_sample_interval=6,sampled_frames=2,labelled_frames=2,empty_frames=0,boxes=14,
                    clipped_boxes=0,skipped_boxes=0,event_tags=1))
                for name in base.CLASS_NAMES:
                    builder.class_counts[(split,name)]+=2
            base.write_csv(manifest,source_rows,list(source_rows[0]))
            (dataset/'metadata/build_config.json').write_text(json.dumps(dict(status='built_pending_validation')),encoding='utf-8')
            fingerprint=hashlib.sha256(json.dumps(dict(status='planned'),sort_keys=True).encode()).hexdigest()
            builder.write_dataset_files(fingerprint,'fixture')
            weights=root/'fixture.pt'
            weights.write_bytes(b'not loaded during dry run')
            result=finalize(dataset,weights)
            self.assertEqual(result['status'],'pass')
            self.assertNotIn('test:',(dataset/'dataset_trainval.yaml').read_text(encoding='utf-8'))
            self.assertIn('test: images/test',(dataset/'dataset_evaluation.yaml').read_text(encoding='utf-8'))
            self.assertNotIn('path:',(dataset/'dataset_trainval.yaml').read_text(encoding='utf-8'))
            self.assertIn('3: learner_hand',(dataset/'dataset.yaml').read_text(encoding='utf-8'))
            approved=create_view(dataset, exclusions={'P01_LL': 'Fixture annotation gap'}, previews=False)
            self.assertEqual(approved['approved_images'],6)
            self.assertEqual(approved['splits']['train']['images'],2)
            self.assertTrue((dataset/'images/train/P01_LL_f000000.jpg').is_file())
            paths=(dataset/'train_approved.txt').read_text(encoding='utf-8').splitlines()
            self.assertEqual(len(paths),2)
            self.assertTrue(all(p.startswith('./images/train/P02_LL_') for p in paths))
            self.assertIn('train: train_approved.txt',(dataset/'dataset_trainval.yaml').read_text(encoding='utf-8'))
            with self.assertRaises(ValueError):
                create_view(dataset,exclusions={'P04_LL': 'Cannot silently remove test records'},previews=False)
            relocated=root/'relocated'
            dataset.rename(relocated)
            run=subprocess.run([sys.executable,str(relocated/'training/train_yolov8n.py'),'--dry-run'],
                               check=True,capture_output=True,text=True,cwd=root)
            config=json.loads(run.stdout)
            self.assertEqual(Path(config['data']),relocated/'dataset_trainval.yaml')
            self.assertEqual(Path(config['model']),relocated/'training/yolov8n.pt')
            self.assertTrue(all((relocated/p).is_file() for p in paths))
            self.assertFalse((relocated/'training/runs').exists())


if __name__=='__main__':
    unittest.main()
