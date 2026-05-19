from recommender.subagents.design_engine.schema import DesignEngineSchema, RuntimeContext
from recommender.subagents.design_engine.services.best_spots_selection import SpotSelector
from recommender.data_schemas_enums.user_schema import *
from recommender.subagents.design_engine.services.spots_objects_relative_pos import calculate_spot_relativity
from langgraph.runtime import Runtime
from recommender.agents.events import DesignSlotsBestEvent

def merge_descriptions(A, B):
    for key, b_items in B.items():
        if key not in A:
            continue
        # Build a lookup from zone_id -> description for B's items
        desc_map = {item['zone_id']: item['description'] for item in b_items}
        # Assign descriptions to matching A items
        for item in A[key]:
            if item['zone_id'] in desc_map:
                item['description'] = desc_map[item['zone_id']]
    return A


async def get_best_placement_slots(
    state: DesignEngineSchema,
    runtime: Runtime[RuntimeContext]
) -> DesignEngineSchema:
    
    available_surfaces_in_zone_data: dict = state.available_surfaces_in_zone_data
    spots_available: dict = state.micro_placement_slots.available_slots_per_surface

    zone_info: ZoneRequest = state.zone_info

    max_slots_per_surface = {}
    for detected_surface in zone_info.spatial_geometry.primary_surfaces:
        surface_name = detected_surface.surface_name
        number_of_plants_possible_to_keep = detected_surface.number_of_plants_possible_to_keep
        max_slots_per_surface[surface_name] = number_of_plants_possible_to_keep


    best_spot_selector = SpotSelector(
        obj_confidence_threshold = 1.5
    )

    best_spots = best_spot_selector.select_best_spots(
        all_spots_data = spots_available,
        surfaces_data = available_surfaces_in_zone_data,
        target_counts = max_slots_per_surface,
        style = zone_info.style_context.design_archetype.value
    )

    best_spots_relative_position_to_objects = calculate_spot_relativity(
        spots = best_spots,
        surfaces = available_surfaces_in_zone_data
    )

    best_spots = merge_descriptions(best_spots, best_spots_relative_position_to_objects)

    event_emitter = getattr(runtime.context, "event_emitter", None)
    if event_emitter:
        best_slot_count = sum(len(v) for v in best_spots.values()) if isinstance(best_spots, dict) else 0
        event_emitter.emit(
            DesignSlotsBestEvent(zone_id=state.zone_info.zone_id, best_slot_count=best_slot_count),
            source_node="get_best_placement_slots",
        )

    state.micro_placement_slots.best_spots_for_placement = best_spots

    return state




    