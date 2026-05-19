# recommender/agents/tools/cores/inpaint.py
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import ZoneRequest
from recommender.subagents.image_inpaint.graph import get_image_inpaint_graph
from recommender.subagents.image_inpaint.schema import PlantPotDesignStyleDefinition, PlantStyleDefinition, PotStyleDefinition
from recommender.agents.events import InpaintStartedEvent, InpaintCompleteEvent, InpaintErrorEvent

async def core_perform_inpaint(
    user_query: str,
    world_model: WorldModel,
    interaction: InteractionState,
    session_context: dict,
    context,
) -> dict:
    current_zone_info = ZoneRequest.model_validate(interaction.current_zone)
    current_zone_id = current_zone_info.zone_id
    current_zone_image = world_model.images.get(current_zone_info.linked_image_index)
    plants_available = world_model.plant_candidates[current_zone_id]
    placement_slots_for_zone = world_model.placement_slots[current_zone_id]
    plant_placement_recommendations = world_model.plant_placement[current_zone_id]
    best_placement_slots = placement_slots_for_zone["best_spots_for_placement"]

    spot_surface_metadata = {}
    for surface in current_zone_info.spatial_geometry.primary_surfaces:
        for slot in best_placement_slots.get(surface.surface_name, {}):
            spot_surface_metadata[(slot['x'], slot['y'])] = {
                "surface": surface.surface_name,
                "surface_size": surface.surface_size_cm,
                "spot_description": slot["description"],
                "radius": slot["radius"]
            }

    plant_inplacement_style_definitions = {}
    for rec in plant_placement_recommendations['plant_spots']:
        spot_id_split = rec["spot_id"].split("_")
        spot_coords = (spot_id_split[1], spot_id_split[2])
        plant = plants_available[rec["recommended_plant_id"]]
        plant_inplacement_style_definitions[spot_coords] = PlantPotDesignStyleDefinition(
            pot_style=PotStyleDefinition(
                pot_description=rec["recommended_pot_design"],
                pot_base_size=float(rec["recommended_pot_size"].split("_")[0]),
                pot_height=float(rec["recommended_pot_height"].split("_")[0])
            ),
            plant_style=PlantStyleDefinition(
                plant_description=plant.get("plant_feature_description", ""),
                plant_leaf_width=float(plant.get("plant_leaf_width", 25)),
                plant_height=float(plant.get("plant_height", 40))
            )
        )

    spot_count = len(spot_surface_metadata)
    event_emitter = getattr(context, "event_emitter", None)
    if event_emitter:
        event_emitter.emit(
            InpaintStartedEvent(zone_id=current_zone_id, spot_count=spot_count),
            source_node="inpaint_core",
        )

    image_inpaint_graph = get_image_inpaint_graph()
    final_result = None
    async for event in image_inpaint_graph.astream_events(
        {"user_image": current_zone_image, "spot_surface_metadata": spot_surface_metadata,
         "plant_inplacement_style_definitions": plant_inplacement_style_definitions},
        config={"session_context": session_context},
        context=context
    ):
        if event["event"] == "on_chain_end" and event["name"] == "LangGraph":
            final_result = event["data"]["output"]
            break

    if event_emitter:
        if final_result and not final_result.get("error"):
            event_emitter.emit(
                InpaintCompleteEvent(zone_id=current_zone_id, spots_rendered=spot_count),
                source_node="inpaint_core",
            )
        else:
            error_msg = str(final_result.get("error", "No result")) if final_result else "No result"
            event_emitter.emit(
                InpaintErrorEvent(zone_id=current_zone_id, error_msg=error_msg),
                source_node="inpaint_core",
            )

    return final_result
