from langgraph.runtime import Runtime
from recommender.subagents.design_engine.schema import DesignEngineSchema, RuntimeContext, PlacementSlots

async def aggregate_spots_node(
    state: DesignEngineSchema,
    runtime: Runtime[RuntimeContext]
):
    """
    Merges the results of the micro and macro pipelines into a single PlacementSlots object.
    """
    micro = state.micro_placement_slots
    macro = state.macro_placement_slots

    # Initialize empty dictionaries for the final merge
    final_possible_areas = {}
    final_available_slots = {}
    final_best_spots = {}

    # 1. Safely merge Micro spots if they exist
    if micro:
        if micro.possible_areas: final_possible_areas.update(micro.possible_areas)
        if micro.available_slots_per_surface: final_available_slots.update(micro.available_slots_per_surface)
        if micro.best_spots_for_placement: final_best_spots.update(micro.best_spots_for_placement)

    # 2. Safely merge Macro spots if they exist
    if macro:
        if macro.possible_areas: final_possible_areas.update(macro.possible_areas)
        if macro.available_slots_per_surface: final_available_slots.update(macro.available_slots_per_surface)
        if macro.best_spots_for_placement: final_best_spots.update(macro.best_spots_for_placement)

    # 3. Create the final unified object expected by downstream subagents
    final_placement_slots = PlacementSlots(
        possible_areas=final_possible_areas if final_possible_areas else None,
        available_slots_per_surface=final_available_slots if final_available_slots else None,
        best_spots_for_placement=final_best_spots if final_best_spots else None
    )

    return {"placement_slots": final_placement_slots}