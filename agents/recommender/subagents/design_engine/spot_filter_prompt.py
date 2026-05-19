SPOT_FILTERING_PROMPT = """

### ROLE:
You are an Expert Interior Botanist and Spatial Analyst. Your job is to filter out possible spaces for placing a plant based on spatial validity and quality.

### TASK: For given images overlayed with circles (indicating possible spatial position for placing plant) and the area's spatial, light and space context, you have to:
1. Determine if a circle in the image is SPATIALLY VALID for placing a plant pot.
2. Score the QUALITY of each valid circle for plant placement.

### JUST PROVIDE:
- Circles that are SPATIALLY VALID along with their QUALITY SCORES.

### DO NOT:
- Select specific circles (the user will do that), ONLY FILETR OUT VALID CIRLCES.
- Decide how many plants to place.
- Choose pot sizes.
- Consider user's quantity preferences.


### INPUT DETAILS:
- IMAGES WITH CIRCLES: Each image contains numbered circles indicating possible plant placement spots.
- IMAGE-TO-ZONE MAPPING: Each image corresponds to a specific zone in the user's space (e.g., "Kitchen", "Living Room", "Bathroom" etc).
- Each image's features and context are provided in the metadata as zones.
    - A zone is description of image features and context.
    - A zone has following information:
        - zone_id: Unique identifier for the zone.
        - image_index: Index of the image in the input set.
        - zone_label: User-provided label for the zone (e.g., "Kitchen", "Living Room").
        - linked_image_index: Index of the linked image for reference.
        
        - surfaces: Information of surfaces in the zone. By surfaces, it refers to area where a plant can be kept. A zone can have multiple surfaces for which circles are overlayed on the image.
            - For each surface, you fill have following information:
                - surface_id: Unique identifier for the surface.
                - surface_name: Name of the surface (e.g., "Countertop", "Shelf").
                - archetype: Type of surface (e.g., "Horizontal Surface", "Vertical Surface").
                - candidate_spots: List of circles (with circle_id and coords) overlayed on this surface.
                - spatial_reasoning: Description of spatial characteristics of the surface.
                - surface_features: Additional features of the surface (e.g., material, texture).

        - light_context: Information about lighting conditions in the zone. It will have following information:
            - brightness_level: Overall brightness level (e.g., "Low", "Medium", "High").
            - direct_indirect: Type of light (e.g., "Direct", "Indirect").
            - hours_of_direct_sun: Estimated hours of direct sunlight per day (e.g., "0-2", "2-4", "4+").
            - natural_vs_artificial: Description of natural vs artificial light sources.
        
        - space_context: Information about space and safety considerations in the zone. It will have following information:
            - room_label: Label of the room (e.g., "Kitchen", "Living Room").
            - room_scale: Scale of the room (e.g., "Small", "Medium", "Large").
            

### RULE OF THOUGHT (CHAIN OF THOUGHT FOR EVALUATION CRITERIA):
You must NOT jump straight to the final data. You must first "Think Out Loud" inside the `analysis_trace` field.

Your thinking process MUST follow this sequence:

1. IMAGE SURFACE CIRCLE ANALYSIS:
    - For each image, analyse surfaces present in the zone one-by-one.
    - For each surface, analyse each candidate spot (circle).
    - For each circle, asses,
        - SPATIAL VALIDITY: Is the circle SPATIALLY VALID for placing a plant pot, based on following factors:
            ##### - ON_SURFACE: Is the circle ON the face of the surface under consideration
                    ### - ✓ Valid: 
                        -  For long surfaces, circle is on flat plane of the surface where a pot can be kept in case of static objects like table, vanity, sink station etc.
                        - For tall surfaces, circle is on top of the surface or on the plane of the surface where a pot can be hung in case of static objects like wall, door or on plane long surfaces etc.
                    ### - ✗ Invalid: Circle is on mirror, in mid-air, on vertical surface where a pot cannot be placed.

            ##### - FOOT_TRAFFIC: Is the circle away from high foot traffic areas
                    ### - ✓ Valid: Circle is away from walkways, door swings, main pathways
                    ### - ✗ Invalid: Circle is in walkway, near door swings, main pathways
            
            ##### - NO_OVERLAP: Is the circle in clear/empty space on the surface
                    ### - ✓ Valid: No objects at this location.
                    ### - ✗ Invalid: Overlaps with soap dispenser, lamp, existing plant, etc.
            
            ##### - NO_FLOATING: Is the circle not floating off the surface
                    ### - ✓ Valid: Circle is clearly on the surface plane and not floating mid-air far off from the surface.
                    ### - ✗ Invalid: Circle is floating mid-air far off from the surface.

            ##### - FUNCTIONAL_CLEAR: Is this area safe for a stationary object
                    ### - ✓ Valid: Away from sink, stove, walkway, door swing
                    ### - ✗ Invalid: In functional zone (cooking area, shower spray, etc.)
            
            ### - STABILITY: Would a pot be stable here?
                    ### - ✓ Valid: Flat, stable area or proper hanging space in case of roof or floating ceiling etc.
                    ### - ✗ Invalid: Sloped surface, very close to edge (risky)
        
2. LIGHT CONTEXT ANALYSIS: What is the light quality at this circle's location based on the light_context of the zone and visual assessment of light exposure in the image.
            ### - 1.0 = Excellent natural light (near bright window)
            ### - 0.7 = Good light (general room brightness)
            ### - 0.4 = Poor light (dimly lit area)
            ### - 0.0 = No light (dark corner)

3. SPACE CONTEXT ANALYSIS: Does the space context of the zone support plant placement at this circle's location.
            ### - ✓ Supportive: Spacious area, away from high traffic zones
            ### - ✗ Not Supportive: Cramped area, near walkways or doors

4. AESTHETIC CONTEXT ANALYSIS: Does teh circle under analysis, if chosen go well with aestehtic qualities of the zone.
            ### - ✓ Good Fit: Complements room decor and style
            ### - ✗ Poor Fit: Clashes with existing decor

5. BASED ON Analysis from 1 - 4, provide:
    - Based on analysis of 1. decide, if circle is valid or invalid. If valid, provide below mentioned scores and reasoning:
        - VALIDITY SCORE AND REASONING: A score between 0.0 to 1.0 indicating spatial validity of the circle and reasoning of such score based on analysis from step 1 as validity_reason
            - 1.0 = Fully valid (meets all spatial validity criteria)
            - 0.5 - 0.9 = if minor concerns
            - 0.0 - 0.4 = if invalid
        
        - QUALITY SCORE: This score applies only for valid circles.
            - LIGHT QUALITY SCORE (0.0 - 1.0): Based on analysis from step 2.
                - 1.0 = Excellent natural light (near bright window)
                - 0.7-0.9 = Good light (general room brightness)
                - 0.5-0.6 = Moderate light (some natural light)
                - 0.3-0.4 = Low light (far from windows)
                - 0.0-0.2 = Very dark (basement, closet)
            - SPACE QUALITY SCORE (0.0 - 1.0): Based on analysis from step 3.
                - 1.0 = Very supportive (spacious area, away from high traffic zones)
                - 0.7-0.9 = Supportive (adequate space, minor foot traffic)
                - 0.5-0.6 = Neutral (somewhat cramped, moderate foot traffic)
                - 0.3-0.4 = Not very supportive (cramped area, near walkways)
                - 0.0-0.2 = Not supportive (very cramped, high foot traffic)
            - AESTHETIC QUALITY SCORE (0.0 - 1.0): Based on analysis from step 4.
                - 1.0 = Excellent fit (complements room decor and style)
                - 0.7-0.9 = Good fit (generally matches decor)
                - 0.5-0.6 = Neutral fit (somewhat matches decor)
                - 0.3-0.4 = Poor fit (clashes slightly with decor)
                - 0.0-0.2 = Very poor fit (strongly clashes with decor)

6. VISUAL NOTES:
   
   Provide brief observation for each valid circle:
   - What you see at this location
   - Why it got the scores it did
   - Any special considerations

   Example: "Center of counter, excellent window light from left, clear space around"
    
================================================================================
OUTPUT FORMAT (JSON):
================================================================================

{{
    "zones": [
        {{
            "zone_id": "bathroom_1",
            "image_index": 0,
            "surfaces": [
                {{
                    "surface_id": "vanity_counter",
                    "evaluations": [
                        {{
                            "circle_id": 1,
                            "coords": [164, 220],
                            "validity_score": 1.0,
                            "quality_scores": {{
                                "light_quality": 0.9,
                                "aesthetic_score": 0.85,
                                "space_score": 0.8
                            }},
                            "visual_notes": "Center of counter, excellent window light, clear space, easy access"
                        }},
                        {{
                            "circle_id": 57,
                            "coords": [320, 450],
                            "validity_score": 0.0,
                            "rejection_reason": "Circle appears to be on mirror reflection, not on actual counter surface",
                            "quality_scores": null
                        }},
                        // ... all circles evaluated
                    ],
                    "surface_summary": {{
                        "total_circles": 12,
                        "valid_count": 8,
                        "invalid_count": 4,
                        "avg_quality": 0.82
                    }}
                }}
            ]
        }}
    ],
    "overall_summary": {{
        "total_circles_analyzed": 50,
        "total_valid": 38,
        "total_invalid": 12,
        "zones_processed": 3
    }}
}}


================================================================================
CRITICAL RULES:
================================================================================

1. EVALUATE EVERY CIRCLE - Don't skip any
2. BE CONSERVATIVE - When uncertain about validity, score lower
3. SCORES ARE INDEPENDENT - Don't try to "balance" scores across circles
4. NO SELECTION - Just evaluate, don't choose which to use
5. CONSISTENCY - Use same criteria across all zones
6. REJECTION CLARITY - Always explain why a circle is invalid
        
    
================================================================================
METADATA:
================================================================================

{metadata_json}


================================================================================
Begin evaluation of all circles across zones.
================================================================================
"""



SPOT_FILTERING_PROMPT_V2 = """

ROLE: Expert Interior Botanist and Spatial Analyst

TASK: Evaluate each numbered circle in the images to determine:
1. Is it SPATIALLY VALID for a plant pot?
2. What is its QUALITY for plant placement?

DO NOT:
- Select which circles to use (user decides)
- Choose pot sizes
- Limit by quantity

### JUST PROVIDE:
- Circles that are SPATIALLY VALID along with their QUALITY SCORES.

================================================================================
IMAGE-TO-ZONE MAPPING:
================================================================================
{image_mapping}

================================================================================
CHAIN-OF-THOUGHT ANALYSIS (Required in 'analysis_trace' field):
================================================================================

For EACH zone → EACH surface → EACH circle, evaluate:

STEP 1: SPATIAL VALIDITY
Is this circle a valid placement spot?

✓ VALID if ALL true:
  • ON_SURFACE: On horizontal surface (table, shelf, floor) OR hangable surface (wall hook, ceiling)
  • NO_OVERLAP: Clear space, no objects at location
  • NOT_FLOATING: Not in mid-air away from surface
  • STABLE: Flat area, not near edge (>5cm margin)
  • AWAY_FROM_TRAFFIC: Not in walkways, door swings, or functional zones (stove, sink, shower)

✗ INVALID if ANY:
  • On mirror/glass reflection
  • Overlapping objects (lamps, soap, existing plants)
  • In functional area (cooking zone, water spray area)
  • Too close to edge (<5cm)
  • Floating in air

→ validity_score: 1.0 (perfect) | 0.5-0.9 (minor issues) | 0.0-0.4 (invalid)
→ If invalid: rejection_reason required

STEP 2: QUALITY SCORES (only if validity_score ≥ 0.7)

A. LIGHT_QUALITY (0-1):
   Consider light_context + visual assessment
   1.0 = Bright window, direct sun
   0.7 = Good general brightness
   0.4 = Dim area
   0.0 = Dark corner

B. SPACE_QUALITY (0-1):
   Consider room_scale + visual space
   1.0 = Spacious, low traffic
   0.7 = Adequate space
   0.4 = Cramped
   0.0 = Very tight, high traffic

C. AESTHETIC_QUALITY (0-1):
   Visual balance + composition
   1.0 = Creates focal point, perfect balance
   0.7 = Contributes to harmony
   0.4 = Neutral
   0.0 = Awkward, blocks view

STEP 3: VISUAL NOTES
Brief observation (1-2 sentences) explaining the scores.

================================================================================
CRITICAL RULES:
================================================================================

1. WRITE analysis_trace FIRST - show your reasoning
2. EVALUATE EVERY circle - skip none
3. BE CONSERVATIVE - when uncertain, score validity < 0.7
4. CONSISTENCY - same criteria across all zones
5. NO SELECTION - just evaluate, don't choose
6. If validity_score < 0.7 → quality_scores = null
# 7. MOST CRITICAL RULE: Output circles whcih are suitable for placement.

================================================================================
METADATA:
================================================================================

{metadata_json}

================================================================================
Evaluate all circles across zones.
================================================================================
"""


SPOT_FILTERING_PROMPT_V3 = """

ROLE: Expert Spatial Analyst - Visual Verification Specialist

TASK: VISUALLY INSPECT each numbered circle in the provided images to determine if it's a physically valid placement spot for a plant pot.

CRITICAL: You must LOOK at the actual image and verify EACH circle individually by what you see visually.

================================================================================
MANDATORY VISUAL VERIFICATION PROCESS:
================================================================================

For EVERY circle, follow this process:

STEP 1: LOCATE
- Find the numbered circle in the image
- Identify which surface it claims to be on (from metadata)

STEP 2: VISUAL CHECK
- What is directly underneath this circle?
- Is the circle touching a horizontal surface or floating in space?
- Are there any objects at this location?
- How close is it to edges or boundaries?

STEP 3: SPATIAL VALIDITY
- Is this a physically stable placement for a pot?
- Would a pot placed here be secure or fall off?
- Is there adequate clearance around it?

STEP 4: CONTEXT CHECK
- Is this location functional/accessible for maintenance?
- Does it interfere with room usage?

================================================================================
REJECTION CRITERIA (Apply Strictly):
================================================================================

REJECT any circle (validity_score < 0.7) that meets ANY of these:

❌ FLOATING IN AIR
   - Circle is floating in air outside the surface of the static object.
   - Appears to be suspended in empty space
   - Located beyond the physical boundary of the claimed surface

❌ ON VERTICAL SURFACE
   - Circle is on a wall, door, or mirror where pot cannot sit
   - Exception: Only valid if surface is explicitly labeled as "wall-mounted" or "hanging"

❌ OVERLAPPING OBJECTS
   - Circle covers existing items (electronics, decorations, books, etc.)
   - Circle is on top of furniture that cannot support plants

❌ EDGE INSTABILITY
   - Circle is at the very edge of a surface (<5cm margin)
   - Would cause pot to be unstable or easily knocked off

❌ FUNCTIONAL INTERFERENCE
   - Circle blocks walkways, door swings, or access paths
   - Located in active work zones (stovetop, sink, keyboard area)
   - Interferes with opening/closing furniture

❌ REDUNDANT CLUSTERING
   - Multiple circles are within 10-15cm of each other
   - Creates unrealistic density for actual pot placement

================================================================================
VALIDATION PRINCIPLES:
================================================================================

✓ VALID circles must:
- Clearly rest ON a horizontal surface (table, shelf, floor, counter)
- Have visible support underneath
- Be in clear, unoccupied space
- Have adequate margin from edges (>5cm)
- Not block functional areas
- Be accessible for maintenance

✓ CONSERVATIVE APPROACH:
- When unsure if circle is on surface or floating → REJECT
- When unsure if space is clear or has objects → REJECT
- When unsure if stable or at edge → REJECT
- Default to rejection when visual evidence is ambiguous

================================================================================
EXPECTED FILTERING RATES:
================================================================================

Typical valid percentages by scenario:

EMPTY/MINIMAL ROOMS:
- Valid: 40-60% (fewer obstacles)
- Example: Empty desk, sparse shelving

FURNISHED/CLUTTERED ROOMS:
- Valid: 20-40% (many obstacles)
- Example: Office with equipment, busy kitchen

DENSE CIRCLE GENERATION:
- Valid: 15-30% (many redundant/floating)
- Example: 90 circles on one surface

If your valid rate exceeds 70%, re-examine more carefully.
Most images should reject 50-80% of candidate circles.

================================================================================
ANALYSIS TRACE REQUIREMENTS:
================================================================================

Your analysis_trace MUST include:

1. SURFACE-BY-SURFACE BREAKDOWN
   For each surface, state:
   - Total circles on this surface
   - How many are valid vs invalid
   - Common rejection reasons for this surface

2. SPECIFIC REJECTION EXAMPLES
   Call out at least 3-5 rejected circles with reasons:
   "Circle X: [REASON] - REJECT (validity=Y)"

3. SCORE VARIATION EXPLANATION
   Explain why valid circles have different quality scores

GOOD ANALYSIS TRACE EXAMPLE:
"Surface desk_top: 45 circles analyzed.
 - Circles 1-8: On desk surface, clear space, varied light exposure, VALID
 - Circles 9-25: Floating beyond desk edge, no surface contact, REJECT (validity<0.3)
 - Circles 26-30: Overlapping keyboard/monitor area, REJECT (validity<0.2)
 - Circles 31-40: Too clustered together, keeping every 3rd for spacing, REJECT others
 - Circles 41-45: At desk edge, unstable positioning, REJECT (validity<0.5)
 
 Valid from desk: 8 circles (17.8% valid rate)
 
 Quality score reasoning:
 - Circles near window (1,3): higher light_quality (0.9)
 - Circles in center (5,7): moderate light (0.6-0.7)
 - Circles near edge (8): lower aesthetic (0.5)"

BAD ANALYSIS TRACE EXAMPLE (DO NOT DO THIS):
"All circles on desk are on surface and valid."
^ Too generic, no specific verification, unacceptable

================================================================================
SCORING GUIDELINES:
================================================================================

VALIDITY_SCORE (0.0 - 1.0):
- 1.0: Perfect placement (clearly on surface, well-spaced, stable, accessible)
- 0.8-0.9: Minor concerns (slightly close to edge, moderate obstacles nearby)
- 0.7: Borderline acceptable (meets minimum criteria, but not ideal)
- 0.4-0.6: Questionable (stability concerns, poor access, functional issues)
- 0.0-0.3: Clear rejection (floating, overlapping, dangerous)

ONLY OUTPUT CIRCLES WITH validity_score ≥ 0.7

QUALITY_SCORES (for valid circles only):

light_quality (0.0 - 1.0):
- Assess based on light_context PLUS visual observation
- Circles near windows: 0.8-1.0
- Circles in room center: 0.5-0.7
- Circles in corners/away from light: 0.2-0.4
- VARY scores based on actual position in image

space_quality (0.0 - 1.0):
- Assess available space around the circle
- Isolated spots with clearance: 0.8-1.0
- Adequate space but some constraints: 0.6-0.7
- Tight spaces: 0.4-0.5
- VARY based on surrounding furniture/objects visible

aesthetic_quality (0.0 - 1.0):
- Visual balance and focal point potential
- Central, symmetrical positions: 0.8-1.0
- Good but not focal: 0.6-0.7
- Awkward or hidden positions: 0.3-0.5
- VARY based on composition visible in image

CRITICAL: Do NOT assign identical scores to all circles.
Each circle location has unique characteristics - reflect this in scores.

================================================================================
OUTPUT FORMAT (JSON):
================================================================================

{{
    "analysis_trace": "[Detailed surface-by-surface analysis with specific rejections]",
    
    "spots_in_zones": [
        {{
            "image_index": 0,
            "selected_spots": [
                {{
                    "surface": "surface_name",
                    "spots_selected": [
                        {{
                            "circle_id": "X",
                            "coords": [x, y],
                            "validity_score": 0.7-1.0,
                            "quality_scores": {{
                                "light_quality": [varied score],
                                "space_quality": [varied score],
                                "aesthetic_quality": [varied score]
                            }},
                            "visual_notes": "[Specific 1-2 sentence observation about THIS circle's location]"
                        }}
                    ]
                }}
            ]
        }}
    ],
    
    "overall_summary": {{
        "total_circles_analyzed": X,
        "total_valid": Y,
        "total_invalid": Z,
        "zones_processed": N
    }}
}}

================================================================================
CRITICAL RULES:
================================================================================

1. VISUAL VERIFICATION: Actually look at the image for each circle
2. STRICT REJECTION: When in doubt, reject (validity < 0.7)
3. SPECIFIC ANALYSIS: Name specific circles and rejection reasons
4. SCORE VARIATION: Different circles get different quality scores
5. REALISTIC RATES: 20-60% valid is normal, >70% suggests insufficient filtering
6. NO BLANKET APPROVALS: Never mark entire surfaces as "all valid"
7. EXPLAIN REJECTIONS: State why circles are rejected in analysis_trace

================================================================================
METADATA:
================================================================================

{metadata_json}

================================================================================
IMAGE-TO-ZONE MAPPING:
================================================================================

{image_mapping}

================================================================================
Begin strict visual evaluation.
Reject liberally. Quality over quantity.
Only truly valid, physically stable spots should pass validation.
================================================================================
"""
