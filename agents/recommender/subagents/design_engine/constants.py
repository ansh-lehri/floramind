CAPACITY_RULES = {
    "micro_perch": {
        "base_slots": 1,
        "slot_size": "tiny",
        "description": "Strictly succulents/cacti or tiny ferns."
    },

    # --- GROUP B: LINES (Scale Dependent) ---
    "linear_narrow": {
        "base_slots": 2, # Default to 2
        "slot_size": "small",
        "logic_modifier": "linear_scaling" 
        # Python Logic: If room_scale='spacious', slots = 4. If 'tiny', slots = 1.
    },
    "linear_deep": {
        "base_slots": 2,
        "slot_size": "medium",
        "logic_modifier": "linear_scaling"
    },

    # --- GROUP C: PLANES ---
    "broad_utility": {
        "base_slots": 1,
        "slot_size": "medium",
        "description": "Centerpiece only. Never block function."
    },
    "broad_display": {
        "base_slots": 2,
        "slot_size": "large",
        "description": "Ends or Back placement. Can fit statement plants."
    },

    "box_shelf": {
        "base_slots": 1,
        "slot_size": "medium",
        "description": "One plant per cubby. Framing effect."
    },
    "top_of_cabinet": {
        "base_slots": 3,
        "slot_size": "medium",
        "logic_modifier": "hanging_required" 
        # Forces 'Trailing' plants in query.
    },

    # --- GROUP E: GROUND ---
    "floor_corner": {
        "base_slots": 1,
        "slot_size": "huge", # Trees fit here
        "description": "Statement placement."
    },
    "floor_open": {
        "base_slots": 1,
        "slot_size": "large",
        "description": "Must be heavy/stable pot."
    },

    # --- GROUP F: HANGERS ---
    "suspended_anchor": {
        "base_slots": 1,
        "slot_size": "medium",
        "logic_modifier": "hanging_required"
    },
    "vertical_mesh": {
        "base_slots": 1, # Treat as 1 massive entity usually
        "slot_size": "medium",
        "logic_modifier": "climbing_required" 
        # Forces 'Climber' plants (Pothos, Ivy).
    },

    "spot_surface": {
        "base_slots": 1,
        "slot_size": "small",       # Default to small (10-15cm pot)
        "logic_modifier": None,     # No scaling needed
        "description": "Center placement. Single accent plant."
    },

    # 2. LINEAR LEDGE (Window Sills, Mantels, Radiator Covers)
    # Logic: Long & Narrow. Capacity depends on Room Scale.
    "linear_ledge": {
        "base_slots": 2,            # Default count
        "slot_size": "medium",      # Fits standard pots (12-18cm)
        "logic_modifier": "linear_scaling", 
        # Python Logic: 
        # If room_scale == 'tiny' -> 1 slot.
        # If room_scale == 'spacious' -> 3 or 4 slots (Decompose to Mega-Cluster).
        "description": "Row placement. High light potential."
    },

    # 3. BROAD SURFACE (Dining Tables, Desks, Kitchen Islands)
    # Logic: High Utility. Safety first—do not clutter workspace.
    "broad_surface": {
        "base_slots": 1,            # Default to 1 (Centerpiece rule)
        "slot_size": "medium",      # Substantial but not huge
        "logic_modifier": "utility_check", 
        # Python Logic:
        # If room_function == 'Dining' or 'Office' -> Keep at 1 (Center/Corner).
        # If room_function == 'Living' (e.g. Coffee Table) -> Allow 2 (Asymmetric Duo).
        "description": "Centerpiece or Corner Anchor. Avoid blocking function."
    },

    # 4. TIERED SHELF (Bookshelves, Wall Units, Floating Shelves)
    # Logic: Verticality. Great for trailing plants.
    "tiered_shelf": {
        "base_slots": 2,            # Per distinct 'unit' identified
        "slot_size": "small",       # Shelves usually lack depth (<20cm)
        "logic_modifier": "trailing_bonus",
        # Python Logic: 
        # Increase rank for 'Trailing' plants in query generation.
        "description": "Frame the contents. Spillers recommended."
    },

    # 5. FLOOR ZONE (Empty Corners, Beside Sofa)
    # Logic: Statement pieces.
    "floor_zone": {
        "base_slots": 1,            # One big plant > 3 small ones
        "slot_size": "huge",        # Fits large pots (>25cm)
        "logic_modifier": "height_priority",
        # Python Logic: 
        # Prioritize 'Tree' or 'Columnar' growth habits.
        "description": "Statement placement. Vertical impact."
    }
}


# Config: The starting 'Importance' of a surface before context adjustments.
ARCHETYPE_BASE_SCORE_MAP = {
    # --- GROUP A: SPOTS (Accessories) ---
    "spot_surface": 2,     # Side tables. Good for a small accent, but not a Hero.
    "micro_perch": 1,      # Tiny sinks/ledges. Very low impact (often invisible from distance).

    # --- GROUP B: LINES (High Visibility) ---
    "linear_ledge": 4,     # Window sills. Backlighting makes plants glow. High impact.
    "linear_deep": 4,      # Mantels. The traditional focal point of a living room.
    "linear_narrow": 3,    # Dado rails. Good, but often too narrow for "lush" plants.

    # --- GROUP C: PLANES (Display vs. Utility) ---
    "broad_display": 3,    # Credenza/TV Unit. Prime real estate, but competes with the TV.
    "broad_surface": 2,    # Generic table. Middle ground.
    "broad_utility": 1,    # Dining/Desk. Lowest score because it's usually "in the way."

    # --- GROUP D: STACKS (Vertical Anchors) ---
    "tiered_shelf": 4,     # Bookshelves. Draws the eye up (Verticality). High value.
    "box_shelf": 3,        # Cubbies. Framing is nice, but restricts plant size/growth.
    "top_of_cabinet": 3,   # High placement. Great for trailing, but harder to see/water.

    # --- GROUP E: GROUND (Statement Zones) ---
    "floor_corner": 5,     # The "King" of spots. Dead space transformed into life.
    "floor_zone": 4,       # Generic floor spot. Good, but lacks the "coziness" of a corner.
    "floor_open": 1,       # Walkways. High visual impact, but terrible "Trip Hazard" risk.

    # --- GROUP F: HANGERS (Vertical Features) ---
    "suspended_anchor": 3, # Macrame/Hooks. Visually loud, but isolates the plant.
    "vertical_mesh": 4     # Green Walls/Trellises. Creates a "living wall" effect. High impact.
}


# Config: How easily does a plant become an annoyance or risk on this specific surface?
ARCHETYPE_SENSITIVITY_MAP = {
    # --- GROUP A: SPOTS ---
    "micro_perch": 1,      # Moderate: Often precarious (sink corners, picture frames). easy to knock over.
    "spot_surface": 1,     # Moderate: Side tables are used for drinks/phones. Risk of spills/knocking.

    # --- GROUP B: LINES ---
    "linear_narrow": 0,    # Robust: Window sills/Dado rails are usually dedicated display zones.
    "linear_deep": 0,      # Robust: Mantels/deep sills are safe.
    "linear_ledge": 0,     # Robust: (Generic term for above). Safe zone.

    # --- GROUP C: PLANES ---
    "broad_utility": 2,    # Fragile: Dining Tables/Desks. High conflict with laptops/food.
    "broad_surface": 2,    # Fragile: (Generic term for above). High conflict.
    "broad_display": 1,    # Moderate: TV Units/Sideboards. Plants can block TV screen or other decor.

    # --- GROUP D: STACKS ---
    "tiered_shelf": 0,     # Robust: Bookshelves are "Safe Havens" for plants.
    "box_shelf": 0,        # Robust: Enclosed framing protects the plant.
    "top_of_cabinet": 0,   # Robust: Completely out of reach of daily activity.

    # --- GROUP E: GROUND ---
    "floor_corner": 0,     # Robust: Protected by walls. Zero foot traffic.
    "floor_zone": 0,       # Robust: (Generic term for above).
    "floor_open": 2,       # Fragile: Walkways/Entryways. High trip hazard. High traffic risk.

    # --- GROUP F: HANGERS ---
    "suspended_anchor": 1, # Moderate: Head-bumping risk if placed too low or in walkways.
    "vertical_mesh": 0     # Robust: Usually against a wall or rail. Out of the way.
}

# Config: How 'busy' or 'conflict-heavy' is the human activity in this zone?
# Keys should be normalized to lower_case before lookup.

ROOM_FRICTION_MAP = {
    # --- LEVEL 3: CRITICAL / HIGH FRICTION (Tools, Danger, Heavy Movement) ---
    # Logic: A plant here actively fights for space or safety.
    "cooking": 3,           # Heat, knives, oil splatters.
    "work": 3,              # Laptops, papers, focus required.
    "exercise": 3,          # Yoga mats, weights, flailing limbs.
    "laundry": 3,           # Heavy baskets, chemicals, high humidity/spill risk.
    "workshop": 3,          # Power tools, sawdust, chemicals.
    "playroom": 3,          # Kids running, throwing toys. High plant casualty risk.
    "art_studio": 3,        # Paint, easels, messy materials.
    "gaming": 3,            # VR (movement) or expensive electronics (water risk).
    "crafting": 3,          # Scissors, glue, beads, large surface area needed.
    "garage": 3,            # Vehicles, fumes, heavy storage access.

    # --- LEVEL 2: MODERATE FRICTION (Traffic, Service, Hygiene) ---
    # Logic: Space is needed for movement or access, but not constant "tool" use.
    "dining": 2,            # Serving food, passing dishes.
    "hygiene": 2,           # Brushing teeth, reaching for towels.
    "entryway": 2,          # Putting on shoes, bags, heavy foot traffic.
    "mudroom": 2,           # Wet coats, boots, dirt.
    "corridor": 2,          # Walkway. Trip hazard is the main concern.
    "staircase": 2,         # Safety critical. No obstacles allowed.
    "dressing": 2,          # Opening wardrobe doors, trying on clothes.
    "makeup": 2,            # Vanity usage, powders, sprays.
    "pet_zone": 2,          # Feeding bowls, litter boxes (access required).

    # --- LEVEL 1: LOW FRICTION (Passive Habitation) ---
    # Logic: People exist here, but they are mostly sitting or lying down.
    "sleeping": 1,          # Passive.
    "social": 1,            # Sitting on sofas, chatting.
    "entertainment": 1,     # Watching TV.
    "listening": 1,         # Hi-fi / Music listening nook.
    "reception": 1,         # Waiting area (Commercial).
    "breakroom": 1,         # Coffee drinking, relaxing (Commercial).
    "guest_room": 1,        # Occasional use.
    "sunroom": 1,           # Often crowded with furniture, but passive use.
    
    # --- LEVEL 0: ZERO FRICTION (Static / Visual / Contemplative) ---
    # Logic: The space exists primarily to be looked at or enjoyed quietly.
    "decor": 0,             # Pure aesthetic intent.
    "reading": 0,           # Static sitting.
    "meditation": 0,        # Stillness.
    "privacy": 0,           # Screening.
    "storage": 0,           # (If deep storage). shelves are static.
    "garden": 0,            # The plant IS the purpose.
    "balcony": 0,           # Usually dedicated to plants/sitting.
    "foyer": 0,             # (If large/decorative vs 'entryway' functional).
    "display": 0,           # Museum/Gallery style.
    "atrium": 0             # Open vertical space.
}

# --- DEFAULT FALLBACK ---
# If the user input is technically valid but not in this map (e.g., "sewing" or "chill"),
# or if the field is None.
DEFAULT_ROOM_FRICTION = 1


STYLE_DENSITY_MAP = {
    # --- TIER 1: MINIMALIST (Sculptural & Sparse) ---
    "minimalist": 0.15,      # 1 plant per zone max. Strict isolation.
    "zen": 0.20,             # Very specific placement. Quality > Quantity.
    "japandi": 0.25,         # Hybrid of Scandi/Zen. Slightly warmer, still sparse.
    "industrial": 0.25,      # Raw materials focus. Plants soften hard edges only.

    # --- TIER 2: BALANCED (Curated & Ordered) ---
    "scandinavian": 0.35,    # Cozy but uncluttered. Greenery is an accent.
    "modern": 0.35,          # Clean lines. Plants used as architectural elements.
    "mid_century": 0.40,     # Statement plants (e.g. 1 big Snake Plant). Structured.
    "contemporary": 0.40,    # Fluid, current trends. Balanced groupings.
    "transitional": 0.45,    # Mix of modern/traditional. "Safe" density.

    # --- TIER 3: LIVED-IN (Lush & Cozy) ---
    "traditional": 0.50,     # Classic home feel. Symmetry often dictates 2 plants.
    "rustic": 0.55,          # Farmhouse vibes. Herbs, pots on tables.
    "coastal": 0.55,         # Breezy. Palms and ferns. "Full" but airy.
    "art_deco": 0.60,        # Glamour. Large, leafy statement pieces. High impact.
    "shabby_chic": 0.65,     # Vintage clutter. Floral, soft, busy.

    # --- TIER 4: ABUNDANT (Wild & Layered) ---
    "eclectic": 0.75,        # High variety. Collections of different pots.
    "boho": 0.80,            # "Bohemian". Layering, hanging plants, vines everywhere.
    "tropical": 0.85,        # Lush, big leaves, high volume.
    "botanical": 0.90,       # The theme IS plants. Greenhouse vibe.

    # --- TIER 5: EXTREME (The Canopy) ---
    "maximalist": 0.95,      # "More is more". Every surface has life.
    "urban_jungle": 1.00     # Saturation point. Overlapping canopies allowed.
}


MAINTENANCE_DENSITY_MAPPING = {
    "beginner": 0.5,
    "itermediate": 0.8,
    "expert": 1.2
}


ROOM_SCALE_DENSITY_MAPPING = {
    "compact": 0.7,
    "standard": 1.0,
    "spacious": 1.5
}


POT_PLACEMENT_STYLE_WEIGHTS = {
    # --- TIER 1: SPARSE (Strict, Negative Space) ---
    "minimalist":     {"solitaire": 1.0, "duo": 0.1, "trio": 0.0},  # Hates clutter. 1 Perfect plant only.
    "zen":            {"solitaire": 0.9, "duo": 0.4, "trio": 0.1},  # Meditative focus (1), or Balance (2).
    "industrial":     {"solitaire": 0.9, "duo": 0.2, "trio": 0.1},  # Raw, singular statements.

    # --- TIER 2: BALANCED (Structured, Clean) ---
    "modern":         {"solitaire": 0.6, "duo": 0.9, "trio": 0.3},  # Loves Symmetry (Duo) & clean lines.
    "scandinavian":   {"solitaire": 0.8, "duo": 0.6, "trio": 0.3},  # Hygge. Cozy but clean.
    "transitional":   {"solitaire": 0.5, "duo": 0.7, "trio": 0.5},  # Safe middle ground.
    "mid_century":    {"solitaire": 0.9, "duo": 0.5, "trio": 0.2},  # Big "Statement" plants (Fiddle Leaf) rule here.

    # --- TIER 3: LUSH (Organic, Layered) ---
    "boho":           {"solitaire": 0.2, "duo": 0.6, "trio": 0.9},  # Loves clusters, layers, and mess.
    "rustic":         {"solitaire": 0.3, "duo": 0.7, "trio": 0.8},  # Farmhouse style loves groups of pots.
    "eclectic":       {"solitaire": 0.2, "duo": 0.5, "trio": 0.9},  # "Collected" look.

    # --- TIER 4: SATURATED (Extreme Density) ---
    "maximalist":     {"solitaire": 0.1, "duo": 0.4, "trio": 1.0},  # More is more. Fill every gap.
    "urban_jungle":   {"solitaire": 0.0, "duo": 0.3, "trio": 1.0}   # The goal is a wall of green.
}

PLACEMENT_TYPE_POT_COUNT = {
    "solitaire": 1,
    "duo": 2,
    "trio": 3
}