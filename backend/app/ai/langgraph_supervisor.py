"""LangGraph supervisor entrypoint and adapter for backend persistence."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage
from recommender.agents.supervisor.schema import RuntimeContext


async def run_langgraph_supervisor(state: dict, session_id: str) -> dict:
    """Invoke compiled supervisor graph and adapt its output to backend result shape."""
    from app.ai.intelligence_runtime import get_intelligence_runtime
    runtime = get_intelligence_runtime()
    context = RuntimeContext(
        lemma_model=runtime.lemma_model,
        replicate_client=runtime.replicate_client,
        mcp_client=runtime.mcp_client_ops,
        llm_registry=runtime.llm_registry,
        event_emitter=None,
    )
    result_state = await runtime.graph.ainvoke(
        state,
        config={"configurable": {"thread_id": session_id}},
        context=context,
    )
    return adapt_supervisor_output(result_state)


def adapt_supervisor_output(result_state: dict[str, Any]) -> dict[str, Any]:
    """Map recommender SupervisorState output into backend orchestrator result dict."""
    messages = result_state.get("messages", [])
    interaction = result_state.get("interaction")
    world_model = result_state.get("world_model")
    metadata = result_state.get("metadata")

    content = ""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            content = msg.content or ""
            break

    intent = getattr(interaction, "intent", None) if interaction else None
    recommendations = _extract_recommendations(world_model, interaction)

    world_model_updates: dict[str, Any] = {}
    if world_model is not None:
        world_model_updates = _to_dict(world_model)

    engines_used: list[str] = []
    if metadata is not None:
        tools_called = getattr(metadata, "tools_called", None)
        if isinstance(tools_called, list):
            engines_used = tools_called

    return {
        "content": content,
        "intent": intent,
        "recommendations": recommendations,
        "world_model_updates": world_model_updates,
        "engines_used": engines_used,
    }


def _extract_recommendations(world_model: Any, interaction: Any) -> list[dict[str, Any]]:
    if world_model is None:
        return []
    active_zone_id = getattr(interaction, "active_zone_id", None) if interaction else None
    zone_sessions = getattr(world_model, "zone_sessions", None) or {}
    current_rec = None
    if active_zone_id and active_zone_id in zone_sessions:
        current_rec = getattr(zone_sessions[active_zone_id], "current_recommendation", None)
    if current_rec is None:
        current_rec = getattr(world_model, "current_recommendation", None)
    if current_rec is None:
        return []
    plants = current_rec.get("plants", []) if isinstance(current_rec, dict) else []
    out = []
    for i, plant in enumerate(plants):
        if not isinstance(plant, dict):
            continue
        out.append(
            {
                "plant_id": plant.get("plant_id") or plant.get("id") or f"rec-{i}",
                "common_name": plant.get("common_name"),
                "confidence": plant.get("confidence"),
                "reasoning": plant.get("reasoning"),
                "placement_zone": active_zone_id or plant.get("placement_zone"),
                "placement_details": plant.get("placement_details"),
                "rank_position": i + 1,
            }
        )
    return out


def _to_dict(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return {k: _to_dict(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_dict(v) for v in value]
    return value

