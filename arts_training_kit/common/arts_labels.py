"""Frozen ARTS label contracts (must match data.yaml / action_labels.json)."""

OBJECT_CLASSES = (
    "paddle_apical", "paddle_sternal", "learner_hand", "defibrillator_screen",
    "apical_placement_zone", "sternal_placement_zone", "shock_symbol",
)
ACTION_CLASSES = (
    "gel_applied", "first_paddle_taken", "first_paddle_firmly_on_the_chest", "second_paddle_taken",
    "paddles_firmly_on_chest", "both_paddle_buttons_pressed", "shock_delivered_on_screen",
    "paddles_removed_after_shock",
)
# Object class most directly involved in each action (None when several are).
ACTION_SUBJECT = {
    "gel_applied": "learner_hand",
    "first_paddle_taken": "paddle_apical",
    "first_paddle_firmly_on_the_chest": "paddle_apical",
    "second_paddle_taken": "paddle_sternal",
    "paddles_firmly_on_chest": None,
    "both_paddle_buttons_pressed": None,
    "shock_delivered_on_screen": "shock_symbol",
    "paddles_removed_after_shock": None,
}
ACTION_SUBJECTS = {
    "paddles_firmly_on_chest": ["paddle_apical", "paddle_sternal"],
    "both_paddle_buttons_pressed": ["paddle_apical", "paddle_sternal"],
    "paddles_removed_after_shock": ["paddle_apical", "paddle_sternal"],
}


def check_data_yaml(path) -> None:
    """Raise if a YOLO data.yaml does not carry the frozen class mapping."""
    import yaml
    data = yaml.safe_load(open(path, encoding="utf-8"))
    names = data["names"]
    names = [names[i] for i in range(len(names))] if isinstance(names, dict) else list(names)
    if tuple(names) != OBJECT_CLASSES:
        raise ValueError(f"{path}: class mapping {names} differs from frozen {OBJECT_CLASSES}")
