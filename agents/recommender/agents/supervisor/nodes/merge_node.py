"""
merge_node — FloraMind Supervisor decision center.

Runs after extraction_node and classification_node (parallel). Reconciles
their outputs with the current workspace state and produces the correct state
transitions before supervisor_node runs.

Pure Python. No LLM. No async calls. Never crashes — all errors are caught
and produce safe fallbacks.
"""

import logging
from typing import Optional

from langchain_core.runnables import RunnableConfig

from recommender.agents.events import (
    MergeIntentResolvedEvent,
    MergeZoneTransitionEvent,
    MergeWorkspaceClearedEvent,
    MergeRefinementAppliedEvent,
)
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SupervisorState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
)
from recommender.data_schemas_enums.user_schema import (
    MultiZoneExtractionResult,
    ZoneRequest,
)

logger = logging.getLogger(__name__)

AGENT_NAME = "merge_node"

VALID_QUERY_RELATIONS = {
    "continuation",
    "refinement",
    "new_context",
    "zone_transition",
    "new_recommendation",
    "user_override",
    "context_switch_back",
}

# clarification_question semantic values — four distinct uses:
#   "zone_selection"   → multiple zones detected; supervisor emits zone_selection UI event
#   "need_more_info"   → no zones extracted; supervisor asks user to describe their space
#   "zone_reactivated" → revisiting a completed/dismissed zone; supervisor opens with
#                        "Back to your X..." acknowledgement
#   <string>           → compliance_note from user_override; supervisor appends to
#                        recommendation response then clears this field


# ══════════════════════════════════════════════════════════════════════════════
# Step 1 — Helper functions (pure, individually testable)
# ══════════════════════════════════════════════════════════════════════════════


def _parse_extraction_result(
    raw_result: dict | None,
) -> MultiZoneExtractionResult | None:
    """
    Parse raw TurnExtraction.raw_result dict into MultiZoneExtractionResult.
    Returns None on any exception — callers treat None as "no extraction data".
    """
    if not raw_result:
        return None
    try:
        return MultiZoneExtractionResult.model_validate(raw_result)
    except Exception:
        logger.warning(
            "Failed to parse extraction result — raw_result[:200]: %s",
            str(raw_result)[:200],
            exc_info=True,
        )
        return None


def _deep_merge_zone_request(existing: dict, delta: dict) -> dict:
    """
    CRITICAL — recursively merge delta into existing zone_request dict.

    Rules per key in delta:
      delta_val is None                               → skip (keep existing)
      isinstance(delta_val, dict)
        and isinstance(existing.get(key), dict)       → recurse into sub-dict
      isinstance(delta_val, dict)
        and existing.get(key) is not a dict           → overwrite with delta_val
      isinstance(delta_val, list) and not delta_val   → skip (keep existing)
      isinstance(delta_val, list) and delta_val       → overwrite
      scalar non-None                                 → overwrite

    Result:
      - Existing fields not in delta are preserved.
      - New keys in delta are added.
      - Empty list and None in delta never overwrite existing values.
    """
    result = dict(existing)
    for key, delta_val in delta.items():
        if delta_val is None:
            continue
        if isinstance(delta_val, list):
            if delta_val:
                result[key] = delta_val
            # empty list → keep existing
        elif isinstance(delta_val, dict):
            existing_val = result.get(key)
            if isinstance(existing_val, dict):
                result[key] = _deep_merge_zone_request(existing_val, delta_val)
            else:
                result[key] = delta_val
        else:
            result[key] = delta_val
    return result


def _create_zone_session(
    zone_request: ZoneRequest,
    turn_count: int,
    status: str = "unstarted",
) -> ZoneSession:
    """
    Create a ZoneSession from a ZoneRequest.
    turn_activated is set only when status == "active".
    """
    return ZoneSession(
        zone_id=zone_request.zone_id,
        user_label=zone_request.user_label,
        status=status,
        zone_request=zone_request.model_dump(mode="json"),
        image_index=zone_request.linked_image_index,
        turn_activated=turn_count if status == "active" else None,
    )


def _find_image_index(
    current_image_hash: str,
    images: dict,
) -> int | str | None:
    """
    Find the key in world_model.images whose original_image.image_hash
    matches current_image_hash. Returns the key or None if not found.
    """
    for key, image_schema in images.items():
        try:
            if image_schema.original_image.image_hash == current_image_hash:
                return key
        except AttributeError:
            continue
    logger.warning(
        "Image hash '%s' not found in world_model.images (keys: %s)",
        current_image_hash,
        list(images.keys()),
    )
    return None


def _sync_interaction_helpers(
    zone_sessions: dict[str, ZoneSession],
    active_zone_id: str | None,
) -> dict:
    """
    Build the InteractionState helper fields that must always be in sync
    with zone_sessions. Called last before building the return value.

    Returns dict of interaction updates:
      current_zone    = zone_sessions[active_zone_id].zone_request if active_zone_id else None
      active_zone_ids = [active_zone_id] if active_zone_id else []
      pending_zones   = [s.zone_request for s in zone_sessions.values()
                         if s.status == "unstarted" and s.zone_request is not None]
    """
    current_zone: Optional[dict] = None
    if active_zone_id and active_zone_id in zone_sessions:
        current_zone = zone_sessions[active_zone_id].zone_request

    active_zone_ids: list[str] = [active_zone_id] if active_zone_id else []

    pending_zones: list[dict] = [
        s.zone_request
        for s in zone_sessions.values()
        if s.status == "unstarted" and s.zone_request is not None
    ]

    return {
        "current_zone": current_zone,
        "active_zone_ids": active_zone_ids,
        "pending_zones": pending_zones,
    }


# ══════════════════════════════════════════════════════════════════════════════
# Step 2 — Branch handlers (one per query_relation)
# ══════════════════════════════════════════════════════════════════════════════


def _handle_user_override(
    interaction: InteractionState,
    world_model: WorldModel,
    turn_count: int,
) -> tuple[dict, dict]:
    """Apply the held-back request delta and clear the pending pushback."""
    if interaction.pending_pushback is None:
        logger.warning(
            "user_override received but no pending_pushback is set "
            "— treating as continuation"
        )
        return ({}, {})

    pushback = interaction.pending_pushback
    delta = pushback.original_zone_request_delta
    active_zone_id = interaction.active_zone_id

    if not active_zone_id or active_zone_id not in (world_model.zone_sessions or {}):
        logger.warning(
            "user_override: no active zone to apply delta to (active_zone_id=%s)",
            active_zone_id,
        )
        return ({"pending_pushback": None}, {})

    current = world_model.zone_sessions[active_zone_id]
    existing_request = current.zone_request or {}
    merged_request = (
        _deep_merge_zone_request(existing_request, delta) if delta else existing_request
    )

    updated_session = ZoneSession(
        zone_id=current.zone_id,
        user_label=current.user_label,
        status=current.status,
        zone_request=merged_request,
        image_index=current.image_index,
        current_recommendation=current.current_recommendation,
        recommendation_history=current.recommendation_history,
        turn_activated=current.turn_activated,
    )

    compliance_note = pushback.compliance_note  # None for DESIGN_CONCERN

    interaction_updates = {
        "pending_pushback": None,
        "clarification_question": compliance_note,
    }
    world_model_updates = {
        "zone_sessions": {active_zone_id: updated_session},
        "current_extraction": merged_request,
    }
    return (interaction_updates, world_model_updates)


def _handle_new_context(
    interaction: InteractionState,
    world_model: WorldModel,
    raw_result_dict: dict | None,
    turn_count: int,
) -> tuple[dict, dict]:
    """Full workspace wipe and rebuild from fresh extraction."""
    # 1. Save prior workspace to extraction_history BEFORE wiping (V2 groundwork)
    snapshot = {
        "zone_sessions": {
            zid: s.model_dump()
            for zid, s in (world_model.zone_sessions or {}).items()
        },
        "active_zone_id": interaction.active_zone_id,
        "wiped_at_turn": turn_count,
    }
    extraction_history_update = {str(turn_count): snapshot}

    # 2. Parse fresh extraction
    parsed = _parse_extraction_result(raw_result_dict)

    new_sessions: dict[str, ZoneSession] = {}
    zone_image_hashes_update: dict = {}

    # 3. Build zone sessions from extracted zones
    if parsed and parsed.zones:
        for zr in parsed.zones:
            new_sessions[zr.zone_id] = _create_zone_session(
                zr, turn_count, status="unstarted"
            )
            # Link images via linked_image_index
            if zr.linked_image_index is not None and world_model.images:
                image_schema = world_model.images.get(zr.linked_image_index)
                if image_schema and image_schema.original_image.image_hash:
                    zone_image_hashes_update[zr.zone_id] = (
                        image_schema.original_image.image_hash
                    )

    # 4. Accumulate global constraints
    constraints_update = _accumulate_global_constraints(
        parsed, world_model.constraints
    )

    # 5. Zone count decision
    if len(new_sessions) == 1:
        only_id = next(iter(new_sessions))
        only_session = new_sessions[only_id]
        new_sessions[only_id] = ZoneSession(
            zone_id=only_session.zone_id,
            user_label=only_session.user_label,
            status="active",
            zone_request=only_session.zone_request,
            image_index=only_session.image_index,
            turn_activated=turn_count,
        )
        active_zone_id: Optional[str] = only_id
        current_extraction = new_sessions[only_id].zone_request
        clarification_needed = False
        clarification_question = None
    elif len(new_sessions) > 1:
        active_zone_id = None
        current_extraction = None
        clarification_needed = True
        clarification_question = "zone_selection"
    else:
        active_zone_id = None
        current_extraction = None
        clarification_needed = True
        clarification_question = "need_more_info"

    interaction_updates = {
        "active_zone_id": active_zone_id,
        "clarification_needed": clarification_needed,
        "clarification_question": clarification_question,
        "pending_pushback": None,
    }
    world_model_updates = {
        "zone_sessions": new_sessions,
        # current_extraction is explicitly included even when None — this is an
        # intentional clear of the prior zone's extraction context.
        # The merge_node build return handles None passthrough for this field.
        "current_extraction": current_extraction,
        "extraction_history": extraction_history_update,
        "zone_image_hashes": zone_image_hashes_update,
        "constraints": constraints_update,
    }
    return (interaction_updates, world_model_updates)


def _handle_zone_transition(
    interaction: InteractionState,
    world_model: WorldModel,
    turn_extraction: TurnExtraction,
    turn_count: int,
) -> tuple[dict, dict]:
    """Activate target zone, mark current zone complete."""
    target_zone_id = turn_extraction.target_zone_id
    if not target_zone_id:
        logger.warning(
            "zone_transition received with no target_zone_id — falling back to continuation"
        )
        return ({}, {})

    active_zone_id = interaction.active_zone_id
    sessions_update: dict[str, ZoneSession] = {}
    clarification_question = None

    # Mark current active zone as complete
    if active_zone_id and active_zone_id in (world_model.zone_sessions or {}):
        current = world_model.zone_sessions[active_zone_id]
        sessions_update[active_zone_id] = ZoneSession(
            zone_id=current.zone_id,
            user_label=current.user_label,
            status="complete",
            zone_request=current.zone_request,
            image_index=current.image_index,
            current_recommendation=current.current_recommendation,
            recommendation_history=current.recommendation_history,
            turn_activated=current.turn_activated,
        )

    if target_zone_id in (world_model.zone_sessions or {}):
        # TARGET EXISTS — use stored zone data
        target = world_model.zone_sessions[target_zone_id]
        prior_status = target.status

        if prior_status in ("complete", "has_recommendation", "dismissed"):
            clarification_question = "zone_reactivated"
            logger.info(
                "Reactivating zone '%s' from status '%s'", target_zone_id, prior_status
            )

        current_extraction = target.zone_request

        # Combined intent — apply extraction delta for target zone if present
        parsed = _parse_extraction_result(turn_extraction.raw_result)
        merged_zone_request = target.zone_request
        if parsed and parsed.zones:
            target_zr = next(
                (zr for zr in parsed.zones if zr.zone_id == target_zone_id), None
            )
            if target_zr:
                delta_dict = target_zr.model_dump(mode="json")
                existing_req = target.zone_request or {}
                merged_zone_request = _deep_merge_zone_request(existing_req, delta_dict)
                current_extraction = merged_zone_request

        sessions_update[target_zone_id] = ZoneSession(
            zone_id=target.zone_id,
            user_label=target.user_label,
            status="active",
            zone_request=merged_zone_request,
            image_index=target.image_index,
            current_recommendation=target.current_recommendation,
            recommendation_history=target.recommendation_history,
            turn_activated=target.turn_activated or turn_count,
        )
    else:
        # TARGET IS NEW — use extraction result to populate zone_request
        parsed = _parse_extraction_result(turn_extraction.raw_result)
        target_zr: Optional[ZoneRequest] = None
        if parsed and parsed.zones:
            target_zr = next(
                (zr for zr in parsed.zones if zr.zone_id == target_zone_id), None
            )

        sessions_update[target_zone_id] = ZoneSession(
            zone_id=target_zone_id,
            user_label=target_zr.user_label if target_zr else target_zone_id,
            status="active",
            zone_request=target_zr.model_dump(mode="json") if target_zr else None,
            image_index=target_zr.linked_image_index if target_zr else None,
            turn_activated=turn_count,
        )
        current_extraction = sessions_update[target_zone_id].zone_request

    interaction_updates = {
        "active_zone_id": target_zone_id,
        "clarification_question": clarification_question,
        "clarification_needed": False,
    }
    world_model_updates = {
        "zone_sessions": sessions_update,
        "current_extraction": current_extraction,
    }
    return (interaction_updates, world_model_updates)


def _handle_new_recommendation(
    interaction: InteractionState,
    world_model: WorldModel,
) -> tuple[dict, dict]:
    """
    Manually rotate current recommendation to history and clear the slot.

    NOTE: This CANNOT be deferred to full_recommendation_tool because the
    supervisor reads current_recommendation=None as the unambiguous signal
    to generate a fresh recommendation. Leaving it set causes the supervisor
    to potentially discuss the existing recommendation instead of regenerating.
    """
    active_zone_id = interaction.active_zone_id
    if not active_zone_id:
        logger.warning(
            "new_recommendation with no active_zone_id — falling back to continuation"
        )
        return ({}, {})

    if active_zone_id not in (world_model.zone_sessions or {}):
        logger.warning(
            "new_recommendation: active_zone_id '%s' not in zone_sessions "
            "— falling back to continuation",
            active_zone_id,
        )
        return ({}, {})

    session = world_model.zone_sessions[active_zone_id]

    # Manual rotation — _merge_zone_session cannot achieve "rotate + set to None" atomically
    new_history = list(session.recommendation_history)
    if session.current_recommendation is not None:
        new_history.append(session.current_recommendation)

    updated_session = ZoneSession(
        zone_id=session.zone_id,
        user_label=session.user_label,
        status=session.status,
        zone_request=session.zone_request,       # UNCHANGED — same inputs for new rec
        image_index=session.image_index,
        current_recommendation=None,             # cleared — supervisor must generate fresh
        recommendation_history=new_history,      # manually rotated
        turn_activated=session.turn_activated,
    )

    return (
        {},
        {"zone_sessions": {active_zone_id: updated_session}},
    )
    # current_extraction UNCHANGED — same zone_request drives the new recommendation


def _handle_refinement(
    interaction: InteractionState,
    world_model: WorldModel,
    raw_result_dict: dict | None,
    turn_count: int,
) -> tuple[dict, dict]:
    """Merge extraction delta into the active zone's zone_request."""
    active_zone_id = interaction.active_zone_id
    if not active_zone_id:
        return ({}, {})

    parsed = _parse_extraction_result(raw_result_dict)
    if not parsed or not parsed.zones:
        return ({}, {})

    # Find ZoneRequest for active zone; fallback to first zone
    target_zr = next(
        (zr for zr in parsed.zones if zr.zone_id == active_zone_id),
        parsed.zones[0],
    )

    if active_zone_id not in (world_model.zone_sessions or {}):
        logger.warning(
            "refinement: active_zone_id '%s' not in zone_sessions", active_zone_id
        )
        return ({}, {})

    session = world_model.zone_sessions[active_zone_id]
    existing_request = session.zone_request or {}
    delta_dict = target_zr.model_dump(mode="json")
    merged_request = _deep_merge_zone_request(existing_request, delta_dict)

    updated_session = ZoneSession(
        zone_id=session.zone_id,
        user_label=session.user_label,
        status=session.status,
        zone_request=merged_request,
        image_index=session.image_index,
        current_recommendation=session.current_recommendation,
        recommendation_history=session.recommendation_history,
        turn_activated=session.turn_activated,
    )

    constraints_update = _accumulate_global_constraints(
        parsed, world_model.constraints
    )

    return (
        {},
        {
            "zone_sessions": {active_zone_id: updated_session},
            "current_extraction": merged_request,
            "constraints": constraints_update,
        },
    )


def _handle_continuation(
    interaction: InteractionState,
    world_model: WorldModel,
) -> tuple[dict, dict]:
    """
    No zone_session or extraction changes.
    pending_pushback clearing is handled centrally in merge_node.
    """
    return ({}, {})


# ══════════════════════════════════════════════════════════════════════════════
# Step 3 — Cross-cutting functions
# ══════════════════════════════════════════════════════════════════════════════


def _handle_image(
    interaction: InteractionState,
    world_model: WorldModel,
    turn_extraction: TurnExtraction,
    sessions_update: dict,
    zone_image_hashes_update: dict,
) -> tuple[dict, dict]:
    """
    Link incoming image to the active zone and update hashes.

    Returns (updated_sessions_update, updated_zone_image_hashes_update).
    Does NOT mutate the passed dicts — returns new copies.
    """
    if not turn_extraction.new_image_detected:
        return (sessions_update, zone_image_hashes_update)

    active_zone_id = interaction.active_zone_id
    if not active_zone_id:
        # Case B: no active zone; Turn 1 multi-zone images already linked
        # by new_context branch via linked_image_index
        return (sessions_update, zone_image_hashes_update)

    current_image_hash = turn_extraction.current_image_hash
    active_zone_image_changed = turn_extraction.active_zone_image_changed

    # Case C — same image re-uploaded
    if active_zone_image_changed is False:
        updated_hashes = {**zone_image_hashes_update, active_zone_id: current_image_hash}
        logger.info(
            "Same image re-uploaded for zone '%s' — no re-analysis needed",
            active_zone_id,
        )
        return (sessions_update, updated_hashes)

    # Case A/D — new or different image (active_zone_image_changed is True or None)
    if not current_image_hash:
        logger.warning(
            "new_image_detected=True but current_image_hash is empty for zone '%s'",
            active_zone_id,
        )
        return (sessions_update, zone_image_hashes_update)

    image_index = _find_image_index(current_image_hash, world_model.images or {})
    if image_index is None:
        return (sessions_update, zone_image_hashes_update)

    # Find base session — prefer already-updated session from branch handler
    base_session = sessions_update.get(active_zone_id) or (world_model.zone_sessions or {}).get(
        active_zone_id
    )
    if base_session is None:
        logger.warning(
            "No session found for active zone '%s' during image handling", active_zone_id
        )
        return (sessions_update, zone_image_hashes_update)

    updated_session = ZoneSession(
        zone_id=base_session.zone_id,
        user_label=base_session.user_label,
        status=base_session.status,
        zone_request=base_session.zone_request,
        image_index=image_index,
        current_recommendation=base_session.current_recommendation,
        recommendation_history=base_session.recommendation_history,
        turn_activated=base_session.turn_activated,
    )

    updated_sessions = {**sessions_update, active_zone_id: updated_session}
    updated_hashes = {**zone_image_hashes_update, active_zone_id: current_image_hash}
    return (updated_sessions, updated_hashes)


def _detect_new_zones(
    parsed: MultiZoneExtractionResult | None,
    zone_sessions: dict,
    turn_count: int,
) -> dict:
    """
    Return {zone_id: ZoneSession} for zones in parsed.zones NOT already in zone_sessions.
    Caller merges this into sessions_update.
    """
    if not parsed or not parsed.zones:
        return {}

    result = {}
    for zr in parsed.zones:
        if zr.zone_id not in zone_sessions:
            result[zr.zone_id] = _create_zone_session(zr, turn_count, status="unstarted")
    return result


def _accumulate_global_constraints(
    parsed: MultiZoneExtractionResult | None,
    existing_constraints: dict,
) -> dict:
    """
    Recursively merge global_constraints from parsed extraction into existing_constraints.

    Uses _deep_merge_zone_request for nested merge — a flat merge would overwrite
    entire nested sub-dicts (safety, maintenance_lifestyle, etc.) and lose prior fields.

    Returns the merged constraints dict, or {} if no global_constraints in parsed.
    """
    if not parsed or not parsed.global_constraints:
        return {}

    delta = {
        k: v
        for k, v in parsed.global_constraints.model_dump(mode="json").items()
        if v is not None
    }
    if not delta:
        return {}

    return _deep_merge_zone_request(existing_constraints, delta)


# ══════════════════════════════════════════════════════════════════════════════
# Step 4 — Main merge_node function
# ══════════════════════════════════════════════════════════════════════════════


def merge_node(state: SupervisorState, config: RunnableConfig) -> dict:
    """
    Decision center of the FloraMind supervisor graph.

    Branches on query_relation, then applies cross-cutting concerns (new zone
    detection, image handling, zone selection check, InteractionState sync).

    Never crashes — all exceptions produce safe fallbacks.
    Returns partial state updates for interaction, world_model, and metadata.
    """
    interaction: InteractionState = state["interaction"]
    world_model: WorldModel = state["world_model"]
    turn_extraction: TurnExtraction = state.get("turn_extraction") or TurnExtraction()

    try:
        event_emitter = config.get("configurable", {})["__pregel_runtime"].context.event_emitter
    except (AttributeError, KeyError, TypeError):
        event_emitter = None

    # ── STEP 1: Validate inputs ───────────────────────────────────────────────

    raw_result_dict = turn_extraction.raw_result
    query_relation: str = turn_extraction.query_relation or "continuation"

    if query_relation not in VALID_QUERY_RELATIONS:
        logger.warning(
            "Invalid query_relation '%s' — falling back to continuation", query_relation
        )
        query_relation = "continuation"

    # E5: active_zone_id consistency check
    active_zone_id = interaction.active_zone_id
    if active_zone_id and active_zone_id not in (world_model.zone_sessions or {}):
        logger.error(
            "active_zone_id '%s' not in zone_sessions — clearing to prevent corruption",
            active_zone_id,
        )
        interaction = interaction.model_copy(update={"active_zone_id": None})

    # ── STEP 2: Branch on query_relation ─────────────────────────────────────

    try:
        if query_relation == "user_override":
            interaction_updates, world_model_updates = _handle_user_override(
                interaction, world_model, interaction.turn_count
            )
        elif query_relation == "new_context":
            interaction_updates, world_model_updates = _handle_new_context(
                interaction, world_model, raw_result_dict, interaction.turn_count
            )
        elif query_relation == "zone_transition":
            interaction_updates, world_model_updates = _handle_zone_transition(
                interaction, world_model, turn_extraction, interaction.turn_count
            )
        elif query_relation == "new_recommendation":
            interaction_updates, world_model_updates = _handle_new_recommendation(
                interaction, world_model
            )
        elif query_relation == "refinement":
            interaction_updates, world_model_updates = _handle_refinement(
                interaction, world_model, raw_result_dict, interaction.turn_count
            )
        elif query_relation == "context_switch_back":
            # V1 stub: context_switch_back is reserved.
            # target_zone_id will be None so zone_transition falls back to continuation.
            # V2: restore from extraction_history[turn_extraction.switch_back_to_turn]
            logger.warning(
                "context_switch_back received — treating as zone_transition in V1 "
                "(will fall back to continuation as target_zone_id is None)"
            )
            interaction_updates, world_model_updates = _handle_zone_transition(
                interaction, world_model, turn_extraction, interaction.turn_count
            )
        else:
            # continuation + any unrecognised value
            interaction_updates, world_model_updates = _handle_continuation(
                interaction, world_model
            )
    except Exception:
        logger.exception(
            "Unhandled error in merge_node branch '%s' — falling back to empty updates",
            query_relation,
        )
        interaction_updates, world_model_updates = {}, {}

    # ── STEP 2 Events ─────────────────────────────────────────────────────────
    if event_emitter:
        event_emitter.emit(
            MergeIntentResolvedEvent(
                query_relation=query_relation,
                active_zone_id=interaction.active_zone_id or "",
            ),
            source_node=AGENT_NAME,
        )
        if query_relation == "zone_transition":
            target_zone_id = turn_extraction.target_zone_id or ""
            event_emitter.emit(
                MergeZoneTransitionEvent(
                    from_zone_id=interaction.active_zone_id or "",
                    to_zone_id=target_zone_id,
                ),
                source_node=AGENT_NAME,
            )
        elif query_relation == "new_context":
            previous_count = len(world_model.zone_sessions or {})
            event_emitter.emit(
                MergeWorkspaceClearedEvent(previous_zone_count=previous_count),
                source_node=AGENT_NAME,
            )
        elif query_relation == "refinement":
            changed_keys = list(world_model_updates.get("zone_sessions", {}).keys())
            event_emitter.emit(
                MergeRefinementAppliedEvent(
                    zone_id=interaction.active_zone_id or "",
                    fields_changed=changed_keys,
                ),
                source_node=AGENT_NAME,
            )

    # ── STEP 2.5: Clear abandoned pending_pushback ────────────────────────────
    # Any branch except user_override and new_context while pending_pushback is set
    # means the user moved on — the pushback is abandoned.
    # user_override clears it explicitly (with compliance_note handling).
    # new_context clears it explicitly (full workspace wipe).
    if (
        query_relation not in ("user_override", "new_context")
        and interaction.pending_pushback is not None
    ):
        interaction_updates["pending_pushback"] = None

    # ── STEP 3a: New zone detection ───────────────────────────────────────────
    # Skip for new_context (creates all zones explicitly) and zone_transition
    # (stored zone data used; new zone creation is inside the handler).
    sessions_update: dict = world_model_updates.get("zone_sessions", {})

    if query_relation not in ("new_context", "zone_transition"):
        parsed = _parse_extraction_result(raw_result_dict)
        # Check against BOTH existing sessions AND sessions created this turn
        all_sessions_so_far = {**(world_model.zone_sessions or {}), **sessions_update}
        new_zones = _detect_new_zones(parsed, all_sessions_so_far, interaction.turn_count)
        sessions_update = {**sessions_update, **new_zones}

    # ── STEP 3b: Image handling ───────────────────────────────────────────────
    zone_image_hashes_update: dict = world_model_updates.get("zone_image_hashes", {})

    # Use effective active_zone_id AFTER branch updates (e.g. after zone_transition
    # activated a new zone, image must link to the new active zone)
    effective_active_zone_id = interaction_updates.get(
        "active_zone_id", interaction.active_zone_id
    )
    effective_interaction = interaction.model_copy(
        update={"active_zone_id": effective_active_zone_id}
    )
    sessions_update, zone_image_hashes_update = _handle_image(
        effective_interaction,
        world_model,
        turn_extraction,
        sessions_update,
        zone_image_hashes_update,
    )

    # ── STEP 3c: Zone selection check ─────────────────────────────────────────
    final_active_zone_id = interaction_updates.get(
        "active_zone_id", interaction.active_zone_id
    )
    all_sessions_final = {**(world_model.zone_sessions or {}), **sessions_update}

    if final_active_zone_id is None:
        unstarted = [
            zid for zid, s in all_sessions_final.items() if s.status == "unstarted"
        ]
        if unstarted:
            if "clarification_needed" not in interaction_updates:
                interaction_updates["clarification_needed"] = True
                interaction_updates["clarification_question"] = "zone_selection"
        elif not all_sessions_final:
            logger.error(
                "merge_node: no active_zone_id and no zone_sessions after all processing "
                "— state is inconsistent"
            )

    # ── STEP 4: InteractionState sync ─────────────────────────────────────────
    # Always runs last — current_zone, active_zone_ids, pending_zones must reflect
    # the FINAL state of zone_sessions after all steps above.
    sync = _sync_interaction_helpers(all_sessions_final, final_active_zone_id)
    interaction_updates.update(sync)

    # ── Build return ──────────────────────────────────────────────────────────

    # Consolidate zone_sessions and zone_image_hashes from branch + cross-cutting.
    # Explicit merge (not falsy check) — empty dict {} is a valid value.
    branch_sessions = world_model_updates.get("zone_sessions", {})
    world_model_updates["zone_sessions"] = {**branch_sessions, **sessions_update}

    branch_hashes = world_model_updates.get("zone_image_hashes", {})
    world_model_updates["zone_image_hashes"] = {**branch_hashes, **zone_image_hashes_update}

    # Build InteractionState — model_copy preserves all fields merge_node does not own
    # (turn_count, intent, etc.)
    updated_interaction = interaction.model_copy(update=interaction_updates)

    # Build WorldModel — use `is not None` so empty dicts and False are passed through
    # to the merge_world_model reducer correctly. None means "don't update this field".
    #
    # EXCEPTION: current_extraction must always be passed through even when None,
    # because None is an intentional clear signal on new_context turns (multi-zone
    # or empty extraction). Without this, the reducer never sees the clear and the
    # prior zone's extraction context persists into the new workspace.
    wm_kwargs = {k: v for k, v in world_model_updates.items() if v is not None}
    if "current_extraction" in world_model_updates:
        wm_kwargs["current_extraction"] = world_model_updates["current_extraction"]

    updated_world_model = WorldModel(**wm_kwargs) if wm_kwargs else WorldModel()

    return {
        "interaction": updated_interaction,
        "world_model": updated_world_model,
        "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
    }



if __name__ == "__main__":
    pass