# import cv2
# import numpy as np
# from typing import Any, List, Dict

# # --- HELPER 1: PIXEL TO CM CONVERTER ---
# def estimate_real_world_size(label, width_px, spot_radius_px, surface_size_cm=None):
#     standard_widths_cm = {
#         'nightstand': 50, 'side table': 45, 'dining table': 120, 
#         'coffee table': 90, 'desk': 120, 'computer desk': 140, 
#         'office desk': 140, 'table': 100, 'shelf': 80, 
#         'counter': 60, 'bench': 120, 'stool': 40, 'cabinet': 90
#     }
    
#     ref_width_cm = None
#     if surface_size_cm is not None:
#         ref_width_cm = surface_size_cm
#     else:
#         for key, val in standard_widths_cm.items():
#             if key in label:
#                 ref_width_cm = val
#                 break
            
#     if ref_width_cm:
#         px_per_cm = width_px / ref_width_cm
#         if px_per_cm == 0: return None, None
#         return spot_radius_px / px_per_cm, ref_width_cm
#     return None, None

# # --- HELPER 2: FILTER NESTED BOXES (NEW) ---
# def filter_nested_boxes(boxes: List[Dict], overlap_threshold=0.85):
#     """
#     Removes larger bounding boxes if they contain a smaller box of the SAME label.
#     Keeps the smaller, more specific box.
#     """
#     n = len(boxes)
#     if n < 2: return boxes
    
#     # Store indices to remove
#     to_remove = set()
    
#     # Prepare data for easier comparison
#     box_data = []
#     for i, item in enumerate(boxes):
#         b = item['box']
#         area = (b[2] - b[0]) * (b[3] - b[1])
#         box_data.append({'idx': i, 'box': b, 'area': area, 'label': item.get('label', '').lower()})

#     # Sort by Area Ascending (Smallest -> Largest)
#     # This ensures we process specific/small boxes first
#     box_data.sort(key=lambda x: x['area'])

#     for i in range(n):
#         if box_data[i]['idx'] in to_remove: continue
#         small = box_data[i]
        
#         for j in range(i + 1, n):
#             if box_data[j]['idx'] in to_remove: continue
#             big = box_data[j]
            
#             # RULE 1: Must be same label
#             if small['label'] != big['label']: continue
            
#             # RULE 2: Calculate Overlap (Intersection over Small Area)
#             sx1, sy1, sx2, sy2 = small['box']
#             bx1, by1, bx2, by2 = big['box']
            
#             ix1 = max(sx1, bx1); iy1 = max(sy1, by1)
#             ix2 = min(sx2, bx2); iy2 = min(sy2, by2)
            
#             inter_w = max(0, ix2 - ix1)
#             inter_h = max(0, iy2 - iy1)
#             inter_area = inter_w * inter_h
            
#             # If the intersection covers > 85% of the SMALL box, 
#             # then the Small box is inside the Big box.
#             # We want to KEEP Small and REMOVE Big.
#             if inter_area >= (small['area'] * overlap_threshold):
#                 # print(f"Removing larger nested box for '{big['label']}' (kept smaller one)")
#                 to_remove.add(big['idx'])

#     return [boxes[i] for i in range(len(boxes)) if i not in to_remove]

# # --- MAIN FUNCTION ---
# def get_plant_coordinates(
#         image_path: str,
#         depth_image_path: str,
#         bounding_boxes: List[Dict[str, Any]],
#         surfaces_available: Dict[str, float] = None,
#         max_surfaces: int = 2,
#         max_areas_per_surface: int = 5,
#         padding_px=20,
#         shrink_factor=0.3
#     ):
    
#     # 1. Load Data
#     img = cv2.imread(image_path)
#     if img is None: raise ValueError(f"Could not load image at {image_path}")
#     depth_raw = cv2.imread(depth_image_path, cv2.IMREAD_GRAYSCALE)
#     if depth_raw is None: raise ValueError(f"Could not load depth map")

#     h, w = img.shape[:2]
#     depth_map = cv2.resize(depth_raw, (w, h), interpolation=cv2.INTER_LINEAR)
#     img_area = h * w
#     img_cx, img_cy = w / 2, h / 2

#     # --- STEP 1.5: DEDUPLICATE BOXES (NEW) ---
#     # Filter out big wrappers, keep small specific surfaces
#     cleaned_boxes = filter_nested_boxes(bounding_boxes)

#     # 2. Parse Candidates
#     candidates = []
#     architecture_labels = ['wall', 'floor', 'ceiling', 'background', 'window', 'door', 'carpet', 'rug']
#     target_labels = list(surfaces_available.keys()) if surfaces_available else None

#     for item in cleaned_boxes: # Use cleaned list
#         if 'box' not in item: continue
#         label = item.get('label', 'unknown').lower()
#         box = item['box']
        
#         if any(arch in label for arch in architecture_labels): continue

#         width = box[2] - box[0]
#         height = box[3] - box[1]
#         area = width * height
#         center_x, center_y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        
#         if area > (img_area * 0.98): continue 

#         matched_surface_key = None
#         if target_labels:
#             for t_label in target_labels:
#                 if t_label in label:
#                     matched_surface_key = t_label
#                     break

#         dist = ((center_x - img_cx)**2 + (center_y - img_cy)**2)**0.5 or 0.1
#         score = area / (dist ** 0.5)
        
#         candidates.append({
#             'coords': box, 'area': area, 'label': label, 'score': score,
#             'width': width, 'height': height, 'center': (center_x, center_y),
#             'surface_key': matched_surface_key
#         })

#     if not candidates: return []

#     # 3. Select Top Targets
#     sorted_candidates = sorted(candidates, key=lambda k: k['score'], reverse=True)
    
#     top_parents = []
#     if target_labels:
#         top_parents = [c for c in sorted_candidates if c['surface_key'] is not None]
#     else:
#         top_parents = sorted_candidates[:max_surfaces]

#     top_parents = top_parents[:max_surfaces]
#     all_results = []
#     vis_img = img.copy() 
    
#     # Create an overlay for transparent drawing
#     overlay = img.copy()

#     for parent in top_parents:
#         print(f"Processing Surface: '{parent['label']}'")

#         p_box = parent['coords']
#         px1, py1 = max(0, int(p_box[0])), max(0, int(p_box[1]))
#         px2, py2 = min(w, int(p_box[2])), min(h, int(p_box[3]))
        
#         # Shrink Search Area
#         shrink_w = int((px2 - px1) * shrink_factor)
#         shrink_h = int((py2 - py1) * shrink_factor)
#         sx1 = px1 + shrink_w; sy1 = py1 + shrink_h
#         sx2 = px2 - shrink_w; sy2 = py2 - shrink_h
        
#         if sx2 <= sx1 or sy2 <= sy1: sx1, sy1, sx2, sy2 = px1, py1, px2, py2

#         # Draw Restricted Zone (Blue)
#         cv2.rectangle(vis_img, (sx1, sy1), (sx2, sy2), (255, 0, 0), 1)

#         # Depth Logic
#         safe_depth_crop = depth_map[sy1:sy2, sx1:sx2]
#         if safe_depth_crop.size == 0: continue

#         ref_depth = np.median(safe_depth_crop)
#         full_box_depth = depth_map[py1:py2, px1:px2]
        
#         # 1. Depth Mask (Z-Axis check)
#         surface_mask = cv2.inRange(full_box_depth, ref_depth - 15, ref_depth + 15)

#         # 2. Area Restriction (X/Y-Axis check)
#         local_h, local_w = surface_mask.shape
#         local_shrink_w = int(local_w * shrink_factor)
#         local_shrink_h = int(local_h * shrink_factor)
#         surface_mask[0:local_shrink_h, :] = 0
#         surface_mask[local_h-local_shrink_h:, :] = 0
#         surface_mask[:, 0:local_shrink_w] = 0
#         surface_mask[:, local_w-local_shrink_w:] = 0

#         # 3. Obstacle Avoidance (Padding)
#         for child in candidates:
#             if child['coords'] == parent['coords']: continue 
#             c_box = child['coords']
#             lx1 = max(0, int(c_box[0]) - px1 - padding_px)
#             ly1 = max(0, int(c_box[1]) - py1 - padding_px)
#             lx2 = min(px2 - px1, int(c_box[2]) - px1 + padding_px)
#             ly2 = min(py2 - py1, int(c_box[3]) - py1 + padding_px)
            
#             if lx1 < lx2 and ly1 < ly2:
#                 cv2.rectangle(surface_mask, (lx1, ly1), (lx2, ly2), 0, -1)

#         # Cleanup
#         contours, _ = cv2.findContours(surface_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
#         if not contours: continue
#         largest_cnt = max(contours, key=cv2.contourArea)
#         clean_surface = np.zeros_like(surface_mask)
#         cv2.drawContours(clean_surface, [largest_cnt], -1, 255, -1)

#         # Distance Transform
#         dist_map = cv2.distanceTransform(clean_surface, cv2.DIST_L2, 5)
        
#         parent_spots = []
        
#         # Spot Finding Loop
#         for i in range(max_areas_per_surface): 
#             _, max_val, _, max_loc = cv2.minMaxLoc(dist_map)
            
#             # Stop if the available space is too small (e.g. < 5px radius)
#             if max_val < 5: break 
            
#             lx, ly = max_loc
#             gx, gy = px1 + lx, py1 + ly
#             radius = int(max_val)

#             user_size_cm = surfaces_available.get(parent['surface_key']) if surfaces_available else None
#             radius_cm, _ = estimate_real_world_size(
#                 parent['label'], parent['width'], radius, surface_size_cm=user_size_cm
#             )

#             spot_data = {
#                 'x': gx, 'y': gy, 
#                 'radius_px': radius,
#                 'radius_cm': round(radius_cm, 1) if radius_cm else "Unknown"
#             }
#             parent_spots.append(spot_data)

#             # --- VISUALIZATION: DRAW FILLED AREA ---
#             # Draw a filled green circle on the overlay to represent the "Clear Area"
#             cv2.circle(overlay, (gx, gy), radius, (0, 255, 0), -1) 
            
#             # Draw the center point
#             cv2.circle(vis_img, (gx, gy), 4, (0, 0, 255), -1) 
            
#             # Draw the label
#             label_text = f"R:{spot_data['radius_cm']}cm" if radius_cm else f"R:{radius}px"
#             cv2.putText(vis_img, label_text, (gx-20, gy-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            
#             # Mask out this area (and margin) so next loop finds a NEW area
#             # We multiply radius * 2.5 to ensure the next spot is distinct and not overlapping
#             cv2.circle(dist_map, (lx, ly), int(radius * 2.5), 0, -1)

#         if parent_spots:
#             all_results.append({
#                 'surface_label': parent['label'],
#                 'spots': parent_spots
#             })

#     # Merge overlay with original image (Transparency)
#     alpha = 0.4
#     cv2.addWeighted(overlay, alpha, vis_img, 1 - alpha, 0, vis_img)
    
#     cv2.imwrite('final_spots_clear_areas.jpg', vis_img)
#     return all_results




#### SAME SCRIPT WITH ELLIPTICAL CIRCLES

import cv2
import numpy as np
from typing import Any, List, Dict

# --- HELPER 1: PIXEL TO CM CONVERTER ---
def estimate_real_world_size(label, width_px, spot_radius_px, surface_size_cm=None):
    standard_widths_cm = {
        'nightstand': 50, 'side table': 45, 'dining table': 120, 
        'coffee table': 90, 'desk': 120, 'computer desk': 140, 
        'office desk': 140, 'table': 100, 'shelf': 80, 
        'counter': 60, 'bench': 120, 'stool': 40, 'cabinet': 90
    }
    
    ref_width_cm = None
    if surface_size_cm is not None:
        ref_width_cm = surface_size_cm
    else:
        for key, val in standard_widths_cm.items():
            if key in label:
                ref_width_cm = val
                break
            
    if ref_width_cm:
        px_per_cm = width_px / ref_width_cm
        if px_per_cm == 0: return None, None
        return spot_radius_px / px_per_cm, ref_width_cm
    return None, None

# --- HELPER 2: FILTER NESTED BOXES ---
def filter_nested_boxes(boxes: List[Dict], overlap_threshold=0.85):
    n = len(boxes)
    if n < 2: return boxes
    to_remove = set()
    box_data = []
    for i, item in enumerate(boxes):
        b = item['box']
        area = (b[2] - b[0]) * (b[3] - b[1])
        box_data.append({'idx': i, 'box': b, 'area': area, 'label': item.get('label', '').lower()})
    box_data.sort(key=lambda x: x['area'])

    for i in range(n):
        if box_data[i]['idx'] in to_remove: continue
        small = box_data[i]
        for j in range(i + 1, n):
            if box_data[j]['idx'] in to_remove: continue
            big = box_data[j]
            if small['label'] != big['label']: continue
            sx1, sy1, sx2, sy2 = small['box']
            bx1, by1, bx2, by2 = big['box']
            inter_w = max(0, min(sx2, bx2) - max(sx1, bx1))
            inter_h = max(0, min(sy2, by2) - max(sy1, by1))
            if (inter_w * inter_h) >= (small['area'] * overlap_threshold):
                to_remove.add(big['idx'])
    return [boxes[i] for i in range(len(boxes)) if i not in to_remove]

# --- MAIN FUNCTION ---
def get_plant_coordinates(
        image_path: str,
        depth_image_path: str,
        bounding_boxes: List[Dict[str, Any]],
        surfaces_available: Dict[str, float] = None,
        max_surfaces: int = 2,
        max_areas_per_surface: int = 5,
        padding_px=20,
        shrink_factor=0.3,
        perspective_ratio=0.6 # NEW: Height is 60% of Width (Elliptical)
    ):
    
    # 1. Load Data
    img = cv2.imread(image_path)
    if img is None: raise ValueError(f"Could not load image at {image_path}")
    depth_raw = cv2.imread(depth_image_path, cv2.IMREAD_GRAYSCALE)
    if depth_raw is None: raise ValueError(f"Could not load depth map")

    h, w = img.shape[:2]
    depth_map = cv2.resize(depth_raw, (w, h), interpolation=cv2.INTER_LINEAR)
    img_area = h * w
    img_cx, img_cy = w / 2, h / 2

    cleaned_boxes = filter_nested_boxes(bounding_boxes)
    candidates = []
    architecture_labels = ['wall', 'floor', 'ceiling', 'background', 'window', 'door', 'carpet', 'rug']
    target_labels = list(surfaces_available.keys()) if surfaces_available else None

    for item in cleaned_boxes:
        if 'box' not in item: continue
        label = item.get('label', 'unknown').lower()
        box = item['box']
        if any(arch in label for arch in architecture_labels): continue

        width = box[2] - box[0]
        height = box[3] - box[1]
        area = width * height
        center_x, center_y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        
        if area > (img_area * 0.98): continue 

        matched_surface_key = None
        if target_labels:
            for t_label in target_labels:
                if t_label in label:
                    matched_surface_key = t_label
                    break

        dist = ((center_x - img_cx)**2 + (center_y - img_cy)**2)**0.5 or 0.1
        score = area / (dist ** 0.5)
        candidates.append({
            'coords': box, 'area': area, 'label': label, 'score': score,
            'width': width, 'height': height, 'center': (center_x, center_y),
            'surface_key': matched_surface_key
        })

    if not candidates: return []
    sorted_candidates = sorted(candidates, key=lambda k: k['score'], reverse=True)
    top_parents = [c for c in sorted_candidates if c['surface_key'] is not None] if target_labels else sorted_candidates[:max_surfaces]
    top_parents = top_parents[:max_surfaces]
    
    all_results = []
    vis_img = img.copy() 
    overlay = img.copy()

    for parent in top_parents:
        print(f"Processing Surface: '{parent['label']}'")

        p_box = parent['coords']
        px1, py1 = max(0, int(p_box[0])), max(0, int(p_box[1]))
        px2, py2 = min(w, int(p_box[2])), min(h, int(p_box[3]))
        
        shrink_w = int((px2 - px1) * shrink_factor)
        shrink_h = int((py2 - py1) * shrink_factor)
        sx1 = px1 + shrink_w; sy1 = py1 + shrink_h
        sx2 = px2 - shrink_w; sy2 = py2 - shrink_h
        if sx2 <= sx1 or sy2 <= sy1: sx1, sy1, sx2, sy2 = px1, py1, px2, py2

        safe_depth_crop = depth_map[sy1:sy2, sx1:sx2]
        if safe_depth_crop.size == 0: continue

        ref_depth = np.median(safe_depth_crop)
        full_box_depth = depth_map[py1:py2, px1:px2]
        
        # Mask Generation
        surface_mask = cv2.inRange(full_box_depth, ref_depth - 15, ref_depth + 15)
        local_h, local_w = surface_mask.shape
        local_shrink_w = int(local_w * shrink_factor)
        local_shrink_h = int(local_h * shrink_factor)
        surface_mask[0:local_shrink_h, :] = 0
        surface_mask[local_h-local_shrink_h:, :] = 0
        surface_mask[:, 0:local_shrink_w] = 0
        surface_mask[:, local_w-local_shrink_w:] = 0

        for child in candidates:
            if child['coords'] == parent['coords']: continue 
            c_box = child['coords']
            lx1 = max(0, int(c_box[0]) - px1 - padding_px)
            ly1 = max(0, int(c_box[1]) - py1 - padding_px)
            lx2 = min(px2 - px1, int(c_box[2]) - px1 + padding_px)
            ly2 = min(py2 - py1, int(c_box[3]) - py1 + padding_px)
            if lx1 < lx2 and ly1 < ly2:
                cv2.rectangle(surface_mask, (lx1, ly1), (lx2, ly2), 0, -1)

        contours, _ = cv2.findContours(surface_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours: continue
        largest_cnt = max(contours, key=cv2.contourArea)
        clean_surface = np.zeros_like(surface_mask)
        cv2.drawContours(clean_surface, [largest_cnt], -1, 255, -1)
        dist_map = cv2.distanceTransform(clean_surface, cv2.DIST_L2, 5)
        
        parent_spots = []
        for i in range(max_areas_per_surface): 
            _, max_val, _, max_loc = cv2.minMaxLoc(dist_map)
            if max_val < 5: break 
            
            lx, ly = max_loc
            gx, gy = px1 + lx, py1 + ly
            radius = int(max_val)

            # --- ELLIPSE MATH ---
            # Major Axis = Radius (Width)
            # Minor Axis = Radius * Ratio (Perspective Height)
            axis_major = radius
            axis_minor = int(radius * perspective_ratio)
            axes = (axis_major, axis_minor)

            user_size_cm = surfaces_available.get(parent['surface_key']) if surfaces_available else None
            radius_cm, _ = estimate_real_world_size(
                parent['label'], parent['width'], radius, surface_size_cm=user_size_cm
            )

            spot_data = {
                'x': gx, 'y': gy, 
                'radius_px': radius,
                'radius_cm': round(radius_cm, 1) if radius_cm else "Unknown"
            }
            parent_spots.append(spot_data)

            # --- VISUALIZATION: DRAW FILLED ELLIPSE ---
            # Overlay (Filled Green Ellipse)
            cv2.ellipse(overlay, (gx, gy), axes, 0, 0, 360, (0, 255, 0), -1)
            
            # Center & Label
            cv2.circle(vis_img, (gx, gy), 4, (0, 0, 255), -1) 
            label_text = f"R:{spot_data['radius_cm']}cm" if radius_cm else f"R:{radius}px"
            cv2.putText(vis_img, label_text, (gx-20, gy-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            
            # --- MASKING: Erase Ellipse from Distance Map ---
            # Important: Erase a slightly larger ellipse so spots don't overlap
            erase_axes = (int(axis_major * 2.5), int(axis_minor * 2.5))
            cv2.ellipse(dist_map, (lx, ly), erase_axes, 0, 0, 360, 0, -1)

        if parent_spots:
            all_results.append({'surface_label': parent['label'], 'spots': parent_spots})

    alpha = 0.4
    cv2.addWeighted(overlay, alpha, vis_img, 1 - alpha, 0, vis_img)
    cv2.imwrite('final_spots_elliptical.jpg', vis_img)
    return all_results




if __name__ == "__main__":

    # image_path: str,
    #     depth_image_path: str,
    #     bounding_boxes: list[dict[str, Any]],
    #     surfaces_available: dict[str, float] | None = None, # surface_name, surface_size
    #     max_surfaces: int = 2,
    #     max_areas_per_surface: int = 5,
    #     padding_px=20
    # Example usage

    grounded_sam_response = {'json_data': {'mask': [{'label': 'background', 'value': 0}, {'box': [129.41632080078125, 0.9828414916992188, 269.3416748046875, 207.94329833984375], 'label': 'window', 'logit': 0.59, 'value': 1}, {'box': [1.35784912109375, 247.20240783691406, 347.8594970703125, 348.95269775390625], 'label': 'wood floor', 'logit': 0.46, 'value': 2}, {'box': [433.43756103515625, 0.8746719360351562, 489.0410461425781, 196.39065551757812], 'label': 'window', 'logit': 0.43, 'value': 3}, {'box': [1.3461456298828125, 1.556976318359375, 487.97369384765625, 348.23211669921875], 'label': 'living room room', 'logit': 0.39, 'value': 4}, {'box': [261.53179931640625, 184.71144104003906, 489.01617431640625, 312.0176086425781], 'label': 'couch furniture', 'logit': 0.38, 'value': 5}, {'box': [230.52207946777344, 288.6368103027344, 488.8079833984375, 348.998046875], 'label': 'armchair', 'logit': 0.37, 'value': 6}, {'box': [305.2391052246094, 174.29385375976562, 371.13201904296875, 196.8172149658203], 'label': 'armchair', 'logit': 0.28, 'value': 7}], 'tags': 'armchair, couch, floor, furniture, hassock, living room, room, window, wood floor'}, 'masked_img': None, 'rounding_box_img': None, 'tags': 'armchair, couch, floor, furniture, hassock, living room, room, window, wood floor'}
    
    bounding_boxes = [{'box': [23.360910415649414, 531.4866333007812, 1196.796142578125, 1124.031494140625], 'label': 'desk', 'score': 0.854460597038269}, {'box': [0.8797746896743774, 0.0, 679.90673828125, 651.3145141601562], 'label': 'cabinet', 'score': 0.7309597134590149}, {'box': [12.088711738586426, 17.5412654876709, 221.5857696533203, 353.6977233886719], 'label': 'cabinet', 'score': 0.38797831535339355}, {'box': [420.7326965332031, 0.014154728502035141, 670.6190185546875, 96.5915756225586], 'label': 'shelves', 'score': 0.27390506863594055}, {'box': [219.4427947998047, 370.7846984863281, 394.6965637207031, 588.2279052734375], 'label': 'cabinet', 'score': 0.10174509882926941}, {'box': [537.2759399414062, 317.31573486328125, 676.8800048828125, 504.2849426269531], 'label': 'cabinet', 'score': 0.08379672467708588}, {'box': [1133.911865234375, 368.935302734375, 1198.95703125, 476.88739013671875], 'label': 'shelves', 'score': 0.06782165169715881}, {'box': [387.60833740234375, 342.4605712890625, 541.3087158203125, 550.9923706054688], 'label': 'cabinet', 'score': 0.06209823489189148}, {'box': [271.54388427734375, 533.394287109375, 1188.8548583984375, 890.3907470703125], 'label': 'desk', 'score': 0.05137350782752037}]
    # items = grounded_sam_response.get('json_data', {}).get('mask', [])
    # for item in items:
    #     if 'box' in item.keys():
    #         bounding_boxes.append(item)

    print(bounding_boxes)
    
    spots = get_plant_coordinates(
        image_path="/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/office_table_1.jpg",
        depth_image_path='/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/replicate-prediction-37s2xmwyhsrga0cwazcv4pnejm.png',
        bounding_boxes=bounding_boxes,
        surfaces_available={'desk': 200.0, 'shelves': 50.0, 'cabinets': 60.0}
    )
    print(spots)