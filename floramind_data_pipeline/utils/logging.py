"""Pipeline logging — error log and conflict log (append-only)."""

import datetime
import os

from utils import io as _io


def _log_append(filename: str, entry: dict) -> None:
    """Append entry to a JSON log file in project root."""
    path = os.path.join(_io._PROJECT_ROOT, filename)
    if os.path.exists(path):
        data = _io.load_json(path)
    else:
        data = []
    data.append(entry)
    _io.save_json(path, data)


def log_error(component: str, plant_id: str, error: str) -> None:
    """Append error entry to error_log.json."""
    _log_append('error_log.json', {
        'component': component,
        'plant_id': plant_id,
        'error': error,
        'timestamp': datetime.datetime.utcnow().isoformat(),
    })


def log_conflict(plant_id: str, field: str, source_a: str, value_a,
                 source_b: str, value_b) -> None:
    """Append conflict entry to conflicts.json."""
    _log_append('conflicts.json', {
        'plant_id': plant_id,
        'field': field,
        'source_a': source_a,
        'value_a': value_a,
        'source_b': source_b,
        'value_b': value_b,
        'timestamp': datetime.datetime.utcnow().isoformat(),
    })
