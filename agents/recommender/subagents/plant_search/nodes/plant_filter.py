import logging
from typing import Any

from langgraph.runtime import Runtime

from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity
from recommender.subagents.plant_search.schema import (
    PlantSearchSchema,
    RuntimeContext,
    PlantFilterConfig,
)
from recommender.subagents.plant_search.services.plant_filter_service import PlantFilterService

logger = logging.getLogger("plant_recommender.plant_search.node")


async def recommend_plants(
    state: PlantSearchSchema,
    runtime: Runtime[RuntimeContext],
) -> dict:
    """
    Filters and recommends plants based on user requirements and zone constraints.

    Uses PlantFilterService to:
    - Build SQL queries from global and zone-specific constraints
    - Execute queries with progressive filter relaxation
    - Track success/failure per zone
    """

    # ── Runtime context validation ────────────────────────────────────────────
    try:
        agent_name = runtime.context["agent_name"]
    except KeyError as e:
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name="unknown",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                details="agent_name is required in runtime context.",
            )
        }

    try:
        db_connection = runtime.context["db_connection"]
    except KeyError as e:
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name=agent_name,
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                details="db_connection is required in runtime context.",
            )
        }

    logger.info("plant_filtering_started", extra={
        "event": "plant_filtering_started",
        "agent_name": agent_name,
    })

    # ── Extract requirements from state ───────────────────────────────────────
    user_requirements = state.multi_zone_extraction_result_flattened
    if not user_requirements:
        return {
            "error": AgentError.from_logic(
                agent_name=agent_name,
                message="No flattened user requirements available.",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
            )
        }

    global_constraints = user_requirements.get("global_constraints", {})
    zones = user_requirements.get("zones", [])

    # Get zones to skip from data quality check
    data_quality = state.data_quality or {}
    zones_to_skip_list = data_quality.get("zones_to_skip", [])
    zone_ids_to_skip = [z["zone_id"] for z in zones_to_skip_list if z.get("fields_required")]

    logger.info("filter_context", extra={
        "event": "filter_context",
        "agent_name": agent_name,
        "zone_count": len(zones),
        "zones_to_skip": zone_ids_to_skip,
    })

    # ── Service setup ─────────────────────────────────────────────────────────
    config = PlantFilterConfig()
    service = PlantFilterService(db_connection=db_connection, config=config)

    # ── Execute filtering ─────────────────────────────────────────────────────
    try:
        space_specific_plants, zone_results = service.filter_plants_for_zones(
            global_constraints=global_constraints,
            zones=zones,
            zone_ids_to_skip=zone_ids_to_skip,
        )
    except Exception as e:
        logger.error("plant_filtering_failed", extra={
            "event": "plant_filtering_failed",
            "agent_name": agent_name,
            "error": str(e),
        })
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name=agent_name,
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
                details="Database query execution failed.",
            )
        }

    # ── Log results ───────────────────────────────────────────────────────────
    failed_zones = [r for r in zone_results if not r.success]
    succeeded_zones = [r for r in zone_results if r.success]

    if failed_zones:
        logger.warning("partial_filtering_failure", extra={
            "event": "partial_filtering_failure",
            "agent_name": agent_name,
            "failed_zones": [r.zone_id for r in failed_zones],
            "succeeded_zones": [r.zone_id for r in succeeded_zones],
            "failure_details": {r.zone_id: r.error_detail for r in failed_zones},
        })

    total_plants = sum(len(plants) for plants in space_specific_plants.values())

    logger.info("plant_filtering_completed", extra={
        "event": "plant_filtering_completed",
        "agent_name": agent_name,
        "total_plants_found": total_plants,
        "zones_processed": len(zone_results),
        "zones_succeeded": len(succeeded_zones),
        "zones_failed": len(failed_zones),
    })

    # ── Handle complete failure ───────────────────────────────────────────────
    if not succeeded_zones and zones:
        return {
            "error": AgentError.from_logic(
                agent_name=agent_name,
                message="All zones failed during plant filtering.",
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
                context={"failures": {r.zone_id: r.error_detail for r in failed_zones}},
            )
        }

    return {
        "filtered_plants_per_geometry": space_specific_plants,
        "error": None,
    }
