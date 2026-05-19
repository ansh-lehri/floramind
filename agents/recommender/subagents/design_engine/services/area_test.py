import cv2
import numpy as np
from typing import Any, List, Dict

def estimate_real_world_size(label, width_px, spot_radius_px, surface_size_cm=None):
    standard_widths_cm = {
        'nightstand': 50, 'side table': 45, 'dining table': 120, 
        'coffee table': 90, 'desk': 120, 'computer desk': 140, 
        'office desk': 140, 'table': 100, 'shelf': 80, 
        'counter': 60, 'bench': 120, 'stool': 40, 'cabinet': 90
    }
    
    ref_width_cm = surface_size_cm
    if ref_width_cm is None:
        for key, val in standard_widths_cm.items():
            if key in label:
                ref_width_cm = val
                break
            
    if ref_width_cm:
        px_per_cm = width_px / ref_width_cm
        if px_per_cm == 0: return None, None
        return spot_radius_px / px_per_cm, ref_width_cm
    return None, None

def get_plant_coordinates(
        image_path: str,
        depth_image_path: str,
        bounding_boxes: List[Dict[str, Any]],
        surfaces_available: Dict[str, float] = None,
        max_surfaces: int = 2,
        max_areas_per_surface: int = 5,
        padding_px=20,
        debug_mode=True # ENABLED BY DEFAULT
    ):
    
    # 1. Load Data
    img = cv2.imread(image_path)
    if img is None: raise ValueError(f"Could not load image at {image_path}")
    
    depth_raw = cv2.imread(depth_image_path, cv2.IMREAD_GRAYSCALE)
    if depth_raw is None: raise ValueError(f"Could not load depth map")

    # --- FIX 1: NORMALIZE DEPTH ---
    # Ensure depth is always 0-255 (Full Range)
    depth_norm = cv2.normalize(depth_raw, None, 0, 255, cv2.NORM_MINMAX)

    h, w = img.shape[:2]
    img_area = h * w
    img_cx, img_cy = w / 2, h / 2

    # 2. Parse Candidates
    candidates = []
    architecture_labels = ['wall', 'floor', 'ceiling', 'background', 'window', 'door', 
                           'carpet', 'rug', 'curtain', 'pillar', 'person', 'lamp']
    
    target_labels = list(surfaces_available.keys()) if surfaces_available else None

    for item in bounding_boxes:
        if 'box' not in item: continue
        label = item.get('label', 'unknown').lower()
        box = item['box']
        
        if any(arch in label for arch in architecture_labels): continue

        width = box[2] - box[0]
        height = box[3] - box[1]
        area = width * height
        center_x, center_y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        
        if area > (img_area * 0.98): continue 
        if center_y < (h * 0.15) or center_y > (h * 0.90): continue

        matched_surface_key = None
        if target_labels:
            for t_label in target_labels:
                if t_label in label:
                    matched_surface_key = t_label
                    break
            if not matched_surface_key: continue

        dist = ((center_x - img_cx)**2 + (center_y - img_cy)**2)**0.5 or 0.1
        score = area / (dist ** 0.5)
        if (area / img_area) > 0.60: score /= 100.0
        
        candidates.append({
            'coords': box, 'area': area, 'label': label, 'score': score,
            'width': width, 'height': height, 'surface_key': matched_surface_key
        })

    if not candidates: 
        print("No candidates found.")
        return []

    sorted_candidates = sorted(candidates, key=lambda k: k['score'], reverse=True)
    top_parents = sorted_candidates[:max_surfaces]
    
    all_results = []
    vis_img = img.copy() 
    
    for idx, parent in enumerate(top_parents):
        print(f"Scanning Surface {idx+1}: '{parent['label']}'")
        
        # 3. GrabCut Segmentation
        p_box = parent['coords']
        px1, py1 = max(0, int(p_box[0])), max(0, int(p_box[1]))
        px2, py2 = min(w, int(p_box[2])), min(h, int(p_box[3]))
        
        mask = np.zeros(img.shape[:2], np.uint8)
        rect_w, rect_h = px2 - px1, py2 - py1
        margin = int(min(rect_w, rect_h) * 0.1)
        rect = (px1 + margin, py1 + margin, rect_w - 2*margin, rect_h - 2*margin)
        
        try:
            cv2.grabCut(img, mask, rect, np.zeros((1,65)), np.zeros((1,65)), 5, cv2.GC_INIT_WITH_RECT)
            segmentation_mask = np.where((mask==2)|(mask==0), 0, 255).astype('uint8')
        except:
            segmentation_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.rectangle(segmentation_mask, (px1, py1), (px2, py2), 255, -1)

        # Anatomy Cutoff
        rel_height = parent['height'] / h
        ratio = 0.25 if rel_height <= 0.4 else 0.15
        cutoff_y = int(py1 + (parent['height'] * ratio))
        segmentation_mask[cutoff_y:, :] = 0

        # Obstacle Avoidance
        for child in candidates:
            if child['coords'] == parent['coords']: continue 
            c_box = child['coords']
            cx1, cy1 = max(0, int(c_box[0]) - padding_px), max(0, int(c_box[1]) - padding_px)
            cx2, cy2 = min(w, int(c_box[2]) + padding_px), min(h, int(c_box[3]) + padding_px)
            if (cx1 < px2 and cx2 > px1 and cy1 < py2 and cy2 > py1):
                cv2.rectangle(segmentation_mask, (cx1, cy1), (cx2, cy2), 0, -1)

        if debug_mode: cv2.imwrite(f"debug_{idx}_1_mask.jpg", segmentation_mask)

        # --- FIX 2: SMART DEPTH CHECK ---
        # We check the depth INSIDE the mask vs OUTSIDE the mask.
        # If Inside is Darker than Outside, we MUST Invert.
        # (Because Objects are Closer=Brighter than Background)
        
        depth_roi = cv2.resize(depth_norm, (w, h))
        
        mean_inside = cv2.mean(depth_roi, mask=segmentation_mask)[0]
        # Invert mask to get background
        bg_mask = cv2.bitwise_not(segmentation_mask)
        mean_outside = cv2.mean(depth_roi, mask=bg_mask)[0]
        
        print(f" - Depth Mean: Inside={mean_inside:.1f}, Outside={mean_outside:.1f}")
        
        final_depth_map = depth_roi
        if mean_inside < mean_outside:
            print(" - Auto-Inverting Depth Map (Dark Object Detected)")
            final_depth_map = cv2.bitwise_not(depth_roi)
            
        if debug_mode: cv2.imwrite(f"debug_{idx}_2_depth_corrected.jpg", final_depth_map)

        # 4. Depth Validation
        roi_mask = segmentation_mask == 255
        surface_pixels = final_depth_map[roi_mask]
        
        if len(surface_pixels) == 0: 
            print(" - FAILED: No surface pixels in mask.")
            continue
        
        ref_depth = np.percentile(surface_pixels, 90)
        # Relaxed Threshold: 25 instead of 15 to catch slanted desks
        valid_surface = np.zeros_like(final_depth_map)
        valid_surface[(final_depth_map > (ref_depth - 25)) & roi_mask] = 255 
        
        if debug_mode: cv2.imwrite(f"debug_{idx}_3_valid_surface.jpg", valid_surface)
        
        # Cleanup
        kernel = np.ones((5,5), np.uint8)
        clean_surface = cv2.morphologyEx(valid_surface, cv2.MORPH_OPEN, kernel)
        
        contours, _ = cv2.findContours(clean_surface, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours: 
            print(" - FAILED: No valid contours after cleanup.")
            continue
            
        largest_cnt = max(contours, key=cv2.contourArea)
        final_surface_mask = np.zeros_like(clean_surface)
        cv2.drawContours(final_surface_mask, [largest_cnt], -1, 255, -1)

        dist_map = cv2.distanceTransform(final_surface_mask, cv2.DIST_L2, 5)

        # 5. Spot Finding
        parent_spots = []
        gray_blur = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0)
        edges = cv2.Canny(gray_blur, 30, 100) 

        for i in range(max_areas_per_surface): 
            _, max_val, _, max_loc = cv2.minMaxLoc(dist_map)
            # Lowered min radius to 10px to catch narrow shelves
            if max_val < 10: break 
            
            x, y = max_loc
            radius = int(max_val)
            
            user_size_cm = surfaces_available.get(parent['surface_key']) if surfaces_available else None
            radius_cm, _ = estimate_real_world_size(parent['label'], parent['width'], radius, surface_size_cm=user_size_cm)
            
            # Clutter Check
            mask_circle = np.zeros_like(edges)
            cv2.circle(mask_circle, (x, y), radius, 255, -1)
            spot_edges = cv2.bitwise_and(edges, edges, mask=mask_circle)
            edge_density = cv2.countNonZero(spot_edges) / (np.pi * radius**2)
            
            if edge_density > 0.10:
                cv2.circle(dist_map, (x, y), int(radius * 1.5), 0, -1)
                continue

            spot_data = {
                'x': x, 'y': y, 'radius_px': radius,
                'radius_cm': round(radius_cm, 1) if radius_cm else "Unknown"
            }
            parent_spots.append(spot_data)
            
            cv2.circle(vis_img, (x, y), radius, (0, 255, 0), 2)
            cv2.circle(vis_img, (x, y), 5, (0, 0, 255), -1)
            label = f"{spot_data['radius_cm']}cm" if radius_cm else f"{radius}px"
            cv2.putText(vis_img, label, (x-20, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,0), 2)
            cv2.circle(dist_map, (x, y), int(radius * 2.5), 0, -1)

        if parent_spots:
            all_results.append({'surface_label': parent['label'], 'spots': parent_spots})

    cv2.imwrite('final_debug_result.jpg', vis_img)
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

    grounded_sam_response = {'json_data': {'mask': [{'label': 'background', 'value': 0}, {'box': [665.3131103515625, 558.7420654296875, 808.1166381835938, 665.9122314453125], 'label': 'computer', 'logit': 0.59, 'value': 1}, {'box': [3.99090576171875, 2.94110107421875, 680.4238891601562, 653.4727783203125], 'label': 'cabinet', 'logit': 0.54, 'value': 2}, {'box': [451.4623718261719, 416.99163818359375, 691.0167846679688, 680.27587890625], 'label': 'swivel chair', 'logit': 0.46, 'value': 3}, {'box': [26.21263885498047, 402.25030517578125, 225.40036010742188, 539.943115234375], 'label': 'drawer', 'logit': 0.44, 'value': 4}, {'box': [271.8262634277344, 531.436279296875, 1188.66357421875, 942.3416748046875], 'label': 'computer desk table', 'logit': 0.39, 'value': 5}, {'box': [31.238746643066406, 494.8151550292969, 229.216064453125, 635.017578125], 'label': 'drawer', 'logit': 0.38, 'value': 6}, {'box': [4.75848388671875, 3.44219970703125, 1193.810791015625, 1159.65771484375], 'label': 'office desk', 'logit': 0.36, 'value': 7}, {'box': [943.713623046875, 297.7843933105469, 1116.722900390625, 445.7265930175781], 'label': 'chair', 'logit': 0.34, 'value': 8}, {'box': [1132.02001953125, 374.5539245605469, 1196.292724609375, 475.16033935546875], 'label': 'stool', 'logit': 0.32, 'value': 9}, {'box': [10.234138488769531, 18.488143920898438, 221.21548461914062, 353.36151123046875], 'label': 'closet', 'logit': 0.26, 'value': 10}], 'tags': 'cabinet, chair, closet, computer, computer desk, table, drawer, furniture, modern, office, office desk, office supply, stool, swivel chair'}, 'masked_img': None, 'rounding_box_img': None, 'tags': 'cabinet, chair, closet, computer, computer desk, table, drawer, furniture, modern, office, office desk, office supply, stool, swivel chair'}
    
    bounding_boxes = []
    items = grounded_sam_response.get('json_data', {}).get('mask', [])
    for item in items:
        if 'box' in item.keys():
            bounding_boxes.append(item)

    print(bounding_boxes)
    
    spots = get_plant_coordinates(
        image_path='/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/office_table_1.jpg',
        depth_image_path='/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/replicate-prediction-njat23xrehrmw0cw63gvhp0nx4-3.jpg',
        bounding_boxes=bounding_boxes,
        surfaces_available={'desk': 200,'shelf': 50}
    )
    print(spots)