"""
cleanup_node — FloraMind Supervisor turn boundary cleanup.

Runs after every supervisor ReAct loop completes (supervisor_node exits
with no tool calls). Resets ephemeral per-turn data so the next turn
starts clean while preserving all persistent conversation state.

Pure Python. No LLM. No external calls. Never crashes.
"""

import logging
from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SupervisorState,
    WorldModel,
)

logger = logging.getLogger(__name__)

AGENT_NAME = "cleanup_node"


def cleanup_node(state: SupervisorState, config: RunnableConfig) -> dict:
    """
    Reset ephemeral per-turn state and increment turn_count.

    What gets reset:
        turn_extraction               → None
        last_tool_agent_error         → None
        plant_candidates[zone_id]     → entry removed
        plant_placement[zone_id]      → entry removed
        interaction.turn_count        → incremented by 1

    What does NOT get reset (intentional — all persistent):
        placement_slots               cleared by image_analysis_node on new image
        inpainted_images              permanent rendered output
        zones_surface_objects_bbox    cleared by image_analysis_node on new image
        zone_sessions                 all zone data persists
        current_extraction            persists until new_context
        extraction_history            never cleared
        zone_image_hashes             persists
        images                        persists
        current_recommendation        persists
        result_history                persists
        entities                      accumulates
        constraints                   accumulates
    """
    try:
        interaction: InteractionState = state["interaction"]
        world_model: WorldModel = state["world_model"]
        active_zone_id = interaction.active_zone_id

        # ── Clear plant_candidates for active zone ────────────────────────
        # plant_candidates is keyed by zone_id — only remove active zone's entry.
        # Other zones' candidates (if any) are untouched.
        new_candidates = world_model.plant_candidates
        if active_zone_id and world_model.plant_candidates:
            if active_zone_id in world_model.plant_candidates:
                new_candidates = {
                    k: v
                    for k, v in world_model.plant_candidates.items()
                    if k != active_zone_id
                }
                logger.debug(
                    "cleanup_node: cleared plant_candidates for zone '%s'",
                    active_zone_id,
                )

        # ── Clear plant_placement for active zone ─────────────────────────
        new_placement = world_model.plant_placement
        if active_zone_id and world_model.plant_placement:
            if active_zone_id in world_model.plant_placement:
                new_placement = {
                    k: v
                    for k, v in world_model.plant_placement.items()
                    if k != active_zone_id
                }
                logger.debug(
                    "cleanup_node: cleared plant_placement for zone '%s'",
                    active_zone_id,
                )

        # ── Increment turn_count ──────────────────────────────────────────
        updated_interaction = interaction.model_copy(
            update={"turn_count": interaction.turn_count + 1}
        )

        # ── Build sparse WorldModel update ────────────────────────────────
        # Only include fields that actually changed — reducer handles the rest.
        wm_kwargs = {}
        if new_candidates is not world_model.plant_candidates:
            wm_kwargs["plant_candidates"] = new_candidates
        if new_placement is not world_model.plant_placement:
            wm_kwargs["plant_placement"] = new_placement

        updated_world_model = WorldModel(**wm_kwargs) if wm_kwargs else WorldModel()

        return {
            "turn_extraction": None,
            "last_tool_agent_error": None,
            "interaction": updated_interaction,
            "world_model": updated_world_model,
            "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
        }

    except Exception:
        logger.exception("cleanup_node: unexpected error — applying minimal cleanup")
        updated_interaction = state["interaction"].model_copy(
            update={"turn_count": state["interaction"].turn_count + 1}
        )
        return {
            "turn_extraction": None,
            "last_tool_agent_error": None,
            "interaction": updated_interaction,
            "world_model": WorldModel(),
            "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
        }
