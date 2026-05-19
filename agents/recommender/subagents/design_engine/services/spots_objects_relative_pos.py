import math

# # --- 1. YOUR DATA INPUTS ---
spots_dict = {
    'desk': [
        {'x': 847, 'y': 717, 'radius': 25, 'zone_id': (847, 717), 'base_penalty': 3.01}
    ], 
    'shelves': [
        {'x': 514, 'y': 47, 'radius': 5, 'zone_id': (514, 47), 'base_penalty': 0.0}
    ]
}

surfaces_data = [
    {
        'label': 'desk', 
        'box': [23.09, 529.23, 1197.25, 1123.79], # [ymin, xmin, ymax, xmax]
        'surface_objects': {
            'laptop': [{'box': [668.05, 557.36, 808.98, 664.85]}],
            'book': [{'box': [868.54, 562.84, 966.62, 612.47]}]
        }
    },
    {
        'label': 'shelves',
        'box': [421.26, 0.18, 669.23, 96.21],
        'surface_objects': {
            'vases': [{'box': [582.53, 23.36, 627.38, 72.79]}]
        }
    }
]




def merge_descriptions(A, B):
    for key, b_items in B.items():
        if key not in A:
            continue
        # Build a lookup from zone_id -> description for B's items
        desc_map = {item['zone_id']: item['description'] for item in b_items}
        # Assign descriptions to matching A items
        for item in A[key]:
            if item['zone_id'] in desc_map:
                item['description'] = desc_map[item['zone_id']]
    return A



# --- 2. THE LOGIC FUNCTION ---
def calculate_spot_relativity(spots, surfaces):
    results = {}
    for surface_label, detected_spots in spots.items():
        surface_meta = next((s for s in surfaces if s['label'] == surface_label), None)
        if not surface_meta: continue

        # Flatten objects
        landmarks = []
        for obj_class, instances in surface_meta.get('surface_objects', {}).items():
            for inst in instances:
                landmarks.append({'label': obj_class, 'box': inst['box']})

        surface_results = []
        for spot in detected_spots:
            sx, sy = spot['x'], spot['y']
            anchors = []
            
            for lm in landmarks:
                ymin, xmin, ymax, xmax = lm['box']
                dist = math.sqrt(max(xmin-sx, 0, sx-xmax)**2 + max(ymin-sy, 0, sy-ymax)**2)
                
                # Relational Logic
                v_rel = "behind" if sy < ymin else "in front of" if sy > ymax else "aligned with"
                h_rel = "left of" if sx < xmin else "right of" if sx > xmax else "centered with"
                
                anchors.append({'label': lm['label'], 'dist': dist, 'desc': f"{v_rel} and {h_rel} the {lm['label']}"})

            anchors.sort(key=lambda x: x['dist'])
            
            # Semantic Synthesis
            depth_vibe = "toward the back" if sy < (surface_meta['box'][0] + surface_meta['box'][2])/2 else "near the front"
            primary_desc = anchors[0]['desc'] if anchors else "in an open area"
            sandwich = f" (nestled between {anchors[0]['label']} and {anchors[1]['label']})" if len(anchors) > 1 else ""

            surface_results.append({
                'zone_id': spot['zone_id'],
                'radius': spot['radius'],
                'description': f"Spot is {primary_desc}, {depth_vibe}{sandwich}."
            })
        results[surface_label] = surface_results
    return results

# # # # --- 3. RUN AND PRINT ---
output = calculate_spot_relativity(spots_dict, surfaces_data)

print(output)

# spots_dict = merge_descriptions(spots_dict, output)
# print("SPOTS DICT: : ::    ",spots_dict)

# # for surface, spots in output.items():
# #     print(f"\nSurface: {surface.upper()}")
# #     for s in spots:
# #         print(f"  - {s['description']} (Size allowed: {s['radius']}px radius)")