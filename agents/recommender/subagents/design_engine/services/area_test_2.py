import cv2
import numpy as np
from typing import Any, List, Dict

# --- 1. HELPER: PIXEL TO CM CONVERTER (Added) ---
def estimate_real_world_size(
        label, 
        width_px, 
        spot_radius_px,
        surface_size_cm = None
    ):
    """
    Estimates spot size in CM. Uses user-provided size if available, otherwise defaults.
    """
    # Standard widths in cm (Fallback)
    standard_widths_cm = {
        'nightstand': 50, 'side table': 45, 'dining table': 120, 
        'coffee table': 90, 'desk': 120, 'computer desk': 140, 
        'office desk': 140, 'table': 100, 'shelf': 80, 
        'counter': 60, 'bench': 120, 'stool': 40, 'cabinet': 90
    }
    
    ref_width_cm = None
    
    # 1. Prefer User's Explicit Size
    if surface_size_cm is not None:
        ref_width_cm = surface_size_cm
    # 2. Fallback to Standard Dictionary
    else:
        for key, val in standard_widths_cm.items():
            if key in label:
                ref_width_cm = val
                break
    
    print("SURFACE WIDTH CM: : : : :   ",ref_width_cm)
    if ref_width_cm:
        # Calculate Scale: px_per_cm
        px_per_cm = width_px / ref_width_cm
        print(width_px,"                         ",ref_width_cm)
        print(px_per_cm)
        if px_per_cm == 0: return None, None
        radius_cm = spot_radius_px / px_per_cm
        radius_cm = max(radius_cm, 5.0)
        return radius_cm, ref_width_cm
    else:
        return None, None

def get_plant_coordinates(
        image_path: str,
        depth_image_path: str,
        bounding_boxes: List[Dict[str, Any]],
        surfaces_available: Dict[str, float] = None, # {'desk': 200}
        max_surfaces: int = 2,
        max_areas_per_surface: int = 5,
        padding_px=20
    ):
    
    # 1. Load Data (EXACTLY AS YOUR WORKING SCRIPT)
    img = cv2.imread(image_path)
    if img is None: raise ValueError(f"Could not load image at {image_path}")
    
    depth_raw = cv2.imread(depth_image_path, cv2.IMREAD_GRAYSCALE)
    if depth_raw is None: raise ValueError(f"Could not load depth map")

    # NO INVERSION, NO NORMALIZATION. RAW DATA ONLY.
    h, w = img.shape[:2]
    depth_map = cv2.resize(depth_raw, (w, h), interpolation=cv2.INTER_LINEAR)
    img_area = h * w
    img_cx, img_cy = w / 2, h / 2

    # 2. Parse Candidates (EXACTLY AS YOUR WORKING SCRIPT)
    items = bounding_boxes
    candidates = []

    architecture_labels = [
        'wall', 'floor', 'ceiling', 'background', 
        'window', 'door', 'carpet', 'rug', 'curtain', 
        'pillar', 'fireplace', 'person', 'ceiling lamp', 'chandelier'
    ]
    
    target_labels = list(surfaces_available.keys()) if surfaces_available else None

    for item in items:
        if 'box' not in item: continue
        label = item.get('label', 'unknown').lower()
        box = item['box']
        
        if any(arch in label for arch in architecture_labels): continue

        width = box[2] - box[0]
        height = box[3] - box[1]
        area = width * height
        center_x, center_y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        
        if area > (img_area * 0.98): continue
        
        touches = sum([box[0]<(w*0.02), box[2]>(w*0.98), box[1]<(h*0.02), box[3]>(h*0.98)])
        if touches >= 3: continue

        if center_y < (h * 0.15): continue 
        if center_y > (h * 0.90): continue

        # Identify match for size estimation later
        matched_surface_key = None
        if target_labels:
            for t_label in target_labels:
                if t_label in label:
                    matched_surface_key = t_label
                    break
        
        # Calculate Score for sorting (Area / Distance)
        dist_x = center_x - img_cx
        dist_y = center_y - img_cy
        dist = (dist_x**2 + dist_y**2)**0.5
        if dist == 0: dist = 0.1 
        
        score = area / (dist ** 0.5)
        
        # Giant Box Penalty
        coverage = area / img_area
        if coverage > 0.60: score = score / 100.0 
        
        # Soft Furniture Penalty
        soft_furniture = ['bed', 'sofa', 'couch', 'armchair', 'seat', 'pillow']
        if target_labels is None:
            if any(soft in label for soft in soft_furniture):
                score = score / 3.0

        candidates.append({
            'coords': box, 'area': area, 'label': label, 'score': score,
            'width': width, 'height': height, 'center': (center_x, center_y),
            'surface_key': matched_surface_key
        })

    if not candidates:
        print("No valid objects found.")
        return []

    # 3. Select Top Parents (CHANGED: Multi-Surface Logic)
    # Sort candidates by score (Highest first)
    sorted_candidates = sorted(candidates, key=lambda k: k['score'], reverse=True)
    
    # Filter for target labels if they exist
    if target_labels:
        filtered = [c for c in sorted_candidates if any(t in c['label'] for t in target_labels)]
        if filtered:
            sorted_candidates = filtered
        else:
            print(f"No exact match for {target_labels}. Falling back to best available...")

    top_parents = sorted_candidates[:max_surfaces]
    
    all_results = []
    vis_img = img.copy() 
    
    # --- LOOP THROUGH EACH SURFACE (Original Logic Applied to Each) ---
    for parent in top_parents:
        print(f"Processing Surface: '{parent['label']}' (Score: {int(parent['score'])})")

        # 4. GrabCut Segmentation (Original Logic)
        p_box = parent['coords']
        px1, py1 = max(0, int(p_box[0])), max(0, int(p_box[1]))
        px2, py2 = min(w, int(p_box[2])), min(h, int(p_box[3]))
        
        mask = np.zeros(img.shape[:2], np.uint8)
        
        bgdModel = np.zeros((1,65), np.float64)
        fgdModel = np.zeros((1,65), np.float64)
        
        rect_w = px2 - px1
        rect_h = py2 - py1
        
        if rect_w < 10 or rect_h < 10: continue

        margin_w = int(rect_w * 0.1)
        margin_h = int(rect_h * 0.1)
        
        rect = (px1 + margin_w, py1 + margin_h, rect_w - 2*margin_w, rect_h - 2*margin_h)
        
        try:
            cv2.grabCut(img, mask, rect, bgdModel, fgdModel, 5, cv2.GC_INIT_WITH_RECT)
            segmentation_mask = np.where((mask==2)|(mask==0), 0, 255).astype('uint8')
        except Exception as e:
            print(f"GrabCut failed: {e}. Falling back to box.")
            segmentation_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.rectangle(segmentation_mask, (px1, py1), (px2, py2), 255, -1)

        # Anatomy Cutoff (Original Logic)
        rel_height = parent['height'] / h
        ratio = 0.25 
        if rel_height > 0.4: ratio = 0.15 
        ratio = min(ratio, 0.35) 
        
        cutoff_y = int(py1 + (parent['height'] * ratio))
        segmentation_mask[cutoff_y:, :] = 0

        # 5. Obstacle Avoidance (Original Logic + Padding)
        for child in candidates:
            if child['coords'] == parent['coords']: continue 
            # Original Logic: Subtract objects on top
            # if child['area'] > (parent['area'] * 0.80): continue # Optional: Keep or remove based on preference

            c_box = child['coords']
            cx1 = max(0, int(c_box[0]) - padding_px)
            cy1 = max(0, int(c_box[1]) - padding_px)
            cx2 = min(w, int(c_box[2]) + padding_px)
            cy2 = min(h, int(c_box[3]) + padding_px)
            
            if (cx1 < px2 and cx2 > px1 and cy1 < py2 and cy2 > py1):
                cv2.rectangle(segmentation_mask, (cx1, cy1), (cx2, cy2), 0, -1)

        # 6. Depth Validation (Original Logic)
        roi_mask = segmentation_mask == 255
        surface_pixels = depth_map[roi_mask]
        
        if len(surface_pixels) == 0: 
            print("No valid surface pixels.")
            continue
        
        reference_depth = np.percentile(surface_pixels, 90)
        depth_thresh = int(reference_depth) - 15 
        
        valid_surface = np.zeros_like(depth_map)
        valid_surface[(depth_map > depth_thresh) & roi_mask] = 255

        # Largest Island Filter (Original Logic)
        contours, _ = cv2.findContours(valid_surface, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours: continue
        largest_cnt = max(contours, key=cv2.contourArea)
        clean_surface = np.zeros_like(valid_surface)
        cv2.drawContours(clean_surface, [largest_cnt], -1, 255, -1)

        # 7. Cleanup & Dist Transform (Original Logic)
        dist_map = cv2.distanceTransform(clean_surface, cv2.DIST_L2, 5)
        
        # 8. Spot Finding (Original Logic + CM Calc)
        parent_spots = []
        gray_img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray_blur = cv2.GaussianBlur(gray_img, (3, 3), 0)
        edges = cv2.Canny(gray_blur, 30, 100) 

        for i in range(max_areas_per_surface): 
            _, max_val, _, max_loc = cv2.minMaxLoc(dist_map)
            if max_val < 5: break 
            
            x, y = max_loc
            # x = x-30
            # y = y+10
            radius = int(max_val)

            print("RADIUS PX: ::::",radius)
            
            # --- CHANGED: Get CM Size ---
            user_size_cm = surfaces_available.get(parent['surface_key']) if surfaces_available else None
            radius_cm, _ = estimate_real_world_size(
                parent['label'], 
                parent['width'], 
                radius, 
                surface_size_cm=user_size_cm
            )

            # Clutter Check (Original Logic)
            mask_circle = np.zeros_like(edges)
            cv2.circle(mask_circle, (x, y), radius, 255, -1)
            spot_edges = cv2.bitwise_and(edges, edges, mask=mask_circle)
            edge_count = cv2.countNonZero(spot_edges)
            spot_area = np.pi * (radius ** 2)
            edge_density = edge_count / spot_area if spot_area > 0 else 0
            
            # if edge_density > 0.10: 
            #     cv2.circle(dist_map, (x, y), int(radius * 1.5), 0, -1)
            #     continue 

            spot_data = {
                'x': x, 'y': y, 
                'radius_px': radius,
                'radius_cm': round(radius_cm, 1) if radius_cm else "Unknown"
            }
            parent_spots.append(spot_data)

            # Visualization
            cv2.circle(vis_img, (x, y), radius, (0, 255, 0), 2)
            cv2.circle(vis_img, (x, y), 5, (0, 0, 255), -1) 
            label_text = f"{spot_data['radius_cm']}cm" if radius_cm else f"{radius}px"
            cv2.putText(vis_img, label_text, (x-20, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            
            cv2.circle(dist_map, (x, y), int(radius * 3.0), 0, -1)

        if parent_spots:
            all_results.append({
                'surface_label': parent['label'],
                'spots': parent_spots
            })

    cv2.imwrite('final_spots_multi_surface_fixed_bathroom.jpg', vis_img)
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
    
    bounding_boxes = [{'box': [152.41053771972656, 249.02252197265625, 333.8404541015625, 345.6827087402344], 'label': 'coffee table', 'score': 0.8885448575019836}]
    # items = grounded_sam_response.get('json_data', {}).get('mask', [])
    # for item in items:
    #     if 'box' in item.keys():
    #         bounding_boxes.append(item)

    print(bounding_boxes)
    
    spots = get_plant_coordinates(
        image_path="/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/livin_with_no_plants.jpg",
        depth_image_path='/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/replicate-prediction-0g4zjtm3jhrge0cwamp9ny29tw.png',
        bounding_boxes=bounding_boxes,
        surfaces_available={'coffee table': 120.0}
    )
    print(spots)