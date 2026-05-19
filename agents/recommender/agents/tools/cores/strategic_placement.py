# recommender/agents/tools/cores/strategic_placement.py
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import ZoneRequest
from recommender.subagents.placement_strategist.graph import get_plant_placement_graph
from recommender.agents.events import (
    PlacementStrategyStartedEvent,
    PlacementStrategyCompleteEvent,
    PlacementStrategyErrorEvent,
)

async def core_get_plant_pot_recommendation_for_spots(
    user_query: str,
    world_model: WorldModel,
    interaction: InteractionState,
    session_context: dict,
    context,
) -> dict:
    current_zone_info = ZoneRequest.model_validate(interaction.current_zone)
    current_zone_id = current_zone_info.zone_id
    plants_available = world_model.plant_candidates[current_zone_id]
    placement_slots = world_model.placement_slots[current_zone_id]["best_spots_for_placement"]

    slot_count = sum(len(v) for v in placement_slots.values()) if isinstance(placement_slots, dict) else 0

    event_emitter = getattr(context, "event_emitter", None)
    if event_emitter:
        event_emitter.emit(
            PlacementStrategyStartedEvent(zone_id=current_zone_id, slot_count=slot_count),
            source_node="strategic_placement_core",
        )

    plant_placement_graph = get_plant_placement_graph()
    final_result = None
    async for event in plant_placement_graph.astream_events(
        {"user_query": user_query, "zone_info": current_zone_info,
         "placement_slots": placement_slots, "plants_available": plants_available},
        config={"session_context": session_context},
        context=context
    ):
        if event["event"] == "on_chain_end" and event["name"] == "LangGraph":
            final_result = event["data"]["output"]
            break

    if event_emitter:
        if final_result and not final_result.get("error"):
            plant_placement = final_result.get("plant_placement") or {}
            assignments = plant_placement.get("plant_spots", []) if isinstance(plant_placement, dict) else []
            event_emitter.emit(
                PlacementStrategyCompleteEvent(
                    zone_id=current_zone_id, assignments_count=len(assignments)
                ),
                source_node="strategic_placement_core",
            )
        else:
            error_msg = str(final_result.get("error", "No result")) if final_result else "No result"
            event_emitter.emit(
                PlacementStrategyErrorEvent(zone_id=current_zone_id, error_msg=error_msg),
                source_node="strategic_placement_core",
            )

    return final_result
