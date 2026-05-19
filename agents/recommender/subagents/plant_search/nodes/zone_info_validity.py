import logging

from langgraph.runtime import Runtime

from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity
from recommender.subagents.plant_search.schema import RuntimeContext, PlantInventorySchema
from recommender.subagents.plant_search.constants import (
    ZONE_FIELDS_NEEDED_FOR_FILTERING,
    GLOBAL_CONSTRAINTS_GOOD_TO_HAVE,
)
from recommender.subagents.plant_search.utils import flatten_user_requirement_schema, flatten_basemodel

logger = logging.getLogger("plant_recommender.plant_search.node")



async def check_zone_info_validity(
        state: PlantInventorySchema,
        runtime: Runtime[RuntimeContext]
):
    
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

    logger.info("data_quality_check_started", extra={
        "event": "data_quality_check_started",
        "agent_name": agent_name,
    })


    #zone_info = state.zone_info
    global_constraints = state.global_info

    # ── Flatten zone info ─────────────────────────────────────────────
    try:
        zone_info = flatten_basemodel(state.zone_info)
    except Exception as e:
        logger.error("flatten_schema_failed", extra={
            "event": "flatten_schema_failed",
            "agent_name": agent_name,
            "error": str(e),
        })
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name=agent_name,
                code=ErrorCode.VALIDATION_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
                details="Failed to flatten zone info schema.",
            )
        }


    # ── Flatten global constraints info ─────────────────────────────────────────────
    try:
        global_constraints = flatten_basemodel(state.global_info)
    except Exception as e:
        logger.error("flatten_schema_failed", extra={
            "event": "flatten_schema_failed",
            "agent_name": agent_name,
            "error": str(e),
        })
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name=agent_name,
                code=ErrorCode.VALIDATION_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
                details="Failed to flatten global info schema.",
            )
        }

    good_to_have = []
    for field, value in global_constraints.items():
        if not value and field in GLOBAL_CONSTRAINTS_GOOD_TO_HAVE:
            good_to_have.append(field)

    if good_to_have:
        logger.info("missing_global_constraints", extra={
            "event": "missing_global_constraints",
            "agent_name": agent_name,
            "missing_fields": good_to_have,
        })


    # ── Check zone data quality ───────────────────────────────────────────────

    zone_id = zone_info.get("zone_id", "unknown")
    fields_required = []

    for field, value in zone_info.items():
        if field in ZONE_FIELDS_NEEDED_FOR_FILTERING and not value:
            fields_required.append(field)

    if fields_required:
        logger.error("zone_missing_required_fields", extra={
            "event": "zone_missing_required_fields",
            "agent_name": agent_name,
            "zone_id": zone_id,
            "missing_fields": fields_required,
        })

        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name=agent_name,
                code=ErrorCode.VALIDATION_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
                details=f"Required fileds {fields_required} for zone processing missing",
            )
        }
    
    print("SARA LOPEZ")

    return {
        "zone_info_flattened": zone_info,
        "global_info_flattened": global_constraints,
        # "data_quality": {
        #     "good_to_have": good_to_have,
        #     "zones_available": zones_available,
        #     "zones_to_skip": zones_to_skip,
        # },
        "error": None,
    }







# async def check_data_quality(
#     state: PlantSearchSchema,
#     runtime: Runtime[RuntimeContext],
# ) -> dict:
#     """
#     Checks the quality of input data for plant recommendation.

#     Validates that required fields are present and identifies:
#     - Missing global constraints (good to have)
#     - Zones that may need to be skipped due to missing required fields
#     """

#     # ── Runtime context validation ────────────────────────────────────────────
#     try:
#         agent_name = runtime.context["agent_name"]
#     except KeyError as e:
#         return {
#             "error": AgentError.from_exception(
#                 exc=e,
#                 agent_name="unknown",
#                 code=ErrorCode.MISSING_INPUT,
#                 severity=ErrorSeverity.FATAL,
#                 recoverable=False,
#                 details="agent_name is required in runtime context.",
#             )
#         }

#     logger.info("data_quality_check_started", extra={
#         "event": "data_quality_check_started",
#         "agent_name": agent_name,
#     })

#     # ── Flatten user requirements ─────────────────────────────────────────────
#     try:
#         user_requirement = flatten_user_requirement_schema(state.multi_zone_extraction_result)
#     except Exception as e:
#         logger.error("flatten_schema_failed", extra={
#             "event": "flatten_schema_failed",
#             "agent_name": agent_name,
#             "error": str(e),
#         })
#         return {
#             "error": AgentError.from_exception(
#                 exc=e,
#                 agent_name=agent_name,
#                 code=ErrorCode.VALIDATION_FAILED,
#                 severity=ErrorSeverity.HIGH,
#                 recoverable=False,
#                 details="Failed to flatten user requirement schema.",
#             )
#         }

#     # ── Check global constraints ──────────────────────────────────────────────
#     good_to_have = []
#     global_constraints = user_requirement.get("global_constraints", {})

#     for field, value in global_constraints.items():
#         if not value and field in GLOBAL_CONSTRAINTS_GOOD_TO_HAVE:
#             good_to_have.append(field)

#     if good_to_have:
#         logger.info("missing_global_constraints", extra={
#             "event": "missing_global_constraints",
#             "agent_name": agent_name,
#             "missing_fields": good_to_have,
#         })

#     # ── Check zone data quality ───────────────────────────────────────────────
#     zones = user_requirement.get("zones", [])
#     zones_available = len(zones) > 0
#     zones_to_skip = []

#     for zone in zones:
#         zone_id = zone.get("zone_id", "unknown")
#         fields_required = []

#         for field, value in zone.items():
#             if field in ZONE_FIELDS_NEEDED_FOR_FILTERING and not value:
#                 fields_required.append(field)

#         zones_to_skip.append({
#             "zone_id": zone_id,
#             "fields_required": fields_required,
#         })

#         if fields_required:
#             logger.warning("zone_missing_required_fields", extra={
#                 "event": "zone_missing_required_fields",
#                 "agent_name": agent_name,
#                 "zone_id": zone_id,
#                 "missing_fields": fields_required,
#             })

#     logger.info("data_quality_check_completed", extra={
#         "event": "data_quality_check_completed",
#         "agent_name": agent_name,
#         "zones_available": zones_available,
#         "zone_count": len(zones),
#         "good_to_have_count": len(good_to_have),
#     })

#     return {
#         "multi_zone_extraction_result_flattened": user_requirement,
#         "data_quality": {
#             "good_to_have": good_to_have,
#             "zones_available": zones_available,
#             "zones_to_skip": zones_to_skip,
#         },
#         "error": None,
#     }
