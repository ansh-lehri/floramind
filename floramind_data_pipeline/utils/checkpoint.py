"""Checkpoint system — resume-safe progress tracking."""

import json
import os

from utils import io as _io


def _checkpoint_path(component_name: str) -> str:
    return os.path.join(_io._PROJECT_ROOT, component_name, 'checkpoint.json')


def load_checkpoint(component_name: str) -> set[str]:
    """Load checkpoint for component. Returns set of completed plant_ids."""
    path = _checkpoint_path(component_name)
    if not os.path.exists(path):
        return set()
    with open(path, 'r', encoding='utf-8') as f:
        return set(json.load(f))


def save_checkpoint(component_name: str, completed_ids: set[str]) -> None:
    """Overwrite checkpoint file with current completed set."""
    path = _checkpoint_path(component_name)
    _io.save_json(path, sorted(completed_ids))


def is_completed(plant_id: str, component_name: str) -> bool:
    """Check if plant_id is in checkpoint. Loads from disk each call."""
    return plant_id in load_checkpoint(component_name)


def mark_completed(plant_id: str, component_name: str) -> None:
    """Add plant_id to checkpoint and immediately save to disk."""
    completed = load_checkpoint(component_name)
    completed.add(plant_id)
    save_checkpoint(component_name, completed)
