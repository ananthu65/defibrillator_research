"""The region freeze for the rule engine's annotation path (D-138, branch feature/rules-without-regions).

The rule engine's annotation exporter, audit and adapter are a development and evaluation tool (D-117) built on
the placement zones and paddle-in-zone overlap. While configs/rule_engine/engine.yaml has
``region_freeze.annotation_path: true`` they refuse to run. This module reads the setting directly, so the
annotation scripts still never import the rule engine.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ENGINE_CONFIG = ROOT / "configs/rule_engine/engine.yaml"
MESSAGE = ("the rule engine's annotation path is frozen on this branch (D-138: region_freeze.annotation_path in "
           "configs/rule_engine/engine.yaml); lift the freeze to run it")


def annotation_path_frozen(path=ENGINE_CONFIG):
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return bool((data.get("region_freeze") or {}).get("annotation_path", False))


def refuse_if_frozen(what, path=ENGINE_CONFIG):
    """None when the path may run; otherwise the message to print (the caller exits with an error code)."""
    return f"{what}: {MESSAGE}" if annotation_path_frozen(path) else None
