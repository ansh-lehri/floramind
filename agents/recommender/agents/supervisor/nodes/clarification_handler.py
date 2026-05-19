"""
clarification_handler — FloraMind Supervisor clarification processor.

Processes turns where clarification_needed == True. Primarily handles zone
selection (user clicked a zone card) but also handles need_more_info responses.

Pure Python. No LLM. No external calls. Never crashes.
After this node, graph proceeds to image_analysis_node → supervisor_node.
"""

import json
import logging

from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SupervisorState,
    WorldModel,
    ZoneSession,
)

logger = logging.getLogger(__name__)

AGENT_NAME = "clarification_handler"


def _parse_zone_id_from_message(
    content: str,
    known_zone_ids: set[str],
) -> str | None:
    """
    Parse the selected zone_id from a zone selection message.

    Tries three formats in order:
      1. "zone_selected:living_room_1"     (primary format)
      2. {"type": "zone_selected", "zone_id": "living_room_1"}  (JSON)
      3. bare zone_id matching a known zone (fallback)

    Returns zone_id string or None if parsing fails.
    """
    content = content.strip()

    # Format 1 — prefix string
    if content.startswith("zone_selected:"):
        zone_id = content.removeprefix("zone_selected:").strip()
        return zone_id if zone_id else None

    # Format 2 — JSON object
    try:
        data = json.loads(content)
        if isinstance(data, dict) and data.get("type") == "zone_selected":
            zone_id = data.get("zone_id", "").strip()
            return zone_id if zone_id else None
    except (json.JSONDecodeError, ValueError):
        pass

    # Format 3 — bare zone_id
    if content in known_zone_ids:
        return content

    return None


def _activate_zone(
    session: ZoneSession,
    zone_id: str,
    turn_count: int,
) -> ZoneSession:
    """
    Build an activated copy of a ZoneSession.

    Sets status to "active". Sets turn_activated if this is the first
    activation (turn_activated is None). Preserves all other fields.
    """
    return ZoneSession(
        zone_id=session.zone_id,
        user_label=session.user_label,
        status="active",
        zone_request=session.zone_request,
        image_index=session.image_index,
        current_recommendation=session.current_recommendation,
        recommendation_history=session.recommendation_history,
        turn_activated=session.turn_activated if session.turn_activated is not None else turn_count,
    )


def _build_pending_zones(
    zone_sessions: dict,
    activated_zone_id: str,
) -> list[dict]:
    """
    Build the pending_zones list — all unstarted zone_requests excluding
    the zone just activated.
    """
    return [
        s.zone_request
        for zid, s in zone_sessions.items()
        if zid != activated_zone_id
        and s.status == "unstarted"
        and s.zone_request is not None
    ]


def _handle_need_more_info(
    interaction: InteractionState,
    world_model: WorldModel,
) -> dict:
    """
    Handle need_more_info and fallback cases.

    Clears clarification state. Makes no zone_session changes.
    Supervisor node will read the user's message and respond appropriately.
    """
    updated_interaction = interaction.model_copy(update={
        "clarification_needed": False,
        "clarification_question": None,
    })

    return {
        "interaction": updated_interaction,
        "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
    }


def clarification_handler(
    state: SupervisorState,
    config: RunnableConfig,
) -> dict:
    """
    Process a clarification response turn.

    Branches on clarification_question to handle zone selection,
    need_more_info, or unknown clarification types.

    Never crashes — all errors produce safe fallbacks.
    Returns partial state updates for interaction, world_model, and metadata.
    """
    interaction: InteractionState = state["interaction"]
    world_model: WorldModel = state["world_model"]
    messages: list = state["messages"]

    clarification_question = interaction.clarification_question
    turn_count = interaction.turn_count

    # ── CASE 1: Zone selection ────────────────────────────────────────────────

    if clarification_question == "zone_selection":

        # Guard: need messages and zone_sessions
        if not messages:
            logger.warning(
                "clarification_handler: zone_selection but messages list is empty "
                "— falling back to need_more_info"
            )
            return _handle_need_more_info(interaction, world_model)

        zone_sessions = world_model.zone_sessions or {}
        if not zone_sessions:
            logger.error(
                "clarification_handler: zone_selection but zone_sessions is empty "
                "— state inconsistency, falling back to need_more_info"
            )
            return _handle_need_more_info(interaction, world_model)

        # Parse zone_id from message
        message_content: str = messages[-1].content or ""
        known_zone_ids = set(zone_sessions.keys())

        zone_id = _parse_zone_id_from_message(message_content, known_zone_ids)

        if zone_id is None:
            logger.warning(
                "clarification_handler: could not parse zone_id from message '%s' "
                "(known zones: %s) — falling back to need_more_info",
                message_content[:100],
                list(known_zone_ids),
            )
            return _handle_need_more_info(interaction, world_model)

        if zone_id not in zone_sessions:
            logger.error(
                "clarification_handler: parsed zone_id '%s' not in zone_sessions "
                "(known zones: %s) — falling back to need_more_info",
                zone_id,
                list(known_zone_ids),
            )
            return _handle_need_more_info(interaction, world_model)

        # Activate the zone
        session = zone_sessions[zone_id]
        prior_status = session.status

        if prior_status == "active":
            logger.info(
                "clarification_handler: zone '%s' was already active — re-activating",
                zone_id,
            )

        activated_session = _activate_zone(session, zone_id, turn_count)

        # Detect revisit — supervisor needs to acknowledge it
        is_revisit = prior_status in ("complete", "has_recommendation", "dismissed")
        new_clarification_question = "zone_reactivated" if is_revisit else None

        if is_revisit:
            logger.info(
                "clarification_handler: reactivating zone '%s' from status '%s'",
                zone_id,
                prior_status,
            )

        # Build pending zones (excluding the just-activated one)
        pending_zones = _build_pending_zones(zone_sessions, zone_id)

        # Build updated InteractionState
        updated_interaction = interaction.model_copy(update={
            "active_zone_id": zone_id,
            "clarification_needed": False,
            "clarification_question": new_clarification_question,
            "current_zone": activated_session.zone_request,
            "active_zone_ids": [zone_id],
            "pending_zones": pending_zones,
        })

        return {
            "interaction": updated_interaction,
            "world_model": WorldModel(
                zone_sessions={zone_id: activated_session},
                current_extraction=activated_session.zone_request,
            ),
            "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
        }

    # ── CASE 2: Need more info ────────────────────────────────────────────────

    if clarification_question == "need_more_info":
        return _handle_need_more_info(interaction, world_model)

    # ── CASE 3: Unknown / fallback ────────────────────────────────────────────

    logger.warning(
        "clarification_handler: unexpected clarification_question '%s' "
        "— clearing clarification_needed and proceeding",
        clarification_question,
    )
    return _handle_need_more_info(interaction, world_model)
