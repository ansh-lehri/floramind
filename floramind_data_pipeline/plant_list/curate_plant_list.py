"""Validate and curate the master FloraMind plant list."""

from __future__ import annotations

import argparse
import os
from collections import Counter

from utils import io as io_utils

ALLOWED_CATEGORIES = ['indoor', 'succulent', 'balcony', 'garden', 'tropical']
ALLOWED_REGIONS = [
    'global',
    'south_asia',
    'southeast_asia',
    'europe',
    'north_america',
    'australia',
]
DISTRIBUTION_TARGETS = {
    'global': 120,
    'south_asia': 16,
    'southeast_asia': 16,
    'europe': 16,
    'north_america': 16,
    'australia': 16,
}
REQUIRED_FIELDS = ['scientific_name', 'common_name', 'category', 'region']
EXPECTED_TOTAL = 198


class ValidationError(Exception):
    """Raised when the raw plant list fails validation."""


def validate_entry(entry: dict, index: int) -> None:
    """Validate one plant entry and raise on any fatal issue."""
    for field in REQUIRED_FIELDS:
        if field not in entry:
            raise ValidationError(
                f"Entry {index + 1} missing required field: {field}"
            )

    category = entry['category']
    if category not in ALLOWED_CATEGORIES:
        allowed = ', '.join(ALLOWED_CATEGORIES)
        raise ValidationError(
            f"Entry {index + 1} has invalid category '{category}'. "
            f"Allowed values: {allowed}"
        )

    region = entry['region']
    if region not in ALLOWED_REGIONS:
        allowed = ', '.join(ALLOWED_REGIONS)
        raise ValidationError(
            f"Entry {index + 1} has invalid region '{region}'. "
            f"Allowed values: {allowed}"
        )


def check_duplicates(plants: list[dict]) -> None:
    """Reject duplicate scientific names."""
    seen: dict[str, str] = {}
    for index, plant in enumerate(plants, start=1):
        scientific_name = plant['scientific_name']
        plant_ref = plant.get('plant_id', f'entry_{index:03d}')
        if scientific_name in seen:
            raise ValidationError(
                "Duplicate scientific name found: "
                f"{seen[scientific_name]} and {plant_ref} both have: {scientific_name}"
            )
        seen[scientific_name] = plant_ref


def assign_ids(plants: list[dict]) -> list[dict]:
    """Fill missing plant IDs while preserving any existing IDs."""
    used_ids = {
        plant['plant_id']
        for plant in plants
        if plant.get('plant_id')
    }
    available_ids = [
        f'plant_{index:03d}'
        for index in range(1, len(plants) + 1)
        if f'plant_{index:03d}' not in used_ids
    ]

    next_available = iter(available_ids)
    for plant in plants:
        if not plant.get('plant_id'):
            try:
                plant['plant_id'] = next(next_available)
            except StopIteration as exc:
                raise ValidationError("Unable to assign plant IDs without gaps.") from exc

    return plants


def _format_distribution(counts: Counter[str]) -> str:
    return ', '.join(
        f"{region}={counts.get(region, 0)}"
        for region in ALLOWED_REGIONS
    )


def check_distribution(plants: list[dict], strict: bool = False) -> bool:
    """Warn or fail when the regional distribution is off target."""
    counts = Counter(plant['region'] for plant in plants)
    is_valid = counts == Counter(DISTRIBUTION_TARGETS)

    if not is_valid:
        print(
            "WARNING: Distribution mismatch. "
            f"Expected {_format_distribution(Counter(DISTRIBUTION_TARGETS))}; "
            f"got {_format_distribution(counts)}"
        )
        if strict:
            raise SystemExit(1)

    return is_valid


def curate(input_path: str, strict: bool = False) -> list[dict]:
    """Load, validate, enrich, and write the curated plant list."""
    plants = io_utils.load_json(input_path)
    if not isinstance(plants, list):
        raise ValidationError("Input JSON must be a list of plant entries.")

    total = len(plants)
    print(f"Validating {total} plants...")
    if total != EXPECTED_TOTAL:
        raise ValidationError(
            f"Expected exactly {EXPECTED_TOTAL} plants, got {total}"
        )

    for index, plant in enumerate(plants):
        validate_entry(plant, index)

    check_duplicates(plants)
    assign_ids(plants)

    for plant in plants:
        plant.setdefault('powo_verified', False)

    check_distribution(plants, strict=strict)

    output_dir = os.path.join(io_utils._PROJECT_ROOT, 'plant_list')
    output_path = os.path.join(output_dir, 'plant_list.json')
    os.makedirs(output_dir, exist_ok=True)
    io_utils.save_json(output_path, plants)

    distribution = Counter(plant['region'] for plant in plants)
    print(f"Distribution: {_format_distribution(distribution)}")
    print("Validation: PASSED")
    print("Written: plant_list/plant_list.json")
    return plants


def main() -> None:
    """Run the plant list curator CLI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, help='Path to raw plant JSON')
    parser.add_argument(
        '--strict',
        action='store_true',
        help='Fail when region distribution does not match targets',
    )
    args = parser.parse_args()

    try:
        curate(args.input, strict=args.strict)
    except ValidationError as exc:
        print(f"ERROR: {exc}")
        print("Validation: FAILED")
        raise SystemExit(1) from exc


if __name__ == '__main__':
    main()
