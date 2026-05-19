"""Dummy AI pipeline for FloraMind Sub-Phase 1.

Replaces the real LangGraph supervisor when AI_MOCK_MODE=True.
Emits streaming events in the correct format and returns a result dict
compatible with what the real supervisor will return in Sub-Phase 2.
"""

import asyncio
import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.ai.state import SupervisorState
from app.services.stream_manager import StreamingCallback


MOCK_PLANTS = [
    {
        "plant_id": "mock-plant-001",
        "common_name": "Snake Plant",
        "scientific_name": "Sansevieria trifasciata",
        "care_level": "easy",
        "light_needs": "low",
        "confidence": 0.95,
        "reasoning": "Thrives in low light and requires minimal watering. Excellent for beginners.",
        "rank_position": 1,
        "placement_zone": "corner",
        "placement_details": {"notes": "Ideal for dark corners — tolerates neglect."},
    },
    {
        "plant_id": "mock-plant-002",
        "common_name": "Pothos",
        "scientific_name": "Epipremnum aureum",
        "care_level": "easy",
        "light_needs": "low",
        "confidence": 0.92,
        "reasoning": "Extremely adaptable trailing plant. Great for shelves and hanging baskets.",
        "rank_position": 2,
        "placement_zone": "shelf",
        "placement_details": {"notes": "Let it trail down from a high shelf."},
    },
    {
        "plant_id": "mock-plant-003",
        "common_name": "ZZ Plant",
        "scientific_name": "Zamioculcas zamiifolia",
        "care_level": "easy",
        "light_needs": "low",
        "confidence": 0.89,
        "reasoning": "Nearly indestructible. Thrives on neglect and tolerates drought.",
        "rank_position": 3,
        "placement_zone": "window_side",
        "placement_details": {"notes": "Works well near a window but doesn't need direct sun."},
    },
]


async def run_dummy_pipeline(
    state: "SupervisorState",
    callback: StreamingCallback,
) -> dict:
    """
    Dummy AI pipeline. Emits streaming events and returns a structured result.

    Accepts a full SupervisorState (same interface the real supervisor will have).
    Uses turn_signals to vary behaviour (e.g. image analysis stage only when
    has_new_image=True).

    Returns a dict with:
        content: str                 — full response text
        intent: str                  — classified intent
        recommendations: list[dict]  — plant recommendations
        world_model_updates: dict    — fields to merge into WorldModel
    """
    has_image = state.turn_signals.has_new_image
    is_followup = state.turn_signals.has_existing_session
    references_prior = state.turn_signals.references_prior_result

    # ── Thinking phase ───────────────────────────────────────────────────────
    await callback.emit_thinking("understanding", "Understanding your request...")
    await asyncio.sleep(0.4)

    if has_image:
        await callback.emit_thinking("analysing_image", "Analysing your room image...")
        await asyncio.sleep(0.6)

    if is_followup and references_prior:
        await callback.emit_thinking(
            "recalling_context",
            "Recalling your previous recommendations..."
        )
        await asyncio.sleep(0.3)

    # ── Tool calls ───────────────────────────────────────────────────────────
    await callback.emit_tool_call(
        "search_plants",
        {"query": state.current_message[:80], "limit": 3}
    )
    await asyncio.sleep(0.4)
    await callback.emit_tool_result(
        "search_plants",
        {
            "count": len(MOCK_PLANTS),
            "plants": [p["common_name"] for p in MOCK_PLANTS],
        }
    )

    if has_image:
        await callback.emit_tool_call("analyse_image", {"image_count": len(state.current_attachments)})
        await asyncio.sleep(0.5)
        await callback.emit_tool_result(
            "analyse_image",
            {
                "light_level": "medium",
                "space_type": "living_room",
                "detected_areas": ["corner", "window_side", "shelf"],
            }
        )

    # ── Response generation ──────────────────────────────────────────────────
    await callback.emit_thinking("generating_response", "Preparing your recommendations...")
    await asyncio.sleep(0.3)

    response_text = _build_response_text(
        content=state.current_message,
        has_image=has_image,
        is_followup=is_followup,
    )

    # Stream tokens word by word
    words = response_text.split(" ")
    for i, word in enumerate(words):
        token = word + (" " if i < len(words) - 1 else "")
        await callback.emit_token(token, index=i)
        await asyncio.sleep(random.uniform(0.03, 0.08))

    # ── Determine intent ─────────────────────────────────────────────────────
    intent = "recommend_place" if has_image else ("qa" if is_followup else "recommend")

    # ── Build world_model_updates ────────────────────────────────────────────
    # NOTE: current_extraction and extraction_history are intentionally absent.
    # These fields are managed exclusively by the Sub-Phase 2 LangGraph supervisor.
    # The dummy pipeline leaves them null/empty — this is correct for Sub-Phase 1.
    world_model_updates = {
        "current_recommendation": {
            "plants": MOCK_PLANTS,
            "rendered_image_url": None,  # Sub-Phase 2 will populate this
        },
        "entities": {p["common_name"]: True for p in MOCK_PLANTS},
    }

    return {
        "content": response_text,
        "intent": intent,
        "recommendations": MOCK_PLANTS,
        "world_model_updates": world_model_updates,
        "engines_used": ["dummy_pipeline"],
    }


def _build_response_text(content: str, has_image: bool, is_followup: bool) -> str:
    content_lower = content.lower()

    if is_followup:
        intro = "Building on what we discussed, here are some further thoughts on your plant selection."
    elif "low light" in content_lower or "dark" in content_lower:
        intro = "Great news — there are wonderful plants that thrive in low light conditions."
    elif "pet" in content_lower or "cat" in content_lower or "dog" in content_lower:
        intro = "For pet-friendly options, here are some safe and beautiful choices."
    elif "easy" in content_lower or "beginner" in content_lower:
        intro = "For low-maintenance plants that are hard to kill, these are my top picks."
    else:
        intro = "Based on your space and preferences, here are my top plant recommendations."

    plant_lines = "\n".join([
        f"{p['rank_position']}. {p['common_name']} ({p['scientific_name']}) — "
        f"{p['care_level']} care, {p['light_needs']} light. {p['reasoning']}"
        for p in MOCK_PLANTS
    ])

    placement_note = (
        "\n\nBased on the image you shared, the Snake Plant would look great in the corner, "
        "the Pothos can trail beautifully from a high shelf, and the ZZ Plant suits the window-side area."
        if has_image else ""
    )

    return (
        f"{intro}\n\n{plant_lines}{placement_note}\n\n"
        "Would you like more detail on any of these, or shall I suggest placement options?"
    )
