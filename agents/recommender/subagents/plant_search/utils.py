from __future__ import annotations

from recommender.data_schemas_enums.enums import *
from recommender.data_schemas_enums.user_schema  import MultiZoneExtractionResult


from typing import Any, get_args, get_origin, Union
from pydantic import BaseModel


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


def flatten_user_requirement_schema(schema):
    schema_filled = fill_field_defaults(schema)
    schema_dump = schema_filled.model_dump(mode="json", exclude_none=False)

    flatten_schema = {}
    flatten_schema['global_constraints'] = flatten_to_leaf_kv(schema_dump['global_constraints'])
    flatten_schema['zones'] = []
    for zone in schema_dump['zones']:
        flatten_schema['zones'].append(flatten_to_leaf_kv(zone))

    flatten_schema['intent'] = schema_dump['intent']
    flatten_schema['reasoning'] = schema_dump['reasoning']

    return flatten_schema
    

def flatten_basemodel(model: BaseModel) -> dict:
    """Flatten any nested BaseModel to leaf key-value pairs."""
    filled = fill_field_defaults(model)
    return flatten_to_leaf_kv(filled.model_dump(mode="json", exclude_none=False))