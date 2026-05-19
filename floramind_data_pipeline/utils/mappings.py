"""Field mappings — Trefle light, Perenual watering/care."""

from enums import LIGHT_ENUMS


def map_trefle_light(value: float | None) -> tuple[str | None, str | None]:
    """Map Trefle light (0-10) to FloraMind brightness enums.
    Returns (light_min, light_max). light_min is one step below light_max."""
    if value is None:
        return (None, None)

    value = float(value)
    if value <= 2:
        idx = 0
    elif value <= 4:
        idx = 1
    elif value <= 6:
        idx = 2
    elif value <= 8:
        idx = 3
    else:
        idx = 4

    light_max = LIGHT_ENUMS[idx]
    light_min = LIGHT_ENUMS[max(0, idx - 1)]
    return (light_min, light_max)


_WATERING_MAP = {
    'minimum': 'Low',
    'average': 'Medium',
    'frequent': 'High',
}


def map_perenual_watering(watering: str | None) -> str | None:
    """Map Perenual watering string to Low/Medium/High. Case-insensitive."""
    if watering is None:
        return None
    return _WATERING_MAP.get(watering.lower().strip())


_CARE_MAP = {
    'easy': 'Low',
    'moderate': 'Medium',
    'heavy': 'High',
}


def map_perenual_care(care_level: str | None) -> str | None:
    """Map Perenual care level to Low/Medium/High. Case-insensitive."""
    if care_level is None:
        return None
    return _CARE_MAP.get(care_level.lower().strip())
