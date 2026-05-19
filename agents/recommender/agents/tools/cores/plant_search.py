# recommender/agents/tools/cores/plant_search.py
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, ZoneRequest
from recommender.subagents.plant_search.graph import get_plant_search_graph
from recommender.agents.events import PlantSearchStartedEvent, PlantSearchCompleteEvent, PlantSearchErrorEvent

async def core_get_plants_inventory(
    user_query: str,
    world_model: WorldModel,
    interaction: InteractionState,
    session_context: dict,
    context,
) -> dict:
    current_zone_info = ZoneRequest.model_validate(interaction.current_zone)
    zone_id = current_zone_info.zone_id
    current_extraction = world_model.current_extraction
    multi_zone_extraction_result = MultiZoneExtractionResult.model_validate(current_extraction)
    global_constraints_info = multi_zone_extraction_result.global_constraints or {}

    event_emitter = getattr(context, "event_emitter", None)
    if event_emitter:
        event_emitter.emit(
            PlantSearchStartedEvent(zone_id=zone_id),
            source_node="plant_search_core",
        )

    plant_inventory_graph = get_plant_search_graph()
    final_result = None
    async for event in plant_inventory_graph.astream_events(
        {"user_query": user_query, "zone_info": current_zone_info, "global_info": global_constraints_info},
        config={"session_context": session_context},
        context=context
    ):
        if event["event"] == "on_chain_end" and event["name"] == "LangGraph":
            final_result = event["data"]["output"]
            break

    if event_emitter:
        if final_result and not final_result.get("error"):
            plants = final_result.get("plants_inventory") or {}
            event_emitter.emit(
                PlantSearchCompleteEvent(zone_id=zone_id, plant_count=len(plants)),
                source_node="plant_search_core",
            )
        else:
            error_msg = str(final_result.get("error", "No result")) if final_result else "No result"
            event_emitter.emit(
                PlantSearchErrorEvent(zone_id=zone_id, error_msg=error_msg),
                source_node="plant_search_core",
            )

    return final_result  # caller handles error checking
