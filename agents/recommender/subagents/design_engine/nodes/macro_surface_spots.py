import cv2
import numpy as np

from langgraph.runtime import Runtime
from recommender.graph_schema import ImageRecord, ImageSchema
from recommender.subagents.design_engine.schema import DesignEngineSchema, RuntimeContext, PlacementSlots
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, GlobalConstraints, ZoneRequest, DetectedSurface, PhysicalObstacle
from recommender.subagents.design_engine.services.available_areas_coordinates import get_available_areas_coordinates
from recommender.subagents.design_engine.utils.get_image import get_image_to_system
from recommender.agents.events import DesignAreasFoundEvent
from recommender.subagents.design_engine.services.macro_surface_spots import get_spots_for_plant_placement



async def get_macro_surface_spots(
    state: DesignEngineSchema,
    runtime: Runtime[RuntimeContext]
):
    
    zone_info: ZoneRequest = state.macro_zone_info
    object_bboxes = state.objects_bboxes
    available_surfaces_in_zone_data = state.available_surfaces_in_zone_data

    image: ImageSchema = state.image
    original_image_record: ImageRecord = image.original_image
    depth_image_record: ImageRecord = image.depth_image

    original_image = cv2.imread(original_image_record.image_path)
    depth_image_map = cv2.imread(depth_image_record.image_path, cv2.IMREAD_GRAYSCALE)

    height, width = original_image.shape[:2]
    if depth_image_map.shape[:2] != (height, width):
        depth_image_map = cv2.resize(depth_image_map, (width, height), interpolation=cv2.INTER_NEAREST)
    
    best_spots_for_placement = {}

    for primary_surface in zone_info.spatial_geometry.primary_surfaces:
        surface_name = primary_surface.surface_name
        surface_obstacles = primary_surface.surface_objects
        surface_size = primary_surface.surface_size_cm
        pot_size_ranking = primary_surface.pot_size_ranking
        number_of_plants = primary_surface.number_of_plants_possible_to_keep

        anchor_object_ids = []
        surface_bbox = []
        surface_objects_bbox = {}

        for surface_data in available_surfaces_in_zone_data:
            if surface_data['label'] == surface_name:
                surface_bbox = surface_data["box"]
                surface_objects_bbox: dict = surface_data["surface_objects"]
                break

        if surface_bbox == []:
            print(f"Skipping surface {surface_name} has no bbox available.")
            continue
        
        object_bboxes = []
        for surface_object, surface_object_bbox in surface_objects_bbox.items():
            clearance_type = "RADIAL"
            is_anchor = False
            for surface_obstacle in surface_obstacles:
                if surface_obstacle.object_name == surface_object:
                    clearance_type = surface_obstacle.clearance_type
                    is_anchor = surface_obstacle.is_anchor
                    break
            
            object_bboxes.append({
                "id": surface_object_bbox["detection_id"],
                "box": surface_object_bbox["box"],
                "clearance_type": clearance_type,
                "object_name": surface_object
            })

            if is_anchor:
                anchor_object_ids.append(surface_object_bbox["detection_id"])

        spots_available = get_spots_for_plant_placement(
            original_image,
            depth_image_map,
            surface_bbox,
            object_bboxes,
            anchor_object_ids,
            surface_size,
            pot_size_ranking,
            number_of_plants
        )

        best_spots_for_placement[primary_surface] = spots_available


        return {
            "macro_placement_slots": PlacementSlots(
                possible_areas = {}, 
                available_slots_per_surface = {},
                best_spots_for_placement = best_spots_for_placement
            )
        }




            


        