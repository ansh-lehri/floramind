from typing import Dict, Tuple
import json

def prepare_llm_batch_input(
    images_marked_for_space: Dict[str, Dict]
) -> Tuple[Dict, Dict[int, str]]:
    """
    Convert zone data to LLM-compatible format.
    
    Returns:
        (metadata_dict, image_index_to_path_dict)
    """
    
    metadata = {
        "task": "spatial_validation_and_quality_scoring",
        "zones": []
    }
    
    image_index_to_path = {}
    
    for image_index, (zone_id, data) in enumerate(images_marked_for_space.items()):
        
        zone_obj = data['zones']
        image_index_to_path[image_index] = data['image_path']
        
        zone_entry = {
            "zone_id": zone_id,
            "image_index": image_index,
            "zone_label": zone_obj.user_label,
            "linked_image_index": zone_obj.linked_image_index,
            "surfaces": []
        }
        
        for surface in zone_obj.spatial_geometry.primary_surfaces:
            grid_points = data['primary_surface_grid_points_map'].get(surface.surface_name, [])
            
            candidate_spots = [
                {
                    "circle_id": data['grid_point_slot_id_map'][coords],
                    "coords": [coords[0], coords[1]]
                }
                for coords in grid_points
                if coords in data['grid_point_slot_id_map']
            ]
            
            surface_entry = {
                "surface_id": f"{zone_id}_{surface.surface_name.lower().replace(' ', '_')}",
                "surface_name": surface.surface_name,
                "archetype": getattr(surface.archetype, 'value', str(surface.archetype)),
                "bbox": list(surface.surface_bounding_box),
                "candidate_spots": candidate_spots,
                "spatial_reasoning": surface.spatial_reasoning,
                "surface_features": surface.surface_features
            }
            
            zone_entry["surfaces"].append(surface_entry)
        
        zone_entry["light_context"] = {
            "brightness_level": getattr(zone_obj.light_context.brightness_level, 'value', str(zone_obj.light_context.brightness_level)),
            "direct_indirect": getattr(zone_obj.light_context.direct_indirect, 'value', str(zone_obj.light_context.direct_indirect)),
            "hours_of_direct_sun": getattr(zone_obj.light_context.hours_of_direct_sun, 'value', str(zone_obj.light_context.hours_of_direct_sun)),
            "natural_vs_artificial": zone_obj.light_context.natural_vs_artificial
        }
        
        zone_entry["safety_context"] = {
            "pets_present": getattr(zone_obj.zone_safety.pets_present, 'value', None) if zone_obj.zone_safety else None,
            "kids_present": getattr(zone_obj.zone_safety.kids_present, 'value', None) if zone_obj.zone_safety else None
        }
        
        zone_entry["space_context"] = {
            "room_label": zone_obj.space_context.room_label,
            "room_scale": zone_obj.space_context.room_scale
        }
        
        metadata["zones"].append(zone_entry)
    
    return metadata, image_index_to_path