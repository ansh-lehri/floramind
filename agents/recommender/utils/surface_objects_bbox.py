"""
Surface Objects Extractor

Given detection results from a DL model, this script:
1. Takes a list of primary surfaces (e.g., ['desk', 'cabinet', 'shelves'])
2. For each primary surface, finds all objects whose bboxes fall within it
3. Returns a structured result with surface -> contained objects mapping
"""

import json
from typing import Any


def bbox_is_inside(inner: dict, outer: dict, threshold: float = 0.5) -> bool:
    """
    Check if inner bbox is inside outer bbox.
    
    Args:
        inner: Dict with x0, y0, x1, y1 keys
        outer: Dict with x0, y0, x1, y1 keys  
        threshold: Fraction of inner bbox area that must be inside outer (0-1)
    
    Returns:
        True if inner is sufficiently inside outer
    """
    # Calculate intersection
    ix0 = max(inner['x0'], outer['x0'])
    iy0 = max(inner['y0'], outer['y0'])
    ix1 = min(inner['x1'], outer['x1'])
    iy1 = min(inner['y1'], outer['y1'])
    
    # No intersection
    if ix0 >= ix1 or iy0 >= iy1:
        return False
    
    intersection_area = (ix1 - ix0) * (iy1 - iy0)
    inner_area = (inner['x1'] - inner['x0']) * (inner['y1'] - inner['y0'])
    
    if inner_area == 0:
        return False
    
    return (intersection_area / inner_area) >= threshold


def extract_surface_objects(
    detections: dict[str, dict],
    primary_surfaces: list[str],
    containment_threshold: float = 0.5,
    min_score: float = 0.0
) -> list[dict[str, Any]]:
    """
    Extract objects contained within each primary surface.
    
    Args:
        detections: Dict of detection results from model
                   Format: {"Det-0": {"x0": ..., "y0": ..., "x1": ..., "y1": ..., "score": ..., "cls": ...}, ...}
        primary_surfaces: List of surface class names to use as containers (e.g., ['desk', 'cabinet'])
        containment_threshold: Fraction of object bbox that must be inside surface to count as contained
        min_score: Minimum detection score to consider
    
    Returns:
        List of surface objects with their contained objects
    """
    results = []
    
    # First, find all primary surface detections
    surface_detections = []
    other_detections = []
    
    for det_id, det in detections.items():
        print("Y")
        if det['score'] < min_score:
            print(1)
            continue
            
        if det['cls'] in primary_surfaces:
            surface_detections.append((det_id, det))
        else:
            other_detections.append((det_id, det))
    
    # Sort surfaces by score (highest first) to prioritize better detections
    surface_detections.sort(key=lambda x: x[1]['score'], reverse=True)
    
    #print(surface_detections)
    # For each surface, find contained objects
    for surf_id, surface in surface_detections:
        #print("HELLO")
        surface_result = {
            'detection_id': surf_id,
            'box': [surface['x0'], surface['y0'], surface['x1'], surface['y1']],
            'label': surface['cls'],
            'score': surface['score'],
            'surface_objects': {}
        }
        
        # Check each non-surface object
        for obj_id, obj in other_detections:
            if bbox_is_inside(obj, surface, threshold=containment_threshold):
                obj_label = obj['cls']
                obj_data = {
                    'detection_id': obj_id,
                    'box': [obj['x0'], obj['y0'], obj['x1'], obj['y1']],
                    'score': obj['score']
                }
                
                # Always store as list for consistent structure
                if obj_label not in surface_result['surface_objects']:
                    surface_result['surface_objects'][obj_label] = []
                surface_result['surface_objects'][obj_label].append(obj_data)
        
        results.append(surface_result)
        #print("RESULTS: : : : :     ",results)
    
    return results


# Example usage
if __name__ == "__main__":
    # Sample detection results
    sample_detections = {"Det-0": {"x0": 23.095857620239258, "y0": 529.2359619140625, "x1": 1197.255615234375, "y1": 1123.7977294921875, "score": 0.8088564276695251, "cls": "desk"}, "Det-1": {"x0": 668.05322265625, "y0": 557.3668212890625, "x1": 808.9868774414062, "y1": 664.8502197265625, "score": 0.6918833255767822, "cls": "laptop"}, "Det-2": {"x0": 1.2434507608413696, "y0": 0.0, "x1": 680.0147094726562, "y1": 650.3020629882812, "score": 0.6286585330963135, "cls": "cabinet"}, "Det-3": {"x0": 12.27025032043457, "y0": 17.53766441345215, "x1": 221.41929626464844, "y1": 353.7499694824219, "score": 0.4194171130657196, "cls": "cabinet"}, "Det-4": {"x0": 229.84832763671875, "y0": 201.81613159179688, "x1": 299.18817138671875, "y1": 300.4993591308594, "score": 0.3632693886756897, "cls": "vases"}, "Det-5": {"x0": 234.00189208984375, "y0": 227.05618286132812, "x1": 265.7699890136719, "y1": 299.2893371582031, "score": 0.3481822907924652, "cls": "vases"}, "Det-6": {"x0": 868.5491333007812, "y0": 562.8452758789062, "x1": 966.6201171875, "y1": 612.4763793945312, "score": 0.31333667039871216, "cls": "book"}, "Det-7": {"x0": 264.1808166503906, "y0": 204.24949645996094, "x1": 294.673583984375, "y1": 295.8877868652344, "score": 0.23414798080921173, "cls": "vases"}, "Det-8": {"x0": 421.2620544433594, "y0": 0.1802729070186615, "x1": 669.2307739257812, "y1": 96.21027374267578, "score": 0.2187352031469345, "cls": "shelves"}, "Det-9": {"x0": 546.5347290039062, "y0": 752.875244140625, "x1": 662.5985717773438, "y1": 803.3963623046875, "score": 0.15325835347175598, "cls": "papers"}, "Det-10": {"x0": 220.65036010742188, "y0": 246.52359008789062, "x1": 562.7908935546875, "y1": 406.20208740234375, "score": 0.1487533450126648, "cls": "decorative objects"}, "Det-11": {"x0": 271.4976806640625, "y0": 316.2113037109375, "x1": 316.7903137207031, "y1": 389.6321716308594, "score": 0.12751473486423492, "cls": "decorative objects"}, "Det-12": {"x0": 264.7947692871094, "y0": 251.58792114257812, "x1": 298.56884765625, "y1": 297.3941650390625, "score": 0.12713390588760376, "cls": "vases"}, "Det-13": {"x0": 219.5186767578125, "y0": 370.8558349609375, "x1": 394.58551025390625, "y1": 587.92333984375, "score": 0.11843934655189514, "cls": "cabinet"}, "Det-14": {"x0": 583.205078125, "y0": 645.3417358398438, "x1": 616.1010131835938, "y1": 673.3270874023438, "score": 0.11841446906328201, "cls": "cup"}, "Det-15": {"x0": 1140.4420166015625, "y0": 296.7983703613281, "x1": 1166.9923095703125, "y1": 338.5198059082031, "score": 0.11374800652265549, "cls": "decorative objects"}, "Det-16": {"x0": 537.2528076171875, "y0": 317.3507995605469, "x1": 676.8545532226562, "y1": 504.5061340332031, "score": 0.10165370255708694, "cls": "cabinet"}, "Det-17": {"x0": 276.849609375, "y0": 324.257568359375, "x1": 301.0628967285156, "y1": 387.0576477050781, "score": 0.10090915858745575, "cls": "vases"}, "Det-18": {"x0": 275.55328369140625, "y0": 530.7296752929688, "x1": 1191.1810302734375, "y1": 883.4686279296875, "score": 0.09135502576828003, "cls": "desk"}, "Det-19": {"x0": 488.3213806152344, "y0": 18.748287200927734, "x1": 636.9467163085938, "y1": 82.30104064941406, "score": 0.07762294262647629, "cls": "decorative objects"}, "Det-20": {"x0": 387.7898254394531, "y0": 342.42578125, "x1": 540.88623046875, "y1": 551.0892944335938, "score": 0.07300885766744614, "cls": "cabinet"}, "Det-21": {"x0": 219.90850830078125, "y0": 128.85292053222656, "x1": 672.94140625, "y1": 307.8538818359375, "score": 0.0729372501373291, "cls": "shelves"}, "Det-22": {"x0": 187.51736450195312, "y0": 653.6232299804688, "x1": 300.3092041015625, "y1": 726.3746337890625, "score": 0.06677267700433731, "cls": "book"}, "Det-23": {"x0": 582.5355224609375, "y0": 23.361724853515625, "x1": 627.3801879882812, "y1": 72.79938507080078, "score": 0.06637950986623764, "cls": "vases"}, "Det-24": {"x0": 330.9667663574219, "y0": 206.76681518554688, "x1": 397.0913391113281, "y1": 284.1910705566406, "score": 0.0657835453748703, "cls": "book"}, "Det-25": {"x0": 1133.892333984375, "y0": 368.62139892578125, "x1": 1198.962158203125, "y1": 476.92095947265625, "score": 0.06465498358011246, "cls": "shelves"}, "Det-26": {"x0": 372.8101806640625, "y0": 332.2220458984375, "x1": 453.4325866699219, "y1": 364.4623718261719, "score": 0.06196916475892067, "cls": "book"}, "Det-27": {"x0": 137.68939208984375, "y0": 622.86572265625, "x1": 300.5892333984375, "y1": 731.8681030273438, "score": 0.05944658815860748, "cls": "decorative objects"}, "Det-28": {"x0": 582.0713500976562, "y0": 265.4932556152344, "x1": 663.3170776367188, "y1": 330.11126708984375, "score": 0.05486700311303139, "cls": "book"}, "Det-29": {"x0": 500.21759033203125, "y0": 24.86061668395996, "x1": 524.422119140625, "y1": 60.483238220214844, "score": 0.052104104310274124, "cls": "decorative objects"}, "Det-30": {"x0": 271.8270263671875, "y0": 133.1572265625, "x1": 667.1868286132812, "y1": 202.861328125, "score": 0.051432956010103226, "cls": "shelves"}}
    
    primary_surfaces = ["desk", "cabinet", "shelves"]
    
    results = extract_surface_objects(sample_detections, primary_surfaces)
    print(json.dumps(results, indent=2))
    print(results)