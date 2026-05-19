import logging
from typing import Any, Optional

import mysql.connector

from recommender.subagents.plant_search.schema import PlantFilterConfig, ZoneFilterResult
from recommender.subagents.plant_search.constants import FILTERS_TO_DROP

logger = logging.getLogger("plant_recommender.plant_search.service")


class PlantFilterService:
    """
    Service for filtering plants based on user requirements and zone constraints.
    Handles SQL query building and execution with progressive filter relaxation.
    """

    def __init__(self, db_connection: Any, config: PlantFilterConfig | None = None):
        self.db_connection = db_connection
        self.config = config or PlantFilterConfig()

    # ══════════════════════════════════════════════════════════════════════════
    # Public Methods
    # ══════════════════════════════════════════════════════════════════════════

    def filter_plants_for_zones(
        self,
        global_constraints: dict[str, Any],
        zone: dict[str, Any],
    ) -> tuple[dict[str, Any], ZoneFilterResult]:
        
        # Build global WHERE clauses
        global_where_clauses = self._build_global_clauses(global_constraints)

        # Build per-zone WHERE clauses
        climate_zone_hint = global_constraints.get("climate_zone_hint", None)
        zonal_where_clauses: dict[str, str] = self._build_zone_clauses(zone, climate_zone_hint)

        where_clauses = global_where_clauses | zonal_where_clauses
        plants, zone_result = self._execute_filter_query(zone["zone_id"], where_clauses)

        return plants, zone_result

    # def _filter_plants_for_zones(
    #     self,
    #     global_constraints: dict[str, Any],
    #     zones: list[dict[str, Any]],
    #     zone_ids_to_skip: list[str],
    # ) -> tuple[dict[str, dict[str, Any]], list[ZoneFilterResult]]:
    #     """
    #     Filter plants for all zones based on constraints.

    #     Returns:
    #         (filtered_plants_per_zone, zone_results)
    #     """
    #     # Build global WHERE clauses
    #     global_where_clauses = self._build_global_clauses(global_constraints)

    #     # Build per-zone WHERE clauses
    #     zonal_where_clauses = {}
    #     climate_zone_hint = global_constraints.get("climate_zone_hint", None)

    #     for zone in zones:
    #         zone_id = zone.get("zone_id")
    #         if zone_id in zone_ids_to_skip:
    #             logger.info("zone_skipped", extra={
    #                 "event": "zone_skipped",
    #                 "zone_id": zone_id,
    #                 "reason": "in_skip_list",
    #             })
    #             continue

    #         zonal_where_clauses[zone_id] = self._build_zone_clauses(zone, climate_zone_hint)

    #     # Merge global and zonal clauses
    #     where_clauses = {}
    #     if zonal_where_clauses:
    #         for zone_id, clauses in zonal_where_clauses.items():
    #             where_clauses[zone_id] = global_where_clauses | clauses
    #     else:
    #         where_clauses["global"] = global_where_clauses

    #     # Execute queries for each space
    #     space_specific_plants = {}
    #     zone_results = []

    #     for space, clauses in where_clauses.items():
    #         plants, result = self._execute_filter_query(space, clauses)
    #         space_specific_plants[space] = plants
    #         zone_results.append(result)

    #     return space_specific_plants, zone_results

    # ══════════════════════════════════════════════════════════════════════════
    # Private Methods - Clause Building
    # ══════════════════════════════════════════════════════════════════════════

    def _build_global_clauses(self, global_constraints: dict[str, Any]) -> dict[str, str]:
        """Build WHERE clauses from global constraints."""
        clauses = {}

        pets_present = global_constraints.get("pets_present", None)
        kids_present = global_constraints.get("kids_present", None)
        maint = global_constraints.get("maintenance_level", None)

        # Pet safety filters
        if pets_present is not None:
            toxicity_to_cats = True
            toxicity_to_dogs = True

            if pets_present == "cats":
                toxicity_to_cats = False
            if pets_present == "dogs":
                toxicity_to_dogs = False
            if pets_present == "both":
                toxicity_to_cats = False
                toxicity_to_dogs = False

            if not toxicity_to_cats:
                clauses["toxicity_to_cats"] = "toxicity_to_cats = 'No'"
            if not toxicity_to_dogs:
                clauses["toxicity_to_dogs"] = "toxicity_to_dogs = 'No'"

        # Child safety filters
        if kids_present == "yes":
            clauses["toxicity_to_kids"] = "toxicity_to_kids = 'No'"
            clauses["thorns_spines"] = "thorns_spines = False"

        # Maintenance filter
        if maint:
            clauses["care_difficulty"] = f"care_difficulty <= {maint}"

        return clauses

    def _build_zone_clauses(
        self,
        zone: dict[str, Any],
        climate_zone_hint: str | None
    ) -> dict[str, str]:
        """Build WHERE clauses for a specific zone."""
        clauses = {}

        brightness_level = zone.get("brightness_level")
        environment_type = zone.get("environment_type")

        # Light level filters
        if brightness_level:
            clauses["light_max"] = f"light_max >= '{brightness_level}'"
            clauses["light_min"] = f"light_min <= '{brightness_level}'"

        # Temperature filter
        absolute_temp_min_c = self._get_minimum_temperature_of_env(environment_type, climate_zone_hint)
        absolute_temp_min_c = self.config.default_temp_min_c  # Override with config default
        clauses["absolute_temp_min_c"] = f"absolute_temp_min_c <= {absolute_temp_min_c}"

        return clauses

    def _execute_filter_query(
        self,
        space: str,
        clauses: dict[str, str]
    ) -> tuple[dict[str, Any], ZoneFilterResult]:
        """
        Execute filter query with progressive filter relaxation.

        Returns:
            (plants_dict, zone_result)
        """
        cursor = self.db_connection.cursor(dictionary=True)
        base_query = f"SELECT * FROM {self.config.base_table}"

        filter_to_drop_index = -1
        results = []
        filters_dropped = []
        filters_applied = list(clauses.keys())

        while (
            len(results) == 0 and
            filter_to_drop_index < len(FILTERS_TO_DROP) and
            clauses
        ):
            clauses_to_apply = []
            for clause_key, clause in clauses.items():
                if filter_to_drop_index != -1 and FILTERS_TO_DROP[filter_to_drop_index] == clause_key:
                    filters_dropped.append(clause_key)
                    continue
                clauses_to_apply.append(clause)

            if clauses_to_apply:
                query = base_query + " WHERE " + " AND ".join(clauses_to_apply)
            else:
                query = base_query

            logger.debug("executing_query", extra={
                "event": "executing_query",
                "space": space,
                "query": query,
                "filter_drop_index": filter_to_drop_index,
            })

            try:
                cursor.execute(query)
                results = cursor.fetchall()
            except mysql.connector.Error as err:
                logger.error("db_query_failed", extra={
                    "event": "db_query_failed",
                    "space": space,
                    "error": str(err),
                })
                cursor.close()
                return {}, ZoneFilterResult(
                    zone_id=space,
                    success=False,
                    error_detail=str(err),
                    filters_applied=filters_applied,
                    filters_dropped=filters_dropped,
                )

            filter_to_drop_index += 1

        cursor.close()

        plants_dict = {result["plant_id"]: result for result in results}

        logger.info("zone_filtered", extra={
            "event": "zone_filtered",
            "zone_id": space,
            "plant_count": len(plants_dict),
            "filters_applied": [f for f in filters_applied if f not in filters_dropped],
            "filters_dropped": filters_dropped,
        })

        return plants_dict, ZoneFilterResult(
            zone_id=space,
            success=True,
            plant_count=len(plants_dict),
            filters_applied=[f for f in filters_applied if f not in filters_dropped],
            filters_dropped=filters_dropped,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Private Methods - Helper Functions
    # ══════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _get_minimum_temperature_of_env(
        environment_type: str | None,
        climate_zone_hint: str | None = None
    ) -> float:
        """Calculate minimum temperature based on environment and climate."""
        minimum_temp = -999.0

        if environment_type == "indoor":
            minimum_temp = +15.0  # Assume standard home heating levels.
        elif environment_type == "outdoor_balcony":
            minimum_temp = -10.0  # Assume a temperate/average winter to be safe.
        elif environment_type == "outdoor_ground":
            minimum_temp = -20.0  # Most restrictive default.
        elif environment_type == "greenhouse":
            minimum_temp = +5.0  # Assume a "Frost-Free" but unheated structure.

        if climate_zone_hint is not None:
            if climate_zone_hint == "tropical":
                minimum_temp += +13.0
            elif climate_zone_hint == "arid":
                minimum_temp += 0.0
            elif climate_zone_hint == "cold":
                minimum_temp += -20.0
            elif climate_zone_hint == "temperate":
                minimum_temp += -5.0

        return minimum_temp

    @staticmethod
    def filter_by_heat_tolerance(
        brightness_level: str,
        climate_hint: str | None = None,
        environment_type: str | None = None
    ) -> int:
        """Determine required heat tolerance level."""
        required_min = 1

        # Core climate logic
        if climate_hint in ["Arid", "Tropical"]:
            if brightness_level in ["High", "Direct Sunlight"]:
                required_min = 3  # Extreme
            else:
                required_min = 2  # Ambient

        elif climate_hint == "Temperate" and brightness_level in ["High", "Direct Sunlight"]:
            required_min = 2  # The "Hot Box" base

        elif not climate_hint and brightness_level in ["High", "Direct Sunlight"]:
            required_min = 2

        # Edge case: Sunroom/Greenhouse Effect
        is_hot_box = (
            climate_hint in ["Temperate", "Cold", None] and
            brightness_level in ["High", "Direct Sunlight"] and
            environment_type in ["indoor", "greenhouse"]
        )

        if is_hot_box:
            required_min = 2
        elif environment_type == "indoor" and required_min > 1:
            required_min -= 1

        return required_min

    @staticmethod
    def get_required_rain_tolerance(
        brightness: str,
        climate_hint: str | None = None,
        environment: str | None = None
    ) -> int:
        """Determine required rain tolerance level."""
        rain_tolerance_category_scale_map = {"low": 0, "medium": 1, "high": 2}
        level = "medium"

        if environment == "indoor":
            level = "low"

        if environment == "outdoor_balcony":
            level = "medium"

        if climate_hint == "Tropical":
            level = "high"

        if climate_hint == "Arid":
            level = "low"

        if brightness in ["Medium", "Low"]:
            level = "high"

        return rain_tolerance_category_scale_map[level]

    @staticmethod
    def _get_fragrance_enum_val(fragrance_pref: str | None) -> str | None:
        """Convert fragrance preference to enum value."""
        if fragrance_pref is None:
            return None
        if fragrance_pref == "unscented":
            return "Low"
        if fragrance_pref == "light_scent":
            return "Medium"
        if fragrance_pref == "strong_scent":
            return "High"
        return None
