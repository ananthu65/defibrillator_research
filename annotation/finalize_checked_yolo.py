"""Independently validate and package an already built corrected YOLO dataset."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from annotation import build_yolo_video_dataset as base
from annotation import render_yolo_previews, validate_yolo_dataset


LAUNCHER = r'''"""Portable YOLOv8n training launcher; training starts only when explicitly run."""
import argparse
import json
import os
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--epochs', type=int, default=100)
parser.add_argument('--batch', type=int, default=16)
parser.add_argument('--workers', type=int, default=4)
parser.add_argument('--device', default='0')
parser.add_argument('--name', default='yolov8n_corrected_v1')
parser.add_argument('--dry-run', action='store_true')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
weights = root / 'training' / 'yolov8n.pt'
data = root / 'dataset_trainval.yaml'
if not weights.is_file() or not data.is_file():
    raise FileNotFoundError('The dataset YAML and pretrained yolov8n.pt must accompany this launcher')
config = dict(model=str(weights), data=str(data.resolve()), epochs=args.epochs, batch=args.batch,
              workers=args.workers, device=args.device, imgsz=640, seed=42, deterministic=True,
              patience=20, project=str(root / 'training' / 'runs'), name=args.name)
if args.dry_run:
    print(json.dumps(config, indent=2))
else:
    os.environ['YOLO_CONFIG_DIR'] = str(root / 'training' / 'ultralytics_settings')
    os.environ['YOLO_OFFLINE'] = 'true'
    os.environ.setdefault('MPLBACKEND', 'Agg')
    import torch
    from ultralytics import YOLO, settings
    if not torch.cuda.is_available():
        raise RuntimeError('A compatible allocated CUDA GPU is required; refusing accidental CPU training')
    for key in ('sync','hub','clearml','comet','dvc','mlflow','neptune','raytune','wandb'):
        settings.update({key:False})
    model = YOLO(config.pop('model'))
    model.train(**config)
'''


def finalize(dataset: Path, pretrained: Path) -> dict:
    dataset=dataset.resolve()
    plan=json.loads((dataset/'metadata/build_config.json').read_text(encoding='utf-8'))
    if plan['status'] not in {'built_pending_validation','validated_with_documented_exclusions'}:
        raise ValueError('Dataset conversion is not complete')
    frozen_file=dataset/'metadata/build_plan_frozen.json'
    if frozen_file.is_file():
        frozen=json.loads(frozen_file.read_text(encoding='utf-8'))
    else:
        frozen={k:v for k,v in plan.items() if k not in {'validation_report','visual_review_status'}}
        frozen['status']='planned'
    frozen_hash=hashlib.sha256(json.dumps(frozen,sort_keys=True).encode()).hexdigest()
    conversion_file=dataset/'reports/dataset_manifest.json'
    conversion=json.loads(conversion_file.read_text(encoding='utf-8'))
    recorded_hash=conversion.get('frozen_build_plan_sha256',conversion.get('phase1_dataset_digest_sha256'))
    if recorded_hash!=frozen_hash:
        raise ValueError('Frozen build plan does not match conversion provenance')
    frozen_file.write_text(json.dumps(frozen,indent=2)+'\n',encoding='utf-8')
    conversion['schema_version']=2
    conversion['frozen_build_plan_sha256']=frozen_hash
    conversion.pop('phase1_dataset_digest_sha256',None)
    conversion['split_config_sha256']=conversion.pop('phase3_split_config_sha256',conversion.get('split_config_sha256'))
    conversion_file.write_text(json.dumps(conversion,indent=2)+'\n',encoding='utf-8')
    report_readme=dataset/'reports/README.md'
    text=report_readme.read_text(encoding='utf-8')
    text=text.replace('# Phase 4 YOLO Dataset Build','# Corrected YOLO dataset v1 conversion')
    text=text.replace('Phase 1 digest','Frozen build-plan digest').replace('Phase 3 config SHA-256','Random split config SHA-256')
    text=text.replace('Images and YOLO labels are generated under the ignored `data/video/` folder.',
                      'Images and labels are in this package\'s `../images/` and `../labels/` folders.')
    report_readme.write_text(text,encoding='utf-8')
    source_hashes=dataset/'metadata/source_archive_sha256.json'
    if source_hashes.is_file():
        print('Verifying source archives against their pre-conversion SHA-256 hashes...',flush=True)
        for relative,expected in json.loads(source_hashes.read_text(encoding='utf-8')).items():
            if base.sha256_file(Path(plan['source_root'])/relative)!=expected:
                raise ValueError(f'Source archive changed during conversion: {relative}')
    # Omitting path lets an absolute YAML filename establish its own dataset root.
    # The launcher always passes an absolute filename, so this also works on Ada.
    yaml=['# Use an absolute filename when passing this YAML to Ultralytics.',
          'train: images/train','val: images/val','names:']
    yaml.extend(f'  {i}: {name}' for i,name in enumerate(base.CLASS_NAMES))
    text='\n'.join(yaml)+'\n'
    (dataset/'dataset.yaml').write_text(text,encoding='utf-8')
    (dataset/'dataset_trainval.yaml').write_text(text,encoding='utf-8')
    (dataset/'dataset_evaluation.yaml').write_text(text+'test: images/test\n',encoding='utf-8')
    geometry_findings=[]
    for file in sorted((dataset/'metadata/source_annotations').glob('*.json')):
        jobs=json.loads(file.read_text(encoding='utf-8'))
        if isinstance(jobs,dict):
            jobs=[jobs]
        for job in jobs:
            for track in job.get('tracks',[]):
                sizes={len(shape.get('points',[])) for shape in track.get('shapes',[])
                       if shape.get('type')=='polygon' and not shape.get('outside')}
                if len(sizes)>1:
                    geometry_findings.append(dict(task=file.stem,label=track['label'],
                        coordinate_lengths=sorted(sizes),policy='Linear interpolation of enclosing keyframe boxes when vertex counts differ'))
    (dataset/'reports/geometry_interpolation.json').write_text(json.dumps(dict(
        same_vertex_count_policy='Interpolate corresponding polygon vertices, then take enclosing bounds',
        variable_vertex_count_policy='Interpolate enclosing keyframe boxes; this is a detection-box approximation, not exact polygon interpolation',
        review_cases=geometry_findings),indent=2)+'\n',encoding='utf-8')
    print('Validating every label and fully decoding every JPEG...',flush=True)
    validation=validate_yolo_dataset.validate(argparse.Namespace(dataset=dataset,
        split_manifest=dataset/'metadata/source_manifest.csv',
        class_report=dataset/'reports/class_distribution.csv',
        split_report=dataset/'reports/split_summary.csv',verify_images=True,progress_every=1000))
    (dataset/'reports/validation.json').write_text(json.dumps(validation,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(validation,indent=2),flush=True)
    if validation['status']!='pass':
        raise ValueError('Independent dataset validation failed; no training-ready status written')
    previews=render_yolo_previews.render(argparse.Namespace(dataset=dataset,
        output=dataset/'qa_previews',splits=['train','val'],per_class=2))
    training=dataset/'training'
    training.mkdir(exist_ok=True)
    shutil.copyfile(pretrained,training/'yolov8n.pt')
    (training/'train_yolov8n.py').write_text(LAUNCHER,encoding='utf-8')
    (training/'requirements-preparation.txt').write_text(
        'Pillow==11.3.0\nimageio-ffmpeg==0.6.0\n',encoding='utf-8')
    (training/'requirements-model.txt').write_text('ultralytics==8.4.60\n',encoding='utf-8')
    totals=validation['summary']
    summary=['# YOLOv8n corrected dataset v1','',
        'Built 17 October 2026. Structural validation passed with the exclusions below.',
        'Training has not been started. Sample overlays are in qa_previews/.', '',
        '| Split | Videos | Images | Boxes |','| --- | ---: | ---: | ---: |']
    for split,row in validation['splits'].items():
        summary.append(f"| {split} | {row['videos']} | {row['images']} | {row['boxes']} |")
    summary+=['',f"Total: {totals['images']} image/label pairs, {totals['boxes']} boxes.",
        'All seven original class names and all eight procedural event names are preserved.', '',
        'User-confirmed meanings: `learner_hand` is the gel-bottle target, not merely a generic hand; `first_paddle_taken` means apical paddle taken; `second_paddle_taken` means sternal paddle taken. These meanings do not rename the labels.', '',
        '## Split protocol', '',
        'User requested a fresh random split on 17 October 2026. Seed 42; target 70/15/15 by video count.',
        'P recording sets stay together. All GT demonstrations are a single training-only block because repeated doctor identities are unknown.',
        'Exact image percentages differ from video percentages because recording lengths differ.',
        'This new protocol replaces historical assignments for this version only. Some new test recordings appeared in older pilots, so this is not an untouched research holdout.', '',
        '## Source limitations and exclusions','',
        'Only owner-selected annotations and embedded media inside Checked ALL were used. Sources were not modified.',
        'Twelve corrected XML exports for P01/P03/P04/P05 have no media inside that source and are excluded.',
        'P50_T, P42_LL and GT04_LS are quarantined for recorded annotation concerns; see metadata/exclusions.csv.',
        'P07_LS and all P09/P10/P11 views have no corrected export in the source. P09-P11 are reserved in metadata/reserved_unannotated_test.csv, not represented by fabricated labels.',
        'Other register review notes remain annotation-level limitations, especially procedural event ambiguity; passing structural checks does not certify clinical correctness.', '',
        '## Annotation handling','',
        'Active rectangles and polygons become clipped enclosing axis-aligned YOLO boxes. Covered/occluded placement-zone polygons are retained.',
        'Original geometric annotations remain in metadata/source_annotations/. Eight frame-event types remain in metadata/events.jsonl.',
        'Source frame indices are authoritative. Timestamp seconds are frame/FPS under the existing constant-frame-rate assumption; verify variable-rate timing and camera/audio synchronization before clinical timeline scoring.',
        'When a polygon changes vertex count between keyframes, the existing converter interpolates enclosing keyframe boxes as a detection approximation. reports/geometry_interpolation.json identifies affected tracks for review; this is not an exact polygon-mask interpolation claim.',
        'Sampling: regular 5 FPS, event +/-0.10 s, track boundaries and shock-symbol keyframes. JPEGs retain native display orientation/resolution and use FFmpeg qscale 3.',
        'Empty labels mean no active geometric annotation in the selected corrected task; they are not a substitute for missing annotation exports. Negative-frame completeness has not been manually certified for every image.', '',
        '## Train on an allocated Ada GPU','',
        'Copy this entire folder. Use a Linux environment with compatible CUDA PyTorch and the model requirements in training/. Do not copy the Windows environment.',
        'The launcher resolves the dataset location after copying. The following starts a new run, not a resume:', '',
        '```bash','python training/train_yolov8n.py --epochs 100 --batch 16 --device 0 --workers 4','```','',
        'These are initial configurable defaults, not a completed GPU capacity benchmark. Respect the allocated GPU and shared-server policy.',
        'Use --dry-run to inspect paths/configuration without importing a model or starting training.',
        'Train/validation YAML has no test entry. Use dataset_evaluation.yaml only for separately scheduled final evaluation.', '',
        '## Validation and provenance','',
        'reports/validation.json: independently checked image/label pairs, all JPEG pixel decodes, labels/classes, source/split coverage, events and group isolation.',
        'metadata/source_manifest.csv: exact selected source per converted task.',
        'metadata/build_config.json and split_config.json: reproducible assignment and build policy.',
        'metadata/source_archive_sha256.json: source archive fingerprints, verified again after conversion.',
        'SHA256SUMS.txt: hashes of generated package files before training; later training outputs are not included.',
        'qa_previews/: train/validation overlays only; test images were not visually selected for model development.', '']
    (dataset/'README.md').write_text('\n'.join(summary),encoding='utf-8')
    plan['status']='validated_with_documented_exclusions'
    plan['validation_report']='reports/validation.json'
    plan['visual_review_status']='overlays_generated_pending_human_or_agent_inspection'
    (dataset/'metadata/build_config.json').write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
    files=sorted(p for p in dataset.rglob('*') if p.is_file() and p.name!='SHA256SUMS.txt')
    with (dataset/'SHA256SUMS.txt').open('w',encoding='utf-8') as output:
        for file in files:
            output.write(f'{base.sha256_file(file)}  {file.relative_to(dataset).as_posix()}\n')
    print(f'Validated {totals["images"]} pairs; {len(previews)} QA overlays generated.',flush=True)
    return validation


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',required=True,type=Path)
    parser.add_argument('--pretrained',required=True,type=Path)
    args=parser.parse_args()
    finalize(args.dataset,args.pretrained)
