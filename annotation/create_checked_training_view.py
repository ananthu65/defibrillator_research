"""Exclude reviewed annotation gaps from training without rewriting conversion evidence."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from annotation import build_yolo_video_dataset as base
from annotation import render_yolo_previews
from annotation.finalize_checked_yolo import LAUNCHER
from annotation.validate_yolo_dataset import safe_dataset_path, parse_label_line

EXCLUSIONS = {'GT01_LL': 'Visible defibrillator screen has only a point annotation at frame 47 and no screen box/track; geometry review required.'}


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def create_view(dataset, exclusions=None, previews=True):
    dataset = Path(dataset).resolve()
    exclusions = EXCLUSIONS if exclusions is None else exclusions
    raw = json.loads((dataset/'reports/validation.json').read_text(encoding='utf-8'))
    if raw['status'] != 'pass' or not raw['verify_images']:
        raise ValueError('Full conversion must first pass image and label validation')
    samples = rows(dataset/'metadata/sample_manifest.csv')
    sources = rows(dataset/'metadata/source_manifest.csv')
    known = {r['canonical_task_id']: r['split'] for r in sources}
    if any(known.get(task) != 'train' for task in exclusions):
        raise ValueError('This training-view filter only accepts existing training tasks')
    approved = [r for r in samples if r['canonical_task_id'] not in exclusions]
    approved_sources = [r for r in sources if r['canonical_task_id'] not in exclusions]
    seen = set()
    classes = Counter()
    summary = {split: dict(videos=0, images=0, boxes=0) for split in base.SPLITS}
    groups = {}
    for source in approved_sources:
        summary[source['split']]['videos'] += 1
        group = source['participant_id']
        if group in groups and groups[group] != source['split']:
            raise ValueError('Recording group crosses splits')
        groups[group] = source['split']
    for row in approved:
        if row['image_path'] in seen:
            raise ValueError('Duplicate approved image')
        seen.add(row['image_path'])
        if not safe_dataset_path(dataset, row['image_path']).is_file():
            raise FileNotFoundError(row['image_path'])
        count = 0
        for line in safe_dataset_path(dataset, row['label_path']).read_text(encoding='utf-8').splitlines():
            if line.strip():
                box = parse_label_line(line, class_count=len(base.CLASS_NAMES), location=row['label_path'])
                classes[(row['split'], box.class_id)] += 1
                count += 1
        if count != int(row['object_count']):
            raise ValueError('Approved manifest box count differs from labels')
        summary[row['split']]['images'] += 1
        summary[row['split']]['boxes'] += count
    for split in base.SPLITS:
        if any(classes[(split, i)] == 0 for i in range(len(base.CLASS_NAMES))):
            raise ValueError('Approved split is missing a detection class')
    for name, data in [('approved_sample_manifest.csv', approved), ('approved_source_manifest.csv', approved_sources)]:
        base.write_csv(dataset/'metadata'/name, data, list(data[0]))
    # ./ entries are resolved by Ultralytics relative to the list file itself.
    (dataset/'train_approved.txt').write_text(''.join('./'+r['image_path']+'\n' for r in approved if r['split']=='train'), encoding='utf-8')
    yaml = 'train: train_approved.txt\nval: images/val\nnames:\n'
    yaml += ''.join(f'  {i}: {name}\n' for i, name in enumerate(base.CLASS_NAMES))
    for name in ('dataset.yaml', 'dataset_trainval.yaml'):
        (dataset/name).write_text(yaml, encoding='utf-8')
    (dataset/'dataset_evaluation.yaml').write_text(yaml+'test: images/test\n', encoding='utf-8')
    base.write_csv(dataset/'reports/training_view_class_distribution.csv', [dict(split=s, class_id=i, class_name=n, boxes=classes[(s,i)]) for s in base.SPLITS for i,n in enumerate(base.CLASS_NAMES)], ['split','class_id','class_name','boxes'])
    report = dict(status='pass', image_validation='Inherited full JPEG pixel decoding from reports/validation.json; subset paths and all labels rechecked.', exclusions=exclusions, raw_images=len(samples), approved_images=len(approved), approved_boxes=sum(x['boxes'] for x in summary.values()), splits=summary)
    (dataset/'reports/training_view_validation.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    guard = """view = root / 'reports' / 'training_view_validation.json'
if not view.is_file() or json.loads(view.read_text(encoding='utf-8'))['status'] != 'pass':
    raise RuntimeError('Approved training-view validation is required')
"""
    (dataset/'training/train_yolov8n.py').write_text(LAUNCHER.replace('config = dict(', guard+'config = dict('), encoding='utf-8')
    if previews:
        render_yolo_previews.render(argparse.Namespace(dataset=dataset, output=dataset/'qa_previews', splits=['train','val'], per_class=2, manifest=dataset/'metadata/approved_sample_manifest.csv'))
    plan = json.loads((dataset/'metadata/build_config.json').read_text(encoding='utf-8'))
    plan['approved_training_view'] = 'reports/training_view_validation.json'
    plan['training_view_exclusions'] = exclusions
    (dataset/'metadata/build_config.json').write_text(json.dumps(plan, indent=2)+'\n', encoding='utf-8')
    readme = dataset/'README.md'
    text = readme.read_text(encoding='utf-8')
    marker = '\n## Approved training view\n'
    text = text.split(marker)[0]
    text += marker+'\nThe table above describes retained raw conversion evidence. Train through the supplied YAML/launcher, which uses train_approved.txt and excludes GT01_LL for an incomplete screen box annotation. Do not train directly from the raw images/train directory. Its 172 images and 300 boxes remain stored for review.\n\n'
    text += '| Active split | Videos | Images | Boxes |\n| --- | ---: | ---: | ---: |\n'
    for split, item in summary.items():
        text += f"| {split} | {item['videos']} | {item['images']} | {item['boxes']} |\n"
    text += f"\nApproved total: {len(approved):,} pairs, {report['approved_boxes']:,} boxes. Raw and approved manifests are both retained. Procedural metadata remains raw; filter it using approved_source_manifest.csv for training-view analyses.\n"
    readme.write_text(text, encoding='utf-8')
    return report


def checksums(dataset):
    files = sorted(p for p in dataset.rglob('*') if p.is_file() and p.name != 'SHA256SUMS.txt')
    with (dataset/'SHA256SUMS.txt').open('w', encoding='utf-8') as stream:
        for path in files:
            stream.write(f'{base.sha256_file(path)}  {path.relative_to(dataset).as_posix()}\n')
    return len(files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--checksums-only', action='store_true')
    args = parser.parse_args()
    if args.checksums_only:
        print(f'Hashed {checksums(args.dataset)} package files', flush=True)
    else:
        print(json.dumps(create_view(args.dataset), indent=2), flush=True)
