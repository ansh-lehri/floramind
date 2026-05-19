from recommender.constants import PLANT_HARD_FILTERS

from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from langgraph.runtime import Runtime

async def fetch_available_plants(
        state: PlantRecommenderInputSchema,
        runtime: Runtime[ContextSchema]
) -> PlantRecommenderInputSchema:
    
    plant_filter_values = state.get("final_filter")
    print(plant_filter_values)



import mysql.connector
import json

# def fetch_plants_from_dict(extracted_data: dict, db_connection):
#     """
#     Inputs:
#         extracted_data: Flattened dict from ExtractionResult
#         db_connection: Active MySQL connection
#     """
#     cursor = db_connection.cursor(dictionary=True)
#     query = "SELECT * FROM plant_library"
#     where_clauses = []
#     params = []

#     # --- 1. ABSOLUTE HARD FILTERS (Safe Defaults) ---

#     # 1. Environment Type (Default: indoor)
#     env = extracted_data.get("environment_type") or "indoor"
#     where_clauses.append("environment_type = %s")
#     params.append(env)

#     # 2. Climate Zone (Absolute for outdoor, but already validated per your instruction)
#     climate = extracted_data.get("climate_zone_hint")
#     if climate:
#         where_clauses.append("climate_zone = %s")
#         params.append(climate)

#     # 3 & 4. Pet & Kid Safety (Absolute Defaults)
#     # We use .get(key, default) but also check 'or' for cases where key exists but is None
#     pets_present = extracted_data.get("pets_present") or "yes"
#     kids_present = extracted_data.get("kids_present") or "yes"

#     if pets_present == "yes" or kids_present == "yes":
#         # Ensure non-toxic across the board
#         where_clauses.append("toxicity_to_cats = 'non_toxic' AND toxicity_to_dogs = 'non_toxic' AND toxicity_to_kids = 'non_toxic'")
#         if kids_present == "yes":
#             where_clauses.append("has_thorns = 0")

#     # 5. Allergy Constraints (Absolute only if user specified)
#     if extracted_data.get("allergy_constraints"):
#         where_clauses.append("allergen_risk = 'none'")

#     # 6 & 7. Light Quality (Absolute Defaults)
#     brightness = extracted_data.get("brightness_level") or "medium_light"
#     light_type = extracted_data.get("direct_indirect") or "indirect"
    
#     # Matching the user's brightness to the plant's min/max range
#     where_clauses.append("%s BETWEEN light_min AND light_max")
#     params.append(brightness)
    
#     if light_type == "indirect":
#         where_clauses.append("direct_sun_hours = '0_hours'")


#     # --- 2. CONDITIONAL FILTERS (Only added if present) ---

#     # Maintenance Level
#     maint = extracted_data.get("maintenance_level")
#     if maint:
#         where_clauses.append("care_difficulty = %s")
#         params.append(maint)

#     # Size Preference
#     size = extracted_data.get("plant_size_preference")
#     if size == "large":
#         where_clauses.append("rec_pot_diameter_max >= 25")
#     elif size == "small":
#         where_clauses.append("rec_pot_diameter_max <= 15")

#     # Fragrance (Only if explicitly 'no_smell')
#     if extracted_data.get("fragrance_preference") == "no_smell":
#         where_clauses.append("fragrance_level = 'none'")


#     # --- 3. ASSEMBLY & EXECUTION ---
#     if where_clauses:
#         query += " WHERE " + " AND ".join(where_clauses)

#     try:
#         cursor.execute(query, tuple(params))
#         results = cursor.fetchall()
        
#         # Log for debugging
#         print(f"Query: {cursor.statement}")
#         print(f"Found {len(results)} matches.")
        
#         return results
#     except mysql.connector.Error as err:
#         print(f"DB Error: {err}")
#         return []
#     finally:
#         cursor.close()

def _get_minimum_temperature_of_env(environment_type: str, climate_zone_hint: str | None = None):

    minimum_temp = -999.0
    if environment_type == "indoor":
        minimum_temp = +15.0 # Assume standard home heating levels.
    elif environment_type == "outdoor_balcony":
        minimum_temp = -10.0 # Assume a temperate/average winter to be safe.
    elif environment_type == "outdoor_ground":
        minimum_temp = -20.0  # Most restrictive default; only recommends extremely hardy plants unless the user specifies a warmer climate.
    elif environment_type == "greenhouse":
        minimum_temp = +5.0 # Assume a "Frost-Free" but unheated structure.

    if climate_zone_hint != None:
        if climate_zone_hint == "tropical":
            minimum_temp += +13.0
        elif climate_zone_hint == "arid":
            minimum_temp += 0.0
        elif climate_zone_hint == "cold":
            minimum_temp += -20.0
        elif climate_zone_hint == "temperate":
            minimum_temp += -5.0

    return minimum_temp


def filter_by_heat_tolerance(brightness_level: str, climate_hint: str | None = None, environment_type: str | None = None):
    # 1. Map Enum values to Integers
    required_min = 1 

    # --- CORE CLIMATE LOGIC ---
    if climate_hint in ["Arid", "Tropical"]:
        if brightness_level in ["High", "Direct Sunlight"]:
            required_min = 3 # Extreme
        else:
            required_min = 2 # Ambient
            
    elif climate_hint == "Temperate" and brightness_level in ["High", "Direct Sunlight"]:
        required_min = 2 # The "Hot Box" base
    
    elif not climate_hint and brightness_level in ["High", "Direct Sunlight"]:
        required_min = 2

    # --- 2026 EDGE CASE & ENVIRONMENT REFINEMENT ---
    
    # EDGE CASE: The Sunroom/Greenhouse Effect
    # If it's a closed glass environment with Direct Sun, even in Temperate/Cold zones,
    # the temp spikes. We lock this to 'Medium' (2) and do NOT allow the indoor buffer.
    is_hot_box = (
        climate_hint in ["Temperate", "Cold", None] and 
        brightness_level in ["High", "Direct Sunlight"] and 
        environment_type in ["indoor", "greenhouse"]
    )

    if is_hot_box:
        required_min = 2 # Forces Medium tolerance despite the cool climate outside
    
    # STANDARD BUFFER: For all other indoor scenarios (where it's NOT a sunroom/hot-box),
    # we reduce the requirement because of AC/climate control.
    elif environment_type == "indoor" and required_min > 1:
        required_min -= 1

    # 3. Apply the Filter
    return required_min


def get_required_rain_tolerance(brightness: str, climate_hint: str | None = None, environment: str | None = None):
    # 1. THE BYPASS: If indoor, rain is physically impossible. 
    # Returning None or 0 signifies "Do not apply this filter."

    # rain_tolerance category to scale map
    rain_tolerance_category_scale_map = {"low": 0, "medium": 1, "high": 2}

    level = "Medium"

    if environment == "indoor":
        level = "low" 

    # 2. THE OUTDOOR BALCONY: Usually partially shielded.
    if environment == "outdoor_balcony":
        level = "Medium" # Most plants need to handle some splash/spray

    # 3. THE OUTDOOR GROUND: Fully exposed.
    # Logic: Tropical/Temperate climates with low light need HIGH tolerance 
    # because they won't dry out fast enough.
    if climate_hint == "Tropical":
        level = "High"
    
    if climate_hint == "Arid":
        level = "Low" # Desert plants shouldn't be filtered out for low rain tolerance
        
    # Default for Temperate/Cold or Missing Climate
    if brightness in ["Medium", "Low"]:
        level = "High" # Slower drying time requires hardier foliage
    

    return rain_tolerance_category_scale_map[level]


def _get_fragrance_enum_val(fragrance_pref: str | None):

    if fragrance_pref == None:
        return None
    if fragrance_pref == "unscented":
        return "Low"
    if fragrance_pref == "light_scent":
        return "Medium"
    if fragrance_pref == "strong_scent":
        return "High"


def fetch_plants_from_dict(extracted_data: dict, db_connection):
    """
    Fetches plants by mapping 'extracted_data' (User POV) to the 
    'plant_db_schema' (DB POV).
    
    Applies 'Safe Defaults' to Absolute Filters and ignores Optional Filters if None.
    """
    cursor = db_connection.cursor(dictionary=True)
    query = "SELECT * FROM plants_v3"
    where_clauses = {}
    params = []

    brightness_level = extracted_data.get("brightness_level") or "medium light"
    environment_type = extracted_data.get("environment_type") or "indoor"
    pets_present = extracted_data.get("pets_present") or "none"
    kids_present = extracted_data.get("kids_present") or "yes"
    allergies = extracted_data.get("allergy_constraints") or "none"
    climate_zone_hint = extracted_data.get("climate_zone_hint") or None
    glare_risk = extracted_data.get("glare_risk") or None
    light_direction = extracted_data.get("light_direction") or None
    hours_of_direct_sun = extracted_data.get("hours_of_direct_sun") or None
    direct_indirect = extracted_data.get("direct_indirect") or "indirect"

    filters_to_drop = [
        "fragrance_level",
        "care_difficulty",
        "recommended_pot_diameter_cm_max",
        "rain_tolerance",
        "heat_tolerance",
        "thorns_spines",
        "allergen_risk",
        "light_min"
    ]

    if pets_present != "none":
        if pets_present == "cats":
            toxicity_to_cats = False
        if pets_present == "dogs":
            toxicity_to_dogs = False
        if pets_present == "both":
            toxicity_to_cats = False
            toxicity_to_dogs = False

        if not toxicity_to_cats:   
            where_clauses["toxicity_to_cats"] = "toxicity_to_cats = 'No'"
            #where_clauses.append("toxicity_to_cats = 'No'")
        if not toxicity_to_dogs:
            where_clauses["toxicity_to_dogs"] = "toxicity_to_dogs = 'No'"
            #where_clauses.append("toxicity_to_dogs = 'No'")
    
    if kids_present == "yes":
        where_clauses["toxicity_to_kids"] = "toxicity_to_kids = 'No'"
        where_clauses["thorns_spines"] = "thorns_spines = False"
        # where_clauses.append("toxicity_to_kids = 'No'")
        # where_clauses.append("thorns_spines = False")

    # if allergies and allergies != 'none':
    #     where_clauses["allergen_risk"] = "allergen_risk <> %s"
        #where_clauses.append("allergen_risk <> %s")

    #where_clauses.append(f"light_max <= '{brightness_level}'")
    where_clauses["light_max"] = f"light_max >= '{brightness_level}'"
    where_clauses["light_min"] = f"light_min <= '{brightness_level}'"


    rain_tolerance_scale = get_required_rain_tolerance(
        brightness_level, 
        climate_zone_hint, 
        environment_type
    )

    heat_tolerance_scale = filter_by_heat_tolerance(
        brightness_level, 
        climate_zone_hint, 
        environment_type
    )

    # # light_min, light_max, heat_tolerance,rain_tolerance, waterlogging_tolerance, dry_air_tolerance, ventilation_need, care_difficulty, fragrance_level
    # where_clauses.append(f'heat_tolerance <= {heat_tolerance_scale}')
    # where_clauses.append(f'rain_tolerance >= {rain_tolerance_scale}')

    where_clauses["heat_tolerance"] = f'heat_tolerance <= {heat_tolerance_scale}'
    where_clauses["rain_tolerance"] = f'rain_tolerance >= {rain_tolerance_scale}'

    absolute_temp_min_c = _get_minimum_temperature_of_env(environment_type, climate_zone_hint)
    #where_clauses.append(f'absolute_temp_min_c >= {absolute_temp_min_c}')
    where_clauses["absolute_temp_min_c"] = f'absolute_temp_min_c <= {absolute_temp_min_c}'

     # --- I. Maintenance (Target: care_difficulty) ---
    maint = extracted_data.get("maintenance_level")
    if maint:
        where_clauses["care_difficulty"] = "care_difficulty <= %s"
        #where_clauses.append("care_difficulty <= %s")
        params.append(maint)

    # # --- J. Size Preference (Target: recommended_pot_diameter_cm_max) ---
    # size_pref = extracted_data.get("plant_size_preference")
    # if size_pref == "small":
    #     where_clauses.append("recommended_pot_diameter_cm_max <= 20")
    # elif size_pref == "medium":
    #     where_clauses.append("recommended_pot_diameter_cm_max BETWEEN 20 AND 40")
    # elif size_pref == "large":
    #     where_clauses.append("recommended_pot_diameter_cm_max >= 40")

    # # --- K. Fragrance (Target: fragrance_level) ---
    fragrance = extracted_data.get("fragrance_preference")
    fragrance_enum_val = _get_fragrance_enum_val(extracted_data.get("fragrance_preference"))
    if fragrance_enum_val != None:
        if fragrance_enum_val == "Low":
            where_clauses.append(f"fragrance_level <= '{fragrance_enum_val}'")
        elif fragrance_enum_val == "Medium":
            where_clauses.append(f"fragrance_level <= '{fragrance_enum_val}'")
        elif fragrance_enum_val == "High":
            where_clauses.append(f"fragrance_level >= 'Medium'")

    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)

    results = []
    filter_to_drop_index = -1
    #query += " WHERE "
    while len(results) == 0 and filter_to_drop_index < len(filters_to_drop) and where_clauses != {}:
        query = "SELECT * FROM plants_v3"
        clauses_to_apply = []
        for clause_key, clause in where_clauses.items():
            #print(clause_key,"      ",clause)
            if filter_to_drop_index != -1 and filters_to_drop[filter_to_drop_index] == clause_key:
                continue
            clauses_to_apply.append(clause)

        if clauses_to_apply:
            query += " WHERE " + " AND ".join(clauses_to_apply)
            print("QUERY TO RUN: ",query,"     params:     ",params)

        try:
            cursor.execute(query, tuple(params))
            results = cursor.fetchall()
        except mysql.connector.Error as err:
            print(f"DB Error: {err}")
            results = []

        filter_to_drop_index += 1
    
    if len(results) == 0:
        print("No plant to recommedn")
    print(results)
    cursor.close()


    # =========================================================
    # 1. ABSOLUTE HARD FILTERS (Apply Safe Defaults)
    # =========================================================

    # # --- A. Environment (Target: suitable_placements) ---
    # # Default: Indoor
    # user_env = extracted_data.get("environment_type") or "indoor"
    
    # # DB Check: 'suitable_placements' is a JSON list of Enums.
    # # We check if the user's environment is contained in the plant's list.
    # where_clauses.append("JSON_CONTAINS(suitable_placements, %s)")
    # # Note: Formatting the string to match JSON format inside SQL (e.g. '"indoor"')
    # params.append(f'"{user_env}"') 

    # # --- B. Climate & Location (Target: absolute_temp_min_c) ---
    # # Only applies if the environment is NOT indoor.
    # # As discussed, we assume climate data is handled/converted upstream.
    # if user_env in ["outdoor_balcony", "outdoor_garden"]:
    #     # We need a temperature limit. If user gave "Zone 8", upstream should convert to -10C.
    #     # If missing, we cannot safely recommend outdoor plants.
    #     min_temp_limit = extracted_data.get("climate_min_temp_c") 
    #     if min_temp_limit is not None:
    #          where_clauses.append("absolute_temp_min_c <= %s")
    #          params.append(min_temp_limit)

    # # --- C. Pet Safety (Target: toxicity_to_cats, toxicity_to_dogs) ---
    # # Default: Assume Pets are present (Safety First)
    # pets = extracted_data.get("pets_present") or "yes"
    # if pets == "yes":
    #     where_clauses.append("toxicity_to_cats = 'non_toxic'")
    #     where_clauses.append("toxicity_to_dogs = 'non_toxic'")

    # # --- D. Kid Safety (Target: toxicity_to_kids) ---
    # # Default: Assume Kids are present
    # kids = extracted_data.get("kids_present") or "yes"
    # if kids == "yes":
    #     where_clauses.append("toxicity_to_kids = 'non_toxic'")
    
    # # --- E. Thorns (Target: thorns_spines) ---
    # # Default: No thorns allowed (Safe Default)
    # # This logic applies if 'has_thorns' is explicitly 'no' OR if kids are present.
    # user_thorns = extracted_data.get("has_thorns") # User explicit preference
    
    # if kids == "yes" or user_thorns == "no":
    #     where_clauses.append("thorns_spines = 0") # 0 = False

    # # --- F. Allergy Constraints (Target: allergen_risk) ---
    # # Default: We only filter if the user EXPLICITLY mentions allergies.
    # # (Safe default for general population is "ignore", unlike poison)
    # allergies = extracted_data.get("allergy_constraints")
    # if allergies: 
    #     where_clauses.append("allergen_risk = 'none'")

    # # --- G. Brightness (Target: light_min, light_max) ---
    # # Default: Medium Light (Most common indoor condition)
    # brightness = extracted_data.get("brightness_level") or "medium"
    
    # # DB Check: Plant's range must include the user's brightness
    # # Assuming Enums are ordered or mapped to integers in DB, or string comparison works
    # where_clauses.append("light_min <= %s AND light_max >= %s")
    # params.append(brightness)
    # params.append(brightness)

    # # --- H. Direct/Indirect Light (Target: direct_sun_hours_max) ---
    # # Default: Indirect (Safest to prevent scorching)
    # light_type = extracted_data.get("direct_indirect") or "indirect"
    
    # if light_type == "indirect":
    #     # Plant must be okay with 0 hours direct sun OR strictly indirect
    #     where_clauses.append("direct_sun_hours_max IN ('0_hours', '0', 'none')")


    # =========================================================
    # 2. OPTIONAL HARD FILTERS (Ignore if None)
    # =========================================================

    # --- I. Maintenance (Target: care_difficulty) ---
    # maint = extracted_data.get("maintenance_level")
    # if maint:
    #     where_clauses.append("care_difficulty <= %s")
    #     params.append(maint)

    # # --- J. Size Preference (Target: recommended_pot_diameter_cm_max) ---
    # size_pref = extracted_data.get("plant_size_preference")
    # if size_pref == "small":
    #     where_clauses.append("recommended_pot_diameter_cm_max <= 20")
    # elif size_pref == "medium":
    #     where_clauses.append("recommended_pot_diameter_cm_max BETWEEN 20 AND 40")
    # elif size_pref == "large":
    #     where_clauses.append("recommended_pot_diameter_cm_max >= 40")

    # # --- K. Fragrance (Target: fragrance_level) ---
    # fragrance = extracted_data.get("fragrance_preference")
    # fragrance_enum_val = _get_fragrance_enum_val(extracted_data.get("fragrance_preference"))
    # if fragrance_enum_val != None:
    #     if fragrance_enum_val == "Low":
    #         where_clauses.append(f"fragrance_level <= '{fragrance_enum_val}'")
    #     elif fragrance_enum_val == "Medium":
    #         where_clauses.append(f"fragrance_level <= '{fragrance_enum_val}'")
    #     elif fragrance_enum_val == "High":
    #         where_clauses.append(f"fragrance_level >= 'Medium'")
    # if fragrance == "no_smell":
    #     where_clauses.append(f"fragrance_level < 'none'")
    # elif fragrance == "wants_smell":
    #      where_clauses.append("fragrance_level != 'none'")

    # =========================================================
    # 3. EXECUTION
    # =========================================================
    # if where_clauses:
    #     query += " WHERE " + " AND ".join(where_clauses)

    # print(f"DEBUG SQL: {query}")
    # print(f"DEBUG PARAMS: {params}")

    # try:
    #     cursor.execute(query, tuple(params))
    #     results = cursor.fetchall()
    #     return results
    # except mysql.connector.Error as err:
    #     print(f"DB Error: {err}")
    #     return []
    # finally:
    #     cursor.close()


if __name__ == "__main__":
    db_config = {
        "host": "localhost",
        "user": "root",
        "password": "Lehri@525",
        "database": "plant_recommendation"
    }

    connection = mysql.connector.connect(**db_config)
    extracted_data = {'reasoning': "User wants a single statement plant for a living room corner. The room is described as medium, which maps to 'standard' scale. There is decent free floor space, so placement can be on the floor. Light is indirect bright for most of the day, mapping to high_light brightness and indirect direction. Kids are present and one person has pollen allergies, so allergy_constraints set to 'pollen' and kids_present to 'yes'. The user wants a statement plant that is not too fragile, which maps to plant_size_preference 'statement' and plant_aesthetic_preference 'statement'. No pets, no other constraints mentioned.", 'space_context': {'room_label': 'living room', 'room_scale': 'standard'}, 'spatial_geometry': {'has_free_floor_space': 'yes'}, 'light_context': {'direct_indirect': 'indirect', 'brightness_level': 'high light'}, 'environment_context': {'environment_type': 'indoor'}, 'constraints_safety': {'kids_present': 'yes', 'allergy_constraints': 'pollen'}, 'plant_preferences': {'plant_size_preference': 'statement', 'fragrance_preference': 'unscented', 'plant_aesthetic_preference': 'statement'}}

    plants = fetch_plants_from_dict(extracted_data, connection)
    print(plants)