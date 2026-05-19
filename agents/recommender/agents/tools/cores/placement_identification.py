# recommender/agents/tools/cores/placement_identification.py
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import ZoneRequest
from recommender.subagents.design_engine.graph import get_design_engine_graph
from recommender.utils.surface_objects_bbox import extract_surface_objects
from recommender.agents.events import (
    PlacementDetectionStartedEvent,
    PlacementDetectionCompleteEvent,
    PlacementDetectionErrorEvent,
)

async def core_perform_placement_identification(
    user_query: str,
    world_model: WorldModel,
    interaction: InteractionState,
    session_context: dict,
    context,
) -> dict:
    current_zone_info = ZoneRequest.model_validate(interaction.current_zone)
    zone_id = current_zone_info.zone_id
    images = world_model.images
    zone_image = images.get(current_zone_info.linked_image_index)
    objects_bbox = world_model.zones_surface_objects_bbox[current_zone_info.zone_id]
    primary_surfaces = [s.surface_name for s in current_zone_info.spatial_geometry.primary_surfaces]
    zone_surface_objects = extract_surface_objects(objects_bbox, primary_surfaces)

    event_emitter = getattr(context, "event_emitter", None)
    if event_emitter:
        event_emitter.emit(
            PlacementDetectionStartedEvent(zone_id=zone_id),
            source_node="placement_detection_core",
        )

    design_graph = get_design_engine_graph()
    final_result = None
    async for event in design_graph.astream_events(
        {"user_query": user_query, "zone_info": current_zone_info, "image": zone_image,
         "objects_bboxes": objects_bbox, "available_surfaces_in_zone_data": zone_surface_objects},
        config={"session_context": session_context},
        context=context
    ):
        if event["event"] == "on_chain_end" and event["name"] == "LangGraph":
            final_result = event["data"]["output"]
            break

    if event_emitter:
        if final_result and not final_result.get("error"):
            slots = final_result.get("placement_slots") or {}
            best_spots = getattr(slots, "best_spots_for_placement", {}) if hasattr(slots, "best_spots_for_placement") else (slots.get("best_spots_for_placement", {}) if isinstance(slots, dict) else {})
            slot_count = sum(len(v) for v in best_spots.values()) if best_spots else 0
            surface_count = len(best_spots) if best_spots else 0
            event_emitter.emit(
                PlacementDetectionCompleteEvent(
                    zone_id=zone_id, slot_count=slot_count, surface_count=surface_count
                ),
                source_node="placement_detection_core",
            )
        else:
            error_msg = str(final_result.get("error", "No result")) if final_result else "No result"
            event_emitter.emit(
                PlacementDetectionErrorEvent(zone_id=zone_id, error_msg=error_msg),
                source_node="placement_detection_core",
            )

    return final_result
