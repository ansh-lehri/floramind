import os, replicate, json

from recommender.graph_schema import ImageRecord, ImageSchema
from recommender.subagents.design_engine.schema import DesignEngineSchema, RuntimeContext, PlacementSlots
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, GlobalConstraints, ZoneRequest, DetectedSurface
from recommender.subagents.design_engine.services.available_areas_coordinates import get_available_areas_coordinates
from langgraph.runtime import Runtime
from recommender.subagents.design_engine.utils.get_image import get_image_to_system
from recommender.agents.events import DesignAreasFoundEvent


async def get_possible_area_for_plants(
        state: DesignEngineSchema,
        runtime: Runtime[RuntimeContext]
):
    
    image_data: ImageSchema = state.image

    original_image_data: ImageRecord | None = image_data.original_image
    depth_image_data: ImageRecord | None = image_data.depth_image

    if original_image_data is None:
        # Log error or return error via callback or something
        raise ValueError("Original image or Depth image data is missing in the state.")
    
    if depth_image_data is None:
        pass # get depth image of original image
    
    image_source, image_path = original_image_data.image_source, original_image_data.image_path
    depth_image_source, depth_image_path = depth_image_data.image_source, depth_image_data.image_path

    image_local_path = await get_image_to_system(
        image_source, image_path
    )

    depth_image_local_path = await get_image_to_system(
        depth_image_source, depth_image_path
    )
    # perform ground-sam to get bounding boxes

    zone_info: ZoneRequest = state.zone_info

    detected_surfaces_for_placement: DetectedSurface = zone_info.spatial_geometry.primary_surfaces

    # surface_names = [(detected_surface.surface_name).replace("_"," ") for detected_surface in detected_surfaces_for_placement]

    # detected_objects = await replicate.async_run(
    #     "franz-biz/yolo-world-xl:fd1305d3fc19e81540542f51c2530cf8f393e28cc6ff4976337c3e2b75c7c292",
    #     input={
    #         "input_media": open(image_local_path, "rb"),
    #         "class_names": ", ".join(surface_name for surface_name in surface_names),
    #         "score_thr": 0.05,
    #         "return_json": True
    #     }
    # )

    # detected_objects_json = json.loads(detected_objects["json_str"])
    object_bboxes = state.objects_bboxes
    bounding_boxes = []

    for _, detected_object in object_bboxes.items():
        bounding_boxes.append(
            {
                'box': [detected_object['x0'],detected_object['y0'],detected_object['x1'],detected_object['y1']],
                'label': detected_object['cls'],
                'score': detected_object['score']
            }
        )

    # items = grounded_sam_response.get('json_data', {}).get('mask', [])
    # for item in items:
    #     if 'box' in item.keys():
    #         bounding_boxes.append(item)

    possible_areas_coordinates = get_available_areas_coordinates(
        image_path = image_local_path,
        depth_image_path = depth_image_local_path,
        bounding_boxes = bounding_boxes,
        max_areas_per_surface = 5
    )

    event_emitter = getattr(runtime.context, "event_emitter", None)
    if event_emitter:
        surface_count = len(possible_areas_coordinates) if isinstance(possible_areas_coordinates, dict) else 0
        total_area_count = sum(len(v) for v in possible_areas_coordinates.values()) if isinstance(possible_areas_coordinates, dict) else 0
        event_emitter.emit(
            DesignAreasFoundEvent(
                zone_id=state.zone_info.zone_id,
                surface_count=surface_count,
                total_available_area_count=total_area_count,
            ),
            source_node="get_possible_area_for_plants",
        )

    return {
        "micro_placement_slots": PlacementSlots(
            possible_areas = possible_areas_coordinates
        )
    }





