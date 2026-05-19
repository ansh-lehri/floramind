import math

# ==========================================
# MODULE 5: SEMANTIC TRANSLATION
# ==========================================
def calculate_spot_relativity(spots, surface_bbox, object_bboxes):
    """
    Takes raw spot coordinates and translates them into semantic English 
    based on their proximity to named obstacles or the surface boundaries.
    """
    sx_min, sy_min, sx_max, sy_max = map(int, surface_bbox)
    surface_mid_x = (sx_min + sx_max) / 2
    surface_mid_y = (sy_min + sy_max) / 2
    
    enriched_spots = []
    
    for spot in spots:
        sx, sy = spot['x'], spot['y']
        
        # 1. Base depth and horizontal fallback logic
        depth_vibe = "toward the back" if sy < surface_mid_y else "near the front"
        horiz_vibe = "on the left side" if sx < surface_mid_x else "on the right side"
        
        anchors = []
        
        # 2. Check relation to all obstacles/objects
        for obj in object_bboxes:
            ox_min, oy_min, ox_max, oy_max = map(int, obj['box'])
            
            # --- THE FIX: Look for 'object_name', fallback to ID if missing ---
            obj_name = obj.get('object_name', f"Object {obj.get('id', 'Unknown')}")
            
            # Calculate distance to the bounding box
            dx = max(ox_min - sx, 0, sx - ox_max)
            dy = max(oy_min - sy, 0, sy - oy_max)
            dist = math.sqrt(dx**2 + dy**2)
            
            # Relational Logic
            v_rel = "behind" if sy < oy_min else "in front of" if sy > oy_max else "aligned vertically with"
            h_rel = "left of" if sx < ox_min else "right of" if sx > ox_max else "aligned horizontally with"
            
            # Clean up the grammar based on alignments
            if v_rel == "aligned vertically with" and h_rel == "aligned horizontally with":
                relation = "next to"
            elif v_rel == "aligned vertically with":
                relation = h_rel
            elif h_rel == "aligned horizontally with":
                relation = v_rel
            else:
                relation = f"{v_rel} and {h_rel}"
                
            # Use the actual object name in the description string
            anchors.append({
                'name': obj_name, 
                'dist': dist, 
                'desc': f"{relation} the {obj_name}"
            })
            
        # Sort objects by how close they are to the plant spot
        anchors.sort(key=lambda x: x['dist'])
        
        # 3. Semantic Synthesis
        if not anchors:
            # Fallback if no objects exist on the surface
            primary_desc = f"in an open area, {depth_vibe} and {horiz_vibe}"
        else:
            closest = anchors[0]
            primary_desc = closest['desc']
            
            # If a second object is also very close, create a "sandwich" description
            if len(anchors) > 1 and anchors[1]['dist'] < (closest['dist'] * 2.0):
                primary_desc += f", while also being near the {anchors[1]['name']}"
                
            # Append the general depth vibe for extra context
            primary_desc += f" ({depth_vibe} of the surface)"

        # Append the new description to the payload
        enriched_spot = spot.copy()
        enriched_spot['semantic_position'] = primary_desc
        enriched_spots.append(enriched_spot)
        
    return enriched_spots