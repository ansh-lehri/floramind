import cv2
import numpy as np

from recommender.subagents.design_engine.services.macro_surface_spots_objects_relative_pos import calculate_spot_relativity

# ==========================================
# MODULE 1: PHYSICS & SCALE
# ==========================================
def _calculate_scale_and_depth(depth_map, surface_bbox, surface_size_cm):
    sx_min, sy_min, sx_max, sy_max = map(int, surface_bbox)
    surface_width_px = sx_max - sx_min
    px_per_cm = surface_width_px / surface_size_cm if surface_size_cm > 0 else 1.0
    
    surface_roi = depth_map[sy_min:sy_max, sx_min:sx_max]
    surface_depth = np.median(surface_roi) if surface_roi.size > 0 else 0
    return px_per_cm, surface_depth

# ==========================================
# MODULE 2: THE "PUSH" (Functional Shadows)
# ==========================================
def _build_physical_safe_canvas(image_shape, depth_map, surface_bbox, object_bboxes, surface_depth, px_per_cm):
    h, w = image_shape[:2]
    sx_min, sy_min, sx_max, sy_max = map(int, surface_bbox)
    
    surface_canvas = np.zeros((h, w), dtype=np.uint8)
    cv2.rectangle(surface_canvas, (sx_min, sy_min), (sx_max, sy_max), 255, -1)
    
    obstacle_canvas = np.zeros((h, w), dtype=np.uint8)
    depth_tolerance = 30 
    
    for obj in object_bboxes:
        ox_min, oy_min, ox_max, oy_max = map(int, obj['box'])
        c_type = obj.get('clearance_type', 'RADIAL')
        
        obj_roi = depth_map[oy_min:oy_max, ox_min:ox_max]
        if obj_roi.size == 0 or abs(np.median(obj_roi) - surface_depth) > depth_tolerance:
            continue
            
        temp_canvas = np.zeros((h, w), dtype=np.uint8)
        cv2.rectangle(temp_canvas, (ox_min, oy_min), (ox_max, oy_max), 255, -1)
        
        if c_type == 'PERIMETER':
            exclusion_mask = temp_canvas 
        elif c_type == 'RADIAL':
            buffer_px = int(10.0 * px_per_cm)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(1, buffer_px*2), max(1, buffer_px*2)))
            exclusion_mask = cv2.dilate(temp_canvas, kernel)
        elif c_type == 'FRONTAL_ACCESS':
            buffer_px = int(15.0 * px_per_cm)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(1, buffer_px*2), max(1, buffer_px*2)))
            exclusion_mask = cv2.dilate(temp_canvas, kernel)
            cv2.rectangle(exclusion_mask, (ox_min, oy_max), (ox_max, h), 255, -1)
            
        obstacle_canvas = cv2.bitwise_or(obstacle_canvas, exclusion_mask)
        
    return cv2.bitwise_and(surface_canvas, cv2.bitwise_not(obstacle_canvas))

# ==========================================
# MODULE 3: THE "PULL" (Aesthetic Gravity)
# ==========================================
def _build_aesthetic_gravity_map(image_shape, anchor_ids, object_bboxes, px_per_cm, surface_bbox):
    h, w = image_shape[:2]
    
    # --- THE FINALIZED 3-WALL RULE ---
    if not anchor_ids:
        wall_mask = np.ones((h, w), dtype=np.uint8) * 255
        sx_min, sy_min, sx_max, sy_max = map(int, surface_bbox)
        
        # Magnetize Top, Left, Right edges. Leave Bottom empty.
        cv2.line(wall_mask, (sx_min, sy_min), (sx_max, sy_min), 0, 1) # Top
        cv2.line(wall_mask, (sx_min, sy_min), (sx_min, sy_max), 0, 1) # Left
        cv2.line(wall_mask, (sx_max, sy_min), (sx_max, sy_max), 0, 1) # Right
        
        dist_from_walls = cv2.distanceTransform(wall_mask, cv2.DIST_L2, 5)
        _, max_dist, _, _ = cv2.minMaxLoc(dist_from_walls)
        
        if max_dist > 0:
            normalized_dist = dist_from_walls / max_dist
            inverted_dist = 1.0 - normalized_dist
            gravity_canvas = 0.1 + (0.9 * inverted_dist)
        else:
            gravity_canvas = np.full((h, w), 0.1, dtype=np.float32)
            
        return np.clip(gravity_canvas, 0.1, 1.0)
    # ---------------------------------------------
        
    gravity_canvas = np.full((h, w), 0.1, dtype=np.float32)
    pull_radius_px = int(150.0 * px_per_cm) 
    
    anchor_boxes = [obj['box'] for obj in object_bboxes if obj.get('id') in anchor_ids]
    
    for box in anchor_boxes:
        ax_min, ay_min, ax_max, ay_max = map(int, box)
        temp_mask = np.zeros((h, w), dtype=np.float32)
        cv2.rectangle(temp_mask, (ax_min, ay_min), (ax_max, ay_max), 1.0, -1)
        
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (pull_radius_px, pull_radius_px))
        dilated = cv2.dilate(temp_mask, kernel)
        
        blur_size = max(1, pull_radius_px // 2)
        if blur_size % 2 == 0: blur_size += 1 
        smooth_gradient = cv2.GaussianBlur(dilated, (blur_size, blur_size), 0)
        
        gravity_canvas = cv2.add(gravity_canvas, smooth_gradient)
        
    return np.clip(gravity_canvas, 0.1, 1.0)

# ==========================================
# MODULE 4: EXTRACTION
# ==========================================
def _extract_placement_coordinates(safe_space_mask, gravity_map, target_qty, threshold_ratio, pot_sizes_cm, px_per_cm):
    STATIC_GAP_MULTIPLIER = 2.5
    SAFETY_MARGIN_CM = 2.0 
    
    h, w = safe_space_mask.shape
    cv2.rectangle(safe_space_mask, (0, 0), (w-1, h-1), 0, 1) # 1px safety border
    
    dist_transform = cv2.distanceTransform(safe_space_mask, cv2.DIST_L2, 5)
    combined_topography = cv2.multiply(dist_transform, gravity_map)
    
    spots = []
    baseline_score = None 
    
    while len(spots) < target_qty:
        _, max_val, _, max_loc = cv2.minMaxLoc(combined_topography)
        
        if max_val <= 0:
            break 
            
        if baseline_score is None:
            baseline_score = max_val 
        else:
            if max_val < (baseline_score * threshold_ratio):
                break 
                
        cx, cy = max_loc
        actual_clearance_cm = dist_transform[cy, cx] / px_per_cm
        
        fitted_pot_cm = None
        for pot_size in sorted(pot_sizes_cm, reverse=True):
            if (pot_size / 2.0) + SAFETY_MARGIN_CM <= actual_clearance_cm:
                fitted_pot_cm = pot_size
                break
                
        if not fitted_pot_cm:
            cv2.circle(combined_topography, (cx, cy), 5, 0, -1)
            continue 
            
        radius_px = int((fitted_pot_cm / 2.0) * px_per_cm)
        radius_cm = fitted_pot_cm / 2.0
        
        spots.append({
            "x": cx, 
            "y": cy, 
            "radius_px": radius_px, 
            "radius_cm": radius_cm,
            "pot_size_cm": fitted_pot_cm
        })
        
        exclusion_radius_px = int(radius_px * STATIC_GAP_MULTIPLIER)
        cv2.circle(combined_topography, (cx, cy), exclusion_radius_px, 0, -1)
        cv2.circle(dist_transform, (cx, cy), exclusion_radius_px, 0, -1)
        
    return spots




def get_spots_for_plant_placement(
        original_image,
        depth_image_map,
        surface_bbox,
        object_bboxes,
        anchor_object_ids,
        surface_size,
        pot_size_ranking,
        number_of_plants,
        secondary_placement_threshold
    ):
    
    px_per_cm, surface_depth = _calculate_scale_and_depth(depth_image_map, surface_bbox, surface_size)
    
    safe_space_mask = _build_physical_safe_canvas(
        original_image.shape, depth_image_map, surface_bbox, object_bboxes, surface_depth, px_per_cm
    )
    
    gravity_map = _build_aesthetic_gravity_map(
        original_image.shape, anchor_object_ids, object_bboxes, px_per_cm, surface_bbox
    )
    
    final_spots = _extract_placement_coordinates(
        safe_space_mask, gravity_map, 
        number_of_plants, secondary_placement_threshold, 
        pot_size_ranking, px_per_cm
    )

    semantic_pos_spots = calculate_spot_relativity(
        final_spots,
        surface_bbox,
        object_bboxes
    )

    best_spots_for_placement = []
    for semantic_pos_spot in semantic_pos_spots:
        best_spots_for_placement.append({
            **semantic_pos_spot,
            'zone_id': [semantic_pos_spot['x'],semantic_pos_spot['y']],
            'radius': semantic_pos_spot['radius_cm']
        })


    return best_spots_for_placement