"""Run the presentation rule profile with temporary evidence cutoffs."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import re

from pipeline.run import assess_configured_timeline
from pipeline.reference_sequence import review_reference
from pipeline.review_evidence import ARTIFACT_DIR, prepare_review_evidence
from rules.config import ROOT, load_rules_config
from rules.render import report

PROFILE = ROOT / "configs/rule_engine/demo/rules_presentation.yaml"
SAVED_RUNS = ROOT / "data/outputs/ada-reviews"


def review_demo(timeline: Path, *, video: float | None = None, audio: float | None = None):
    config = load_rules_config(PROFILE)
    if not config.demo:
        raise ValueError("The presentation profile must be marked as demo.")
    settings = dict(config.engine.confidence_thresholds)
    for source, minimum in (("video", video), ("audio", audio)):
        if minimum is None:
            continue
        if not 0 <= minimum <= 1:
            raise ValueError("Confidence cutoffs must be between zero and one.")
        settings[source] = replace(settings[source], value=minimum)
    config = replace(config, engine=replace(config.engine, confidence_thresholds=settings))
    return {
        "report": report(assess_configured_timeline(timeline, config)),
        "engine_settings": {
            "source": "demo",
            "confidence_thresholds": {
                name: {"value": setting.value, "placeholder": setting.placeholder} for name, setting in settings.items()
            },
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_id")
    parser.add_argument("--video", type=float)
    parser.add_argument("--audio", type=float)
    parser.add_argument("--prepare", action="store_true", help="export the synchronized observation files only")
    parser.add_argument("--reference", action="store_true", help="use the separate 16-step reference evaluator")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{32}", args.job_id):
        parser.error("A saved review ID is required.")
    folder = SAVED_RUNS / args.job_id
    evidence = prepare_review_evidence(folder)
    if args.prepare:
        return
    if args.reference:
        values = {key: value for key, value in (("video", args.video), ("audio", args.audio)) if value is not None}
        result = review_reference(folder, **values)
    else:
        result = review_demo(folder / ARTIFACT_DIR / "timeline.presentation.json", video=args.video, audio=args.audio)
    print(json.dumps({**result, "visual_evidence": evidence}))


if __name__ == "__main__":
    main()
