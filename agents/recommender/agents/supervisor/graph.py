"""
graph.py — FloraMind supervisor graph definition.

Graph topology (single turn):
    START → route_node
      ├─ "clarification" → clarification_handler → merge_node
      └─ "normal" (fan-out) → extraction_node ─┐
                            → classification_node ┘ (fan-in) → merge_node
    merge_node → image_analysis_node → supervisor_node
    supervisor_node ↔ tool_node  (ReAct loop)
    supervisor_node → cleanup_node → END

Usage:
    graph = build_supervisor_graph()
    await graph.ainvoke(state, config={"configurable": {"thread_id": session_id}},
                        context=RuntimeContext(...))
"""

from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langgraph.types import Send

from recommender.agents.supervisor.state import SupervisorState
from recommender.agents.supervisor.schema import RuntimeContext

from recommender.agents.supervisor.nodes.route_node import route_node
from recommender.agents.supervisor.nodes.clarification_handler import clarification_handler
from recommender.agents.supervisor.nodes.extraction import user_query_schema_extraction
from recommender.agents.supervisor.nodes.conversation_classification import classify_conversation
from recommender.agents.supervisor.nodes.merge_node import merge_node
from recommender.agents.supervisor.nodes.image_analysis import image_analysis
from recommender.agents.supervisor.nodes.supervisor_node import (
    supervisor_node,
    should_continue,         # returns "tools" | "end"
    SUPERVISOR_TOOLS,
)
from recommender.agents.supervisor.nodes.cleanup_node import cleanup_node


# ── Routing functions ──────────────────────────────────────────────────────────

def _route_decision(state: SupervisorState):
    """
    Fan-out router from route_node.

    Returns "clarification_handler" string when user is answering a prior
    clarification question. Otherwise returns a list of Send objects to
    dispatch extraction_node and classification_node in parallel.
    """
    try:
        if state["interaction"].clarification_needed:
            return "clarification_handler"
    except (KeyError, AttributeError):
        pass
    return [Send("extraction_node", state), Send("classification_node", state)]


# ── Graph Builder ──────────────────────────────────────────────────────────────

def build_supervisor_graph():
    """
    Build and compile the FloraMind supervisor StateGraph.

    Call once at app startup and reuse the compiled graph for all invocations.
    Pass RuntimeContext via the `context` kwarg on each ainvoke() call.

    Returns:
        CompiledGraph — ready to ainvoke().
    """
    builder = StateGraph(SupervisorState, context_schema=RuntimeContext)

    # ── Register nodes ─────────────────────────────────────────────────────
    builder.add_node("route_node",            route_node)
    builder.add_node("clarification_handler", clarification_handler)
    builder.add_node("extraction_node",       user_query_schema_extraction)
    builder.add_node("classification_node",   classify_conversation)
    builder.add_node("merge_node",            merge_node)
    builder.add_node("image_analysis_node",   image_analysis)
    builder.add_node("supervisor_node",       supervisor_node)
    builder.add_node("tool_node",             ToolNode(SUPERVISOR_TOOLS))
    builder.add_node("cleanup_node",          cleanup_node)

    # ── Entry ──────────────────────────────────────────────────────────────
    builder.set_entry_point("route_node")

    # ── route_node → clarification OR parallel fan-out ─────────────────────
    # _route_decision returns "clarification_handler" string or a list of
    # Send objects to run extraction_node + classification_node in parallel.
    builder.add_conditional_edges("route_node", _route_decision)

    # ── Clarification path ─────────────────────────────────────────────────
    # User's clarification response may contain new zone data → merge first.
    builder.add_edge("clarification_handler", "merge_node")

    # ── Fan-in at merge_node ───────────────────────────────────────────────
    # LangGraph waits for both extraction_node and classification_node before
    # advancing. Both write to different fields of turn_extraction.
    builder.add_edge("extraction_node",     "merge_node")
    builder.add_edge("classification_node", "merge_node")

    # ── Linear pipeline ────────────────────────────────────────────────────
    # image_analysis_node self-skips when image already analysed (returns {}).
    # Unconditional edge keeps topology simple — no coupling to image state.
    builder.add_edge("merge_node",          "image_analysis_node")
    builder.add_edge("image_analysis_node", "supervisor_node")

    # ── ReAct loop: supervisor ↔ tool_node ────────────────────────────────
    # should_continue returns "tools" (has tool_calls) or "end" (final response).
    builder.add_conditional_edges(
        "supervisor_node",
        should_continue,
        {
            "tools": "tool_node",
            "end":   "cleanup_node",
        },
    )
    builder.add_edge("tool_node", "supervisor_node")

    # ── Cleanup → END ──────────────────────────────────────────────────────
    builder.add_edge("cleanup_node", END)

    return builder.compile(name="floramind_supervisor")


# ── Event Infrastructure (commented out — move to app-level startup) ───────────
#
# from typing import Any, Optional
#
# from agent_event_handler import AgentEventEmitter, UIEventHandler
# from agent_event_handler.transport.interface import EventTransport
#
# try:
#     from agent_event_handler.transport.redis import RedisTransport
# except ImportError:
#     RedisTransport = None  # type: ignore[assignment,misc]
#
# from agent_event_handler.transport.logging import LoggingTransport
#
#
# def build_event_infrastructure(
#     redis_client: Any = None,
#     channel: str = "floramind:events",
#     transport_override: Optional[EventTransport] = None,
# ) -> tuple[EventTransport, UIEventHandler]:
#     """
#     Build the singleton event transport and handler.
#
#     Call once at app startup; keep the returned objects alive for the
#     lifetime of the application. Pass `handler` into every graph invocation
#     via ``config={"callbacks": [handler]}``.
#     """
#     if transport_override is not None:
#         transport = transport_override
#     elif RedisTransport is not None and redis_client is not None:
#         transport = RedisTransport(redis_client, channel)
#     else:
#         transport = LoggingTransport()
#     handler = UIEventHandler(transport)
#     return transport, handler
#
#
# def build_session_emitter(session_id: str) -> AgentEventEmitter:
#     """
#     Create a per-session AgentEventEmitter for the supervisor agent.
#
#     Call once per graph invocation. The emitter stamps session_id onto
#     every event it emits. Pass it in RuntimeContext.event_emitter.
#     """
#     return AgentEventEmitter("floramind_supervisor", session_id=session_id)
