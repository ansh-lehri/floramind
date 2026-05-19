import math

class SpotSelector:
    # --- CONSTANTS: STYLE CONFIGURATIONS ---
    # These define the "Magnetic Field" rules for each design style.
    STYLE_CONFIGS = {
        "minimalist": {
            "target_distance_cm": 150,  # Goal: Wide spread, balance.
            "tolerance_cm": 50          # Loose tolerance to find corners.
        },
        "boho": {
            "target_distance_cm": 15,   # Goal: Tight clustering.
            "tolerance_cm": 10          # Strict tolerance for coziness.
        },
        "modern": {
            "target_distance_cm": 60,   # Goal: Structured spacing.
            "tolerance_cm": 5           # Strict tolerance for grid-like precision.
        },
        "default": {
            "target_distance_cm": 50,
            "tolerance_cm": 20
        }
    }

    def __init__(self, obj_confidence_threshold=0.15):
        """
        Args:
            obj_confidence_threshold: Objects below this detection score are ignored.
        """
        self.CONFIDENCE_THRESHOLD = obj_confidence_threshold

    def select_best_spots(self, surfaces_data, all_spots_data, target_counts, style="minimalist"):
        """
        Main execution loop.
        
        Args:
            surfaces_data: List of surface dicts (bboxes, labels, surface_objects).
            all_spots_data: Nested dict of spots per surface label.
            target_counts: Dict { 'desk': 2, 'shelf': 1 } (How many plants needed per surface).
            style: String key (e.g., 'minimalist', 'boho').
        """
        final_placements = {}

        # 1. RETRIEVE STYLE PARAMETERS (From Constants)
        config = self.STYLE_CONFIGS.get(style.lower(), self.STYLE_CONFIGS['default'])
        target_dist = config['target_distance_cm']
        tolerance = config['tolerance_cm']


        # Loop through each detected surface independently
        # print(surfaces_data)
        for surface_info in surfaces_data:
            surface_label = surface_info.get('label')
            
            # Get target count for this specific surface
            target_n = target_counts.get(surface_label, 0)
            
            if target_n == 0:
                continue # Skip if no plants needed here

            # Get objects and valid spots for this surface
            surface_objects = surface_info.get('surface_objects', {})
            surface_zones = all_spots_data.get(surface_label, {})

            if not surface_zones:
                print(f"Warning: No valid spots found for surface '{surface_label}'")
                continue

            # 2. FLATTEN CANDIDATES (Convert Zone Dict to List)
            candidates = self._flatten_candidates(surface_zones)

            # 3. FILTER & PRE-CALCULATE (Physics Layer)
            # Remove colliding spots and calculate Base Penalty (Static Map)
            valid_candidates = self._calculate_static_penalties(candidates, surface_objects)

            # 4. ITERATIVE SELECTION (Style Layer)
            # Pick N spots using the "Hero + Neighbor" loop with Style Parameters
            selected_for_surface = self._run_selection_loop(
                valid_candidates, 
                target_n, 
                target_dist, 
                tolerance
            )
            
            final_placements[surface_label] = selected_for_surface

        return final_placements

    def _flatten_candidates(self, surface_zones):
        """
        Converts the nested zone dictionary into a flat list of testable spots.
        Input: {(zone_x, y): {'spots': [(x,y)], 'pot_size_cm': 5}}
        Output: [{'x': 100, 'y': 200, 'radius': 5, 'zone_id': (zone_x, y), 'base_penalty': 0}]
        """
        flat_list = []
        for zone_center, zone_data in surface_zones.items():
            spots = zone_data.get('spots', [])
            radius = zone_data.get('pot_size_cm', 5) # Default safety radius
            
            for spot_coord in spots:
                flat_list.append({
                    'x': spot_coord[0],
                    'y': spot_coord[1],
                    'radius': radius,
                    'zone_id': zone_center, # Track origin zone to prevent picking duplicates
                    'base_penalty': 0.0     # Will be filled in next step
                })
        return flat_list

    def _calculate_static_penalties(self, candidates, surface_objects_dict):
        """
        Phase 1: Filter Collisions & Calculate Object Repulsion (Base Penalty).
        This runs ONCE per surface.
        """
        valid_candidates = []

        # Parse objects into a clean list of BBoxes
        active_objects = []
        for obj_label, obj_list in surface_objects_dict.items():
            for obj_data in obj_list:
                # GATING: Ignore low confidence detections
                if obj_data.get('score', 0) >= self.CONFIDENCE_THRESHOLD:
                    active_objects.append({
                        'bbox': obj_data['box'], # [min_x, min_y, max_x, max_y]
                        'label': obj_label
                    })

        # Process each candidate spot against all objects
        for spot in candidates:
            total_penalty = 0.0
            is_safe = True

            for obj in active_objects:
                bbox = obj['bbox']
                
                # A. CLAMPED DISTANCE (Geometric Truth)
                # Distance from pot center to closest point on the box edge
                dist_to_edge = self._get_clamped_distance(spot, bbox)

                # B. COLLISION CHECK (Hard Filter)
                # If distance < radius, the pot is physically overlapping
                safety_margin = 2.0 
                if dist_to_edge < (spot['radius'] + safety_margin):
                    is_safe = False
                    break # Reject immediately

                # C. DYNAMIC WEIGHT (Projected Size)
                # Calculate how "big" the object looks from this angle
                weight = self._get_dynamic_weight(spot, bbox)

                # D. PENALTY ACCUMULATION
                # Penalty = Weight / Distance
                # Add small epsilon (0.1) to avoid division by zero
                total_penalty += (weight / (dist_to_edge + 0.1))

            if is_safe:
                spot['base_penalty'] = total_penalty
                valid_candidates.append(spot)

        return valid_candidates

    def _run_selection_loop(self, candidates, target_count, target_dist, tolerance):
        """
        Phase 2: The Loop. Selects spots one by one based on Physics + Style.
        """
        selected_spots = []
        
        # Create a working copy of candidates to modify
        pool = candidates[:]

        for _ in range(target_count):
            if not pool:
                break # No more valid spots

            best_spot = None
            best_score = -float('inf')

            for spot in pool:
                # 1. Physics Score (Negative of Penalty)
                # We normalize it (multiply by -1) so higher is better
                score_physics = -spot['base_penalty']

                # 2. Style Score (Interaction with ALREADY SELECTED)
                score_style = 0.0
                if selected_spots:
                    for existing in selected_spots:
                        dist = math.hypot(spot['x'] - existing['x'], spot['y'] - existing['y'])
                        
                        # The Universal Spring Formula (Gaussian Bell Curve)
                        # Reward distances close to 'target_dist'
                        bell_curve = math.exp(-((dist - target_dist)**2) / (2 * tolerance**2))
                        
                        # Weight factor (100) to ensure style competes with physics
                        score_style += (100.0 * bell_curve)

                # 3. Total Score
                total_score = score_physics + score_style

                if total_score > best_score:
                    best_score = total_score
                    best_spot = spot

            if best_spot:
                selected_spots.append(best_spot)
                
                # Remove selected spot from pool
                pool.remove(best_spot)
                
                # CRITICAL: Remove other spots from the SAME ZONE 
                # (Prevents picking a 'Solitaire' and a 'Duo' from the same physical circle)
                pool = [c for c in pool if c['zone_id'] != best_spot['zone_id']]

        return selected_spots

    def _get_clamped_distance(self, spot, bbox):
        """
        Calculates Euclidean distance from point to the CLOSEST POINT on the rect edge.
        """
        box_min_x, box_min_y, box_max_x, box_max_y = bbox

        # Clamp X and Y to the box range
        closest_x = max(box_min_x, min(spot['x'], box_max_x))
        closest_y = max(box_min_y, min(spot['y'], box_max_y))

        return math.hypot(spot['x'] - closest_x, spot['y'] - closest_y)

    def _get_dynamic_weight(self, spot, bbox):
        """
        Calculates 'Apparent Size' of object based on angle of approach.
        """
        box_min_x, box_min_y, box_max_x, box_max_y = bbox
        
        width = box_max_x - box_min_x
        height = box_max_y - box_min_y
        
        center_x = (box_min_x + box_max_x) / 2
        center_y = (box_min_y + box_max_y) / 2

        dx = abs(spot['x'] - center_x)
        dy = abs(spot['y'] - center_y)

        if (dx + dy) == 0:
            return max(width, height)

        # Weighted average of dimensions based on approach vector
        # If approaching vertically (large dy), Width matters more.
        # If approaching horizontally (large dx), Height matters more.
        apparent_size = ((width * dy) + (height * dx)) / (dx + dy)
        
        return apparent_size
    


if __name__ == "__main__":
    
    spot_selector = SpotSelector()
    print(spot_selector.select_best_spots(
        all_spots_data = {'desk': {(847, 717): {'spots': [(847, 717)], 'placement_type': 'solitaire', 'pot_size_type': 'large', 'pot_size_cm': 25}, (606, 712): {'spots': [(600.65, 712), (611.35, 712)], 'placement_type': 'duo', 'pot_size_type': 'small', 'pot_size_cm': 5}}, 'shelves': {(514, 47): {'spots': [(514, 47)], 'placement_type': 'solitaire', 'pot_size_type': 'small', 'pot_size_cm': 5}, (565, 47): {'spots': [(565, 47)], 'placement_type': 'solitaire', 'pot_size_type': 'small', 'pot_size_cm': 5}}, 'cabinets': {}},
        surfaces_data = [{'detection_id': 'Det-0', 'box': [23.095857620239258, 529.2359619140625, 1197.255615234375, 1123.7977294921875], 'label': 'desk', 'score': 0.8088564276695251, 'surface_objects': {'laptop': [{'detection_id': 'Det-1', 'box': [668.05322265625, 557.3668212890625, 808.9868774414062, 664.8502197265625], 'score': 0.6918833255767822}], 'book': [{'detection_id': 'Det-6', 'box': [868.5491333007812, 562.8452758789062, 966.6201171875, 612.4763793945312], 'score': 0.31333667039871216}, {'detection_id': 'Det-22', 'box': [187.51736450195312, 653.6232299804688, 300.3092041015625, 726.3746337890625], 'score': 0.06677267700433731}], 'papers': [{'detection_id': 'Det-9', 'box': [546.5347290039062, 752.875244140625, 662.5985717773438, 803.3963623046875], 'score': 0.15325835347175598}], 'cup': [{'detection_id': 'Det-14', 'box': [583.205078125, 645.3417358398438, 616.1010131835938, 673.3270874023438], 'score': 0.11841446906328201}], 'decorative objects': [{'detection_id': 'Det-27', 'box': [137.68939208984375, 622.86572265625, 300.5892333984375, 731.8681030273438], 'score': 0.05944658815860748}]}}, {'detection_id': 'Det-2', 'box': [1.2434507608413696, 0.0, 680.0147094726562, 650.3020629882812], 'label': 'cabinet', 'score': 0.6286585330963135, 'surface_objects': {'vases': [{'detection_id': 'Det-4', 'box': [229.84832763671875, 201.81613159179688, 299.18817138671875, 300.4993591308594], 'score': 0.3632693886756897}, {'detection_id': 'Det-5', 'box': [234.00189208984375, 227.05618286132812, 265.7699890136719, 299.2893371582031], 'score': 0.3481822907924652}, {'detection_id': 'Det-7', 'box': [264.1808166503906, 204.24949645996094, 294.673583984375, 295.8877868652344], 'score': 0.23414798080921173}, {'detection_id': 'Det-12', 'box': [264.7947692871094, 251.58792114257812, 298.56884765625, 297.3941650390625], 'score': 0.12713390588760376}, {'detection_id': 'Det-17', 'box': [276.849609375, 324.257568359375, 301.0628967285156, 387.0576477050781], 'score': 0.10090915858745575}, {'detection_id': 'Det-23', 'box': [582.5355224609375, 23.361724853515625, 627.3801879882812, 72.79938507080078], 'score': 0.06637950986623764}], 'decorative objects': [{'detection_id': 'Det-10', 'box': [220.65036010742188, 246.52359008789062, 562.7908935546875, 406.20208740234375], 'score': 0.1487533450126648}, {'detection_id': 'Det-11', 'box': [271.4976806640625, 316.2113037109375, 316.7903137207031, 389.6321716308594], 'score': 0.12751473486423492}, {'detection_id': 'Det-19', 'box': [488.3213806152344, 18.748287200927734, 636.9467163085938, 82.30104064941406], 'score': 0.07762294262647629}, {'detection_id': 'Det-29', 'box': [500.21759033203125, 24.86061668395996, 524.422119140625, 60.483238220214844], 'score': 0.052104104310274124}], 'book': [{'detection_id': 'Det-24', 'box': [330.9667663574219, 206.76681518554688, 397.0913391113281, 284.1910705566406], 'score': 0.0657835453748703}, {'detection_id': 'Det-26', 'box': [372.8101806640625, 332.2220458984375, 453.4325866699219, 364.4623718261719], 'score': 0.06196916475892067}, {'detection_id': 'Det-28', 'box': [582.0713500976562, 265.4932556152344, 663.3170776367188, 330.11126708984375], 'score': 0.05486700311303139}]}}, {'detection_id': 'Det-3', 'box': [12.27025032043457, 17.53766441345215, 221.41929626464844, 353.7499694824219], 'label': 'cabinet', 'score': 0.4194171130657196, 'surface_objects': {}}, {'detection_id': 'Det-8', 'box': [421.2620544433594, 0.1802729070186615, 669.2307739257812, 96.21027374267578], 'label': 'shelves', 'score': 0.2187352031469345, 'surface_objects': {'decorative objects': [{'detection_id': 'Det-19', 'box': [488.3213806152344, 18.748287200927734, 636.9467163085938, 82.30104064941406], 'score': 0.07762294262647629}, {'detection_id': 'Det-29', 'box': [500.21759033203125, 24.86061668395996, 524.422119140625, 60.483238220214844], 'score': 0.052104104310274124}], 'vases': [{'detection_id': 'Det-23', 'box': [582.5355224609375, 23.361724853515625, 627.3801879882812, 72.79938507080078], 'score': 0.06637950986623764}]}}, {'detection_id': 'Det-13', 'box': [219.5186767578125, 370.8558349609375, 394.58551025390625, 587.92333984375], 'label': 'cabinet', 'score': 0.11843934655189514, 'surface_objects': {}}, {'detection_id': 'Det-16', 'box': [537.2528076171875, 317.3507995605469, 676.8545532226562, 504.5061340332031], 'label': 'cabinet', 'score': 0.10165370255708694, 'surface_objects': {}}, {'detection_id': 'Det-18', 'box': [275.55328369140625, 530.7296752929688, 1191.1810302734375, 883.4686279296875], 'label': 'desk', 'score': 0.09135502576828003, 'surface_objects': {'laptop': [{'detection_id': 'Det-1', 'box': [668.05322265625, 557.3668212890625, 808.9868774414062, 664.8502197265625], 'score': 0.6918833255767822}], 'book': [{'detection_id': 'Det-6', 'box': [868.5491333007812, 562.8452758789062, 966.6201171875, 612.4763793945312], 'score': 0.31333667039871216}], 'papers': [{'detection_id': 'Det-9', 'box': [546.5347290039062, 752.875244140625, 662.5985717773438, 803.3963623046875], 'score': 0.15325835347175598}], 'cup': [{'detection_id': 'Det-14', 'box': [583.205078125, 645.3417358398438, 616.1010131835938, 673.3270874023438], 'score': 0.11841446906328201}]}}, {'detection_id': 'Det-20', 'box': [387.7898254394531, 342.42578125, 540.88623046875, 551.0892944335938], 'label': 'cabinet', 'score': 0.07300885766744614, 'surface_objects': {'book': [{'detection_id': 'Det-26', 'box': [372.8101806640625, 332.2220458984375, 453.4325866699219, 364.4623718261719], 'score': 0.06196916475892067}]}}, {'detection_id': 'Det-21', 'box': [219.90850830078125, 128.85292053222656, 672.94140625, 307.8538818359375], 'label': 'shelves', 'score': 0.0729372501373291, 'surface_objects': {'vases': [{'detection_id': 'Det-4', 'box': [229.84832763671875, 201.81613159179688, 299.18817138671875, 300.4993591308594], 'score': 0.3632693886756897}, {'detection_id': 'Det-5', 'box': [234.00189208984375, 227.05618286132812, 265.7699890136719, 299.2893371582031], 'score': 0.3481822907924652}, {'detection_id': 'Det-7', 'box': [264.1808166503906, 204.24949645996094, 294.673583984375, 295.8877868652344], 'score': 0.23414798080921173}, {'detection_id': 'Det-12', 'box': [264.7947692871094, 251.58792114257812, 298.56884765625, 297.3941650390625], 'score': 0.12713390588760376}], 'book': [{'detection_id': 'Det-24', 'box': [330.9667663574219, 206.76681518554688, 397.0913391113281, 284.1910705566406], 'score': 0.0657835453748703}, {'detection_id': 'Det-28', 'box': [582.0713500976562, 265.4932556152344, 663.3170776367188, 330.11126708984375], 'score': 0.05486700311303139}]}}, {'detection_id': 'Det-25', 'box': [1133.892333984375, 368.62139892578125, 1198.962158203125, 476.92095947265625], 'label': 'shelves', 'score': 0.06465498358011246, 'surface_objects': {}}, {'detection_id': 'Det-30', 'box': [271.8270263671875, 133.1572265625, 667.1868286132812, 202.861328125], 'label': 'shelves', 'score': 0.051432956010103226, 'surface_objects': {}}],
        target_counts = {"desk": 1, "shelves": 2}
    ))