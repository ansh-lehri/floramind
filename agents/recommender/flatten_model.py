from __future__ import annotations

from recommender.data_schemas_enums.enums import *
from recommender.data_schemas_enums.user_schema  import MultiZoneExtractionResult


from typing import Any, get_args, get_origin, Union
from pydantic import BaseModel

result = MultiZoneExtractionResult(
    intent=[QueryIntent.RECOMMENDATION],
    reasoning=(
        "The user is asking for plant recommendations for two different zones: "
        "a bathroom and a south-facing bedroom. Image 0 is linked to the bedroom, "
        "so visual grounding will be performed for that zone."
    ),
    global_constraints=None,
    zones=[
        {
            "zone_id": "bathroom_1",
            "user_label": "bathroom",
            "linked_image_index": None,
            "space_context": {
                "room_label": "bathroom",
                "room_scale": None,
                "layout_shape": None
            },
            "spatial_geometry": None,
            "light_context": None,
            "zone_environment": {
                "environment_type": EnvironmentTypeEnum.INDOOR,
                "humidity_hints": None,
                "wind_exposure_hints": None
            },
            "usage_context": None,
            "style_context": None,
            "plant_preferences": {
                "plant_size_preference": None,
                "leaf_size_preference": None,
                "growth_habit_preference": None,
                "flowering_preference": None,
                "fragrance_preference": FragrancePrefEnum.NO_SMELL,
                "plant_aesthetic_preference": None,
                "user_prefered_plants": ["fern"]
            },
            "zone_safety": None,
            "quantity_preference": {
                "plant_count_preference": None
            }
        },
        {
            "zone_id": "bedroom_1",
            "user_label": "south-facing bedroom",
            "linked_image_index": 1,
            "space_context": {
                "room_label": "bedroom",
                "room_scale": None,
                "layout_shape": None
            },
            "spatial_geometry": None,
            "light_context": {
                "natural_vs_artificial": None,
                "direct_indirect": DirectIndirectEnum.DIRECT,
                "brightness_level": BrightnessEnum.HIGH,
                "hours_of_direct_sun": None,
                "light_direction": None,
                "shadow_hardness": None,
                "glare_risk": None
            },
            "zone_environment": {
                "environment_type": EnvironmentTypeEnum.INDOOR,
                "humidity_hints": None,
                "wind_exposure_hints": None
            },
            "usage_context": None,
            "style_context": None,
            "plant_preferences": {
                "plant_size_preference": None,
                "leaf_size_preference": None,
                "growth_habit_preference": None,
                "flowering_preference": None,
                "fragrance_preference": FragrancePrefEnum.NO_SMELL,
                "plant_aesthetic_preference": None,
                "user_prefered_plants": ["cactus"]
            },
            "zone_safety": None,
            "quantity_preference": {
                "plant_count_preference": None
            }
        }
    ]
)


NoneType = type(None)

def _unwrap_optional(t: Any) -> Any | None:
    """If t is Optional[X] / Union[X, None], return X else None."""
    origin = get_origin(t)
    if origin is Union:
        args = [a for a in get_args(t) if a is not NoneType]
        if len(args) == 1:
            return args[0]
    return None

def _is_basemodel_type(t: Any) -> bool:
    try:
        return isinstance(t, type) and issubclass(t, BaseModel)
    except TypeError:
        return False

def fill_field_defaults(model: BaseModel) -> BaseModel:
    """
    1) If Optional[SubModel] is None -> instantiate SubModel() so Field defaults apply.
    2) Recurse into existing submodels / lists of submodels.
    3) Leaves primitives/enums as-is (does NOT invent values).
    """
    updates: dict[str, Any] = {}

    for name, field in model.model_fields.items():
        ann = field.annotation
        val = getattr(model, name)

        inner = _unwrap_optional(ann)

        # Optional[SubModel] + None => create SubModel() (Field defaults apply)
        if val is None and inner is not None and _is_basemodel_type(inner):
            child = inner()  # <-- Field(default=...) and default_factory run here
            updates[name] = fill_field_defaults(child)

        # Already a submodel => recurse
        elif isinstance(val, BaseModel):
            updates[name] = fill_field_defaults(val)

        # List items: recurse if items are submodels
        elif isinstance(val, list):
            new_list = []
            for item in val:
                if isinstance(item, BaseModel):
                    new_list.append(fill_field_defaults(item))
                else:
                    new_list.append(item)
            updates[name] = new_list

        # Anything else -> keep as-is
        else:
            updates[name] = val

    # Re-validate to ensure types are consistent
    return model.__class__.model_validate(updates)


def flatten_to_leaf_kv(data: dict) -> dict:
    """
    Recursively flatten a nested dict, keeping ONLY leaf key-value pairs.
    Parent keys are discarded.
    """
    flat = {}

    def _walk(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        else:
            # non-dict value at leaf is handled by caller
            pass

    def _walk_with_keys(obj):
        for k, v in obj.items():
            if isinstance(v, dict):
                _walk_with_keys(v)
            else:
                flat[k] = v

    _walk_with_keys(data)
    return flat



print(type(result))

result_filled = fill_field_defaults(result)                 # apply Field defaults
dump = result_filled.model_dump(mode="json", exclude_none=False)
print(dump)

gl = flatten_to_leaf_kv(dump['global_constraints'])
print()
print(gl)

for zone in dump['zones']:
    zone_fl = flatten_to_leaf_kv(zone)
    print()
    print(zone_fl)


    

# print(result.model_dump())