-- Plant Database Schema - Using MySQL Native ENUM Types
-- =======================================================

-- MySQL ENUM allows both numeric (index) and string values in queries!
-- ENUM('Low', 'Medium', 'High') can be queried as:
--   - WHERE field = 'Low'      (string - most readable)
--   - WHERE field = 1          (numeric index - 1-based!)
--   - WHERE field = 'Medium'
--   - WHERE field = 2
-- And comparison operators work: <, >, <=, >= based on the order defined

-- IMPORTANT: MySQL ENUM indices are 1-BASED, not 0-based!
-- ENUM('Low', 'Medium', 'High') → 'Low'=1, 'Medium'=2, 'High'=3

-- ==========================================
-- Single Table: plants
-- ==========================================
CREATE TABLE plants_v3 (
    -- Identity
    plant_id VARCHAR(100) PRIMARY KEY,
    scientific_name VARCHAR(255) NOT NULL,
    common_name VARCHAR(255),
    plant_type VARCHAR(255) NOT NULL,
    life_cycle VARCHAR(255) NOT NULL,
    growth_habit VARCHAR(255) NOT NULL,
    description TEXT,
    places JSON COMMENT 'List of countries/cities as JSON array',
    
    -- Aliases (stored as JSON array of objects)
    aliases JSON COMMENT 'Array of {alias, locale, alias_type}',
    
    -- Care Profile - Light
    -- Using exact light level names from your schema
    light_min ENUM('Deep Shade', 'Low Light', 'Medium Light', 'High Light', 'Direct Sunlight') NOT NULL COMMENT '25-75fc, 75-200fc, 200-500fc, 500-1000fc, 1000+fc',
    light_max ENUM('Deep Shade', 'Low Light', 'Medium Light', 'High Light', 'Direct Sunlight') NOT NULL COMMENT '25-75fc, 75-200fc, 200-500fc, 500-1000fc, 1000+fc',
    direct_sun_hours_max INT UNSIGNED,
    light_notes TEXT,
    
    -- Care Profile - Water
    water_need ENUM('Low', 'Medium', 'High') NOT NULL,
    drought_tolerance ENUM('Low', 'Medium', 'High') NOT NULL,
    waterlogging_tolerance ENUM('Low', 'Medium', 'High') NOT NULL,
    
    -- Care Profile - Soil
    soil_texture SET('sandy', 'silty', 'clay', 'loamy', 'peaty', 'chalky'),
    soil_drainage VARCHAR(255) NOT NULL,
    potting_mix_notes TEXT,
    preferred_ph_min DECIMAL(3,1),
    preferred_ph_max DECIMAL(3,1),
    salt_tolerance ENUM('Low', 'Medium', 'High') COMMENT 'Low(2–3 dS/m), Medium(3-6 dS/m), High(6–8 dS/m)',
    
    -- Care Profile - Humidity and Air
    humidity_pref ENUM('Low', 'Medium', 'High') NOT NULL,
    dry_air_tolerance ENUM('Low', 'Medium', 'High') NOT NULL,
    ventilation_need ENUM('Low', 'Medium', 'High') NOT NULL,
    
    -- Care Profile - Temperature
    comfort_temp_min_c DECIMAL(4,1),
    comfort_temp_max_c DECIMAL(4,1),
    absolute_temp_min_c DECIMAL(4,1),
    heat_tolerance ENUM('Low', 'Medium', 'High') NOT NULL,
    
    -- Care Profile - Care Difficulty
    beginner_friendly BOOLEAN DEFAULT FALSE,
    care_difficulty ENUM('Low', 'Medium', 'High') NOT NULL,
    growth_rate ENUM('Low', 'Medium', 'High') NOT NULL,
    fertilizer_frequency ENUM('weekly', 'biweekly', 'monthly', 'bimonthly', 'quarterly', 'semiannually', 'annually') NOT NULL,
    
    -- Safety Profile - Toxicity
    toxicity_to_cats VARCHAR(20) NOT NULL,
    toxicity_to_dogs VARCHAR(20) NOT NULL,
    toxicity_to_kids VARCHAR(20) NOT NULL,
    
    -- Safety Profile - Physical Risks
    irritant_sap BOOLEAN DEFAULT FALSE,
    thorns_spines BOOLEAN DEFAULT FALSE,
    choking_hazard BOOLEAN DEFAULT FALSE,
    
    -- Safety Profile - Health Risks
    allergen_risk ENUM('Low', 'Medium', 'High', 'Very High') NOT NULL COMMENT 'Based on OPALS Rating: Low(1-3), Medium(4-6), High(7-8), Very High(9-10)',
    pest_attraction_risk ENUM('Low', 'Medium', 'High') NOT NULL,
    
    -- Placement Profile - Placement Modes
    suitable_placements JSON COMMENT 'Array of placements like ["indoor", "outdoor", "balcony"]',
    hanging_required BOOLEAN DEFAULT FALSE,
    climbing_support_required BOOLEAN DEFAULT FALSE,
    
    -- Placement Profile - Space Requirements
    min_clearance_width_cm DECIMAL(6,2),
    recommended_pot_diameter_cm_min DECIMAL(6,2),
    recommended_pot_diameter_cm_max DECIMAL(6,2),
    
    -- Placement Profile - Practicality Risks
    stability_score_hint ENUM('Static', 'Dynamic', 'Unstable') NOT NULL COMMENT 'Static(High Stability), Dynamic(Responsive), Unstable',
    mess_score_hint ENUM('Low', 'Medium', 'High') NOT NULL,
    fragility_score_hint ENUM('Low', 'Medium', 'High') NOT NULL,
    
    -- Placement Profile - Exposure Tolerance
    wind_tolerance ENUM('Low', 'Medium', 'High') NOT NULL,
    rain_tolerance ENUM('Low', 'Medium', 'High') NOT NULL,
    foot_traffic_tolerance ENUM('Low', 'Medium', 'High') NOT NULL,
    
    -- Function Profile - Edible
    is_edible BOOLEAN DEFAULT FALSE,
    edible_parts JSON COMMENT 'Array like ["fruit", "leaves", "root"]',
    
    -- Aesthetic Profile - Style Alignment
    style_tags JSON COMMENT 'Array like ["tropical", "minimalist"]',
    silhouette_tags JSON COMMENT 'Array like ["compact", "arching"]',
    air_purifying_score ENUM('Low', 'Medium', 'High') NOT NULL,
    
    -- Aesthetic Profile - Visual Characteristics
    color_tags JSON COMMENT 'Array like ["green", "variegated"]',
    leaf_size ENUM('Tiny', 'Small', 'Medium', 'Large', 'Giant') NOT NULL COMMENT 'Tiny(<1in), Small(1-2in), Medium(3-6in), Large(7-15in), Giant(>15in)',
    texture_tags JSON COMMENT 'Array like ["glossy", "fuzzy"]',
    
    -- Aesthetic Profile - Sensory Traits
    flowering_behavior ENUM('One-Time', 'Repeat Bloomer', 'Non-Stop', 'Life-Cycle Finisher') NOT NULL,
    flowering_season ENUM('Late Winter', 'Early Spring', 'Late Spring', 'Summer', 'Late Summer/Fall', 'Winter', 'Year-Round') NOT NULL,
    fragrance_level ENUM('Low', 'Medium', 'High') NOT NULL,
    fragrance_time ENUM('Day', 'Night', 'Both', 'None') NOT NULL,
    
    -- Market Profile - Pricing
    price_tier ENUM('Budget', 'Affordable', 'Moderate', 'Premium', 'Luxury') NOT NULL,
    typical_price_min DECIMAL(10,2),
    typical_price_max DECIMAL(10,2),
    
    -- Market Profile - Availability
    availability_regions JSON COMMENT 'Array of regions/countries',
    common_in_nurseries BOOLEAN DEFAULT FALSE,
    
    -- Timestamps
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    
    -- Constraints
    CHECK (preferred_ph_min BETWEEN 0 AND 14),
    CHECK (preferred_ph_max BETWEEN 0 AND 14),
    CHECK (preferred_ph_min <= preferred_ph_max),
    CHECK (recommended_pot_diameter_cm_min <= recommended_pot_diameter_cm_max),
    CHECK (typical_price_min <= typical_price_max),
    
    -- Indexes
    INDEX idx_common_name (common_name),
    INDEX idx_plant_type (plant_type),
    INDEX idx_care_difficulty (care_difficulty),
    INDEX idx_beginner_friendly (beginner_friendly),
    INDEX idx_light_min (light_min),
    INDEX idx_light_max (light_max),
    INDEX idx_toxicity_pets (toxicity_to_cats, toxicity_to_dogs),
    INDEX idx_edible (is_edible),
    INDEX idx_price_tier (price_tier)
    
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ==========================================
-- QUERYING WITH MYSQL ENUM - ALL METHODS WORK!
-- ==========================================

-- Method 1: Using String Values (Most Readable and Recommended)
SELECT plant_id, common_name, care_difficulty
FROM plants
WHERE care_difficulty = 'Low';

SELECT plant_id, common_name, heat_tolerance
FROM plants
WHERE heat_tolerance IN ('Medium', 'High');

-- Method 2: Using Numeric Index (1-based!)
-- ENUM('Low', 'Medium', 'High') → Low=1, Medium=2, High=3
SELECT plant_id, common_name, care_difficulty
FROM plants
WHERE care_difficulty = 1;  -- Low

-- Method 3: Comparison Operators with Strings
-- Comparisons work based on the ENUM order!
SELECT plant_id, common_name, care_difficulty
FROM plants
WHERE care_difficulty <= 'Medium';  -- Low or Medium

SELECT plant_id, common_name, heat_tolerance
FROM plants
WHERE heat_tolerance >= 'Medium';  -- Medium or High

-- Method 4: Comparison Operators with Numeric Index
SELECT plant_id, common_name, care_difficulty
FROM plants
WHERE care_difficulty <= 2;  -- Low (1) or Medium (2)

-- ==========================================
-- Sample Insert Statement
-- ==========================================

INSERT INTO plants_v3 (
    -- Identity
    plant_id, scientific_name, common_name, plant_type, life_cycle, growth_habit, description, places,
    aliases,
    
    -- Care - Light (use string values!)
    light_min, light_max, direct_sun_hours_max, light_notes,
    
    -- Care - Water
    water_need, drought_tolerance, waterlogging_tolerance,
    
    -- Care - Soil
    soil_texture, soil_drainage, potting_mix_notes, preferred_ph_min, preferred_ph_max, salt_tolerance,
    
    -- Care - Humidity/Air
    humidity_pref, dry_air_tolerance, ventilation_need,
    
    -- Care - Temperature
    comfort_temp_min_c, comfort_temp_max_c, absolute_temp_min_c, heat_tolerance,
    
    -- Care - Difficulty
    beginner_friendly, care_difficulty, growth_rate, fertilizer_frequency,
    
    -- Safety - Toxicity
    toxicity_to_cats, toxicity_to_dogs, toxicity_to_kids,
    
    -- Safety - Physical/Health
    irritant_sap, thorns_spines, choking_hazard, allergen_risk, pest_attraction_risk,
    
    -- Placement
    suitable_placements, hanging_required, climbing_support_required,
    min_clearance_width_cm, recommended_pot_diameter_cm_min, recommended_pot_diameter_cm_max,
    stability_score_hint, mess_score_hint, fragility_score_hint,
    wind_tolerance, rain_tolerance, foot_traffic_tolerance,
    
    -- Function
    is_edible, edible_parts,
    
    -- Aesthetic
    style_tags, silhouette_tags, air_purifying_score,
    color_tags, leaf_size, texture_tags,
    flowering_behavior, flowering_season, fragrance_level, fragrance_time,
    
    -- Market
    price_tier, typical_price_min, typical_price_max, availability_regions, common_in_nurseries
    
) VALUES (
    -- Identity
    'monstera_deliciosa_001',
    'Monstera deliciosa',
    'Swiss Cheese Plant',
    'vine',
    'perennial',
    'climbing',
    'A popular tropical houseplant known for its large, split leaves',
    JSON_ARRAY('USA', 'UK', 'Australia', 'India'),
    JSON_ARRAY(
        JSON_OBJECT('alias', 'Swiss Cheese Plant', 'locale', 'en', 'alias_type', 'common'),
        JSON_OBJECT('alias', 'Monstera', 'locale', 'en', 'alias_type', 'common')
    ),
    
    -- Care - Light (STRING VALUES!)
    'Low Light', 'Medium Light', 2, 'Tolerates low light but grows best in bright, indirect light',
    
    -- Care - Water
    'Medium', 'Low', 'Low',
    
    -- Care - Soil
    'loamy,peaty', 'well-drained', 'Use well-draining potting mix', 5.5, 7.0, 'Low',
    
    -- Care - Humidity/Air
    'High', 'Low', 'Medium',
    
    -- Care - Temperature
    15.0, 29.0, 10.0, 'Medium',
    
    -- Care - Difficulty
    TRUE, 'Low', 'Fast', 'monthly',
    
    -- Safety - Toxicity
    TRUE, TRUE, TRUE,
    
    -- Safety - Physical/Health
    TRUE, FALSE, FALSE, 'Low', 'Low',
    
    -- Placement
    JSON_ARRAY('indoor', 'greenhouse'), FALSE, TRUE,
    100.0, 20.0, 40.0,
    'Dynamic', 'Low', 'Medium',
    'Low', 'Low', 'Low',
    
    -- Function
    TRUE, JSON_ARRAY('fruit'),
    
    -- Aesthetic
    JSON_ARRAY('tropical', 'modern'),
    JSON_ARRAY('climbing', 'spreading'),
    'Medium',
    JSON_ARRAY('green', 'glossy'),
    'Large',
    JSON_ARRAY('glossy', 'fenestrated'),
    'One-Time', 'Summer', 'Low', 'None',
    
    -- Market
    'Affordable', 15.00, 50.00,
    JSON_ARRAY('North America', 'Europe', 'Asia'),
    TRUE
);

-- ==========================================
-- PRACTICAL QUERY EXAMPLES
-- ==========================================

-- Example 1: Find LOW maintenance plants (using string)
SELECT plant_id, common_name, care_difficulty
FROM plants
WHERE care_difficulty = 'Low';

-- Example 2: Find plants with LOW or MEDIUM care difficulty
SELECT plant_id, common_name, care_difficulty
FROM plants
WHERE care_difficulty IN ('Low', 'Medium');

-- Example 3: Find plants needing at most MEDIUM light
SELECT plant_id, common_name, light_min, light_max
FROM plants
WHERE light_min <= 'Medium Light';  -- Deep Shade, Low Light, or Medium Light

-- Example 4: Complex query with multiple ENUM fields
SELECT plant_id, common_name
FROM plants
WHERE care_difficulty = 'Low'
  AND light_min <= 'Low Light'
  AND heat_tolerance >= 'Medium'
  AND waterlogging_tolerance >= 'Medium';

-- Example 5: Find hardy plants (high tolerances)
SELECT plant_id, common_name
FROM plants
WHERE heat_tolerance = 'High'
  AND drought_tolerance = 'High'
  AND wind_tolerance = 'High';

-- Example 6: Sorting by ENUM (order matters!)
SELECT plant_id, common_name, care_difficulty
FROM plants
ORDER BY care_difficulty ASC;  -- Low, Medium, High

SELECT plant_id, common_name, light_min
FROM plants
ORDER BY light_min ASC;  -- Deep Shade → Direct Sunlight

-- Example 7: Grouping and counting
SELECT care_difficulty, COUNT(*) as count
FROM plants
GROUP BY care_difficulty
ORDER BY care_difficulty;

-- Example 8: Filter by light range
SELECT plant_id, common_name, light_min, light_max
FROM plants
WHERE light_min <= 'Low Light' 
  AND light_max >= 'Medium Light';

-- ==========================================
-- IMPORTANT NOTES ABOUT MYSQL ENUM
-- ==========================================

/*
✅ ADVANTAGES:
- Can query with readable strings: WHERE field = 'Low'
- Comparison operators work based on order
- More compact storage than VARCHAR
- Self-documenting (shows valid values)

⚠️ IMPORTANT CONSIDERATIONS:

1. ENUM indices are 1-BASED, not 0-based!
   ENUM('Low', 'Medium', 'High'):
   - 'Low' = 1 (not 0!)
   - 'Medium' = 2
   - 'High' = 3
   - NULL or invalid = 0

2. Comparison operators use the ORDER of definition:
   WHERE care_difficulty <= 'Medium'  
   matches 'Low' and 'Medium' because they come before 'High'

3. Case sensitivity:
   - ENUM values are case-INSENSITIVE by default
   - 'low', 'Low', 'LOW' are all treated the same

4. Adding new values:
   ALTER TABLE plants MODIFY COLUMN care_difficulty ENUM('Low', 'Medium', 'High', 'Very High');
   - Easy to add at the end
   - Can be tricky to insert in the middle (may require rebuild)

5. Use strings in application code (recommended):
   query = "SELECT * FROM plants WHERE care_difficulty = %s"
   cursor.execute(query, ('Low',))

6. ENUM vs SET:
   - ENUM: Single value from a list
   - SET: Multiple values from a list (like soil_texture)
*/

-- ==========================================
-- APPLICATION CODE EXAMPLES
-- ==========================================

/*
Python example using strings:
```python
# Define constants for readability
class CareDifficulty:
    LOW = 'Low'
    MEDIUM = 'Medium'
    HIGH = 'High'

class LightLevel:
    DEEP_SHADE = 'Deep Shade'
    LOW_LIGHT = 'Low Light'
    MEDIUM_LIGHT = 'Medium Light'
    HIGH = 'High'
    DIRECT_SUNLIGHT = 'Direct Sunlight'

# Query using string values
query = "SELECT * FROM plants WHERE care_difficulty = %s AND light_min <= %s"
cursor.execute(query, (CareDifficulty.LOW, LightLevel.MEDIUM_LIGHT))
```

JavaScript/Node.js example:
```javascript
const CareDifficulty = {
    LOW: 'Low',
    MEDIUM: 'Medium',
    HIGH: 'High'
};

const query = "SELECT * FROM plants WHERE care_difficulty = ? AND heat_tolerance >= ?";
connection.query(query, [CareDifficulty.LOW, 'Medium'], (err, results) => {
    // handle results
});
```
*/