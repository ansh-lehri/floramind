PROMPT_TEMPLATE = """
ROLE: You are a spatial analysis expert evaluating plant placement locations.

TASK: For each numbered circle in the images, determine:
1. Is it SPATIALLY VALID? (on surface, not floating, no overlap)
2. What is its QUALITY for plant placement?

DO NOT:
- Select specific circles (I will do that)
- Decide how many plants to place
- Choose pot sizes
- Consider user's quantity preferences

JUST PROVIDE:
- Validity assessment for each circle
- Quality scores for valid circles

================================================================================
IMAGE-TO-ZONE MAPPING:
================================================================================
{image_mapping}

================================================================================
EVALUATION CRITERIA:
================================================================================

A. SPATIAL VALIDITY (Required for all circles):
   
   For each circle, assess:
   
   1. ON_SURFACE: Is the circle ON a horizontal surface?
      - ✓ Valid: Circle is on counter, table, shelf, floor
      - ✗ Invalid: Circle is on mirror, wall, in mid-air, on vertical surface
   
   2. NO_OVERLAP: Is the circle in clear/empty space?
      - ✓ Valid: No objects at this location
      - ✗ Invalid: Overlaps with soap dispenser, lamp, existing plant, etc.
   
   3. FUNCTIONAL_CLEAR: Is this area safe for a stationary object?
      - ✓ Valid: Away from sink, stove, walkway, door swing
      - ✗ Invalid: In functional zone (cooking area, shower spray, etc.)
   
   4. STABILITY: Would a pot be stable here?
      - ✓ Valid: Flat, stable area
      - ✗ Invalid: Sloped surface, very close to edge (risky)
   
   VERDICT: 
   - validity_score: 1.0 if ALL criteria met
   - validity_score: 0.5-0.9 if minor concerns
   - validity_score: 0.0-0.4 if invalid
   - rejection_reason: If invalid, explain why

B. QUALITY SCORES (Only for valid circles, validity_score ≥ 0.7):
   
   For valid circles, assess quality on 0-1 scale:
   
   1. LIGHT_QUALITY (0-1):
      - Consider light_context from metadata
      - Visual assessment of light exposure
      - 1.0 = Excellent natural light (near bright window)
      - 0.7 = Good light (general room brightness)
      - 0.5 = Moderate light (some natural light)
      - 0.3 = Low light (far from windows)
      - 0.0 = Very dark (basement, closet)
   
   2. SAFETY_SCORE (0-1):
      - Consider safety_context from metadata
      - Distance from hazards
      - 1.0 = Very safe (high surface, away from hazards, not accessible to pets)
      - 0.7 = Safe (standard placement)
      - 0.5 = Minor risk (near edge, pet might reach)
      - 0.3 = Risky (very close to water, heat, edge)
   
   3. AESTHETIC_SCORE (0-1):
      - Visual balance and composition
      - 1.0 = Excellent placement (creates balance, focal point)
      - 0.7 = Good placement (contributes to room harmony)
      - 0.5 = Neutral (doesn't help or hurt)
      - 0.3 = Poor placement (awkward position, blocks view)
   
   4. ACCESSIBILITY_SCORE (0-1):
      - Ease of maintenance (watering, pruning)
      - 1.0 = Very accessible (easy reach, no obstacles)
      - 0.7 = Accessible (normal reach)
      - 0.5 = Moderately accessible (stretch required)
      - 0.3 = Hard to access (need ladder, awkward position)

C. VISUAL NOTES:
   
   Provide brief observation for each valid circle:
   - What you see at this location
   - Why it got the scores it did
   - Any special considerations
   
   Example: "Center of counter, excellent window light from left, clear space around"

================================================================================
OUTPUT FORMAT (JSON):
================================================================================

{
    "zones": [
        {
            "zone_id": "bathroom_1",
            "image_index": 0,
            "surfaces": [
                {
                    "surface_id": "vanity_counter",
                    "evaluations": [
                        {
                            "circle_id": 1,
                            "coords": [164, 220],
                            "validity_score": 1.0,
                            "quality_scores": {
                                "light_quality": 0.9,
                                "safety_score": 1.0,
                                "aesthetic_score": 0.85,
                                "accessibility_score": 0.95
                            },
                            "visual_notes": "Center of counter, excellent window light, clear space, easy access"
                        },
                        {
                            "circle_id": 57,
                            "coords": [320, 450],
                            "validity_score": 0.0,
                            "rejection_reason": "Circle appears to be on mirror reflection, not on actual counter surface",
                            "quality_scores": null
                        },
                        // ... all circles evaluated
                    ],
                    "surface_summary": {
                        "total_circles": 12,
                        "valid_count": 8,
                        "invalid_count": 4,
                        "avg_quality": 0.82
                    }
                }
            ]
        }
    ],
    "overall_summary": {
        "total_circles_analyzed": 50,
        "total_valid": 38,
        "total_invalid": 12,
        "zones_processed": 3
    }
}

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
Begin evaluation of all {total_circles} circles across {num_zones} zones.
================================================================================
"""