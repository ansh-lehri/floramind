import os

from recommender.subagents.image_inpaint.graph import get_image_inpaint_graph
from recommender.workflows.plant_recommendation_and_placement.schema import PlantRecommendationPlacementSchema
from recommender.subagents.image_inpaint.schema import PlantPotDesignStyleDefinition, PlantStyleDefinition, PotStyleDefinition
from langgraph.runtime import Runtime
from langchain_core.runnables import RunnableConfig

async def perform_image_inpainting(
        state: PlantRecommendationPlacementSchema,
        config: RunnableConfig,
        runtime: Runtime
):
    inpaint_graph = get_image_inpaint_graph()
    best_placement_slots = state.placement_slots.best_spots_for_placement
    zone_info = state.zone_info_data
    plant_placement_recommendations = state.plant_placement
    available_plants = state.plants_available

    primary_surfaces = zone_info.spatial_geometry.primary_surfaces
    spot_surface_metadata = {}
    for primary_surface in primary_surfaces:
        surface_name = primary_surface.surface_name
        surface_size = primary_surface.surface_size_cm

        placement_slots = best_placement_slots.get(primary_surface,[])
        for slot in placement_slots:
            spot_surface_metadata[(slot['x'],slot['y'])] = {
                "surface": surface_name,
                "surface_size": surface_size,
                "spot_description": slot["description"],
                "radius": slot["readius"]
            }

    plant_inplacement_style_definitions = {}
    for plant_placement_rec in plant_placement_recommendations.values():
        spot_id = plant_placement_rec["spot_id"]
        spot_id_split = spot_id.split("_")
        spot_coords = (spot_id_split[1], spot_id_split[2])
        recommended_plant_id = plant_placement_rec["recommended_plant_id"]

        plant_inplacement_style_definitions[spot_coords] = PlantPotDesignStyleDefinition(
            pot_style = PotStyleDefinition(
                pot_description = plant_placement_rec["recommended_pot_design"],
                pot_base_size = plant_placement_rec["recommended_pot_size"],
                pot_height = plant_placement_rec["recommended_pot_height"]
            ),
            plant_style = PlantStyleDefinition(
                plant_description = available_plants[recommended_plant_id]["plant_feature_description"],
                plant_leaf_width = available_plants[recommended_plant_id]["plant_leaf_width"],
                plant_height = available_plants[recommended_plant_id]["plant_height"]
            )
        )


    async for chunk in inpaint_graph.astream_events(
        {
            "user_image": state.image,
            "spot_surface_metadata": spot_surface_metadata,
            "plant_inplacement_style_definitions": plant_inplacement_style_definitions
        },
        {
            "configurable": {
                "inpainting_config": {
                    "output_dir": "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/recommender/outputs/inpaintings/",
                },
                "replicate_api_token": os.environ.get("REPLICATE_API_TOKEN")
            }
        },
        context = runtime.context
    ):
        pass