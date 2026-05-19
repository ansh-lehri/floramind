"""
route_node — FloraMind Supervisor entry point.

Runs on every turn before any LLM call. Reads clarification_needed from
InteractionState and routes to either clarification_handler (if the user
is answering a system question) or to the extraction + classification
parallel fan-out (normal flow).

Pure Python. No LLM. No external calls. No state changes.
"""

import logging

from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.state import SupervisorState

logger = logging.getLogger(__name__)

ROUTE_CLARIFICATION = "clarification"
ROUTE_NORMAL = "normal"


def route_node(state: SupervisorState, config: RunnableConfig) -> dict:
    """
    Entry point node. Makes no state changes.
    Routing logic lives in route_decision (the conditional edge function).
    """
    return {}


def route_decision(state: SupervisorState) -> str:
    """
    Conditional edge function consumed by graph.add_conditional_edges.

    Returns:
        "clarification" → clarification_handler
        "normal"        → extraction_node + classification_node (parallel fan-out)
    """
    try:
        clarification_needed: bool = state["interaction"].clarification_needed
    except (KeyError, AttributeError):
        logger.warning(
            "route_decision: could not read clarification_needed "
            "— defaulting to normal flow"
        )
        return ROUTE_NORMAL

    if clarification_needed:
        logger.debug("route_decision → clarification_handler")
        return ROUTE_CLARIFICATION

    logger.debug("route_decision → normal (extraction + classification)")
    return ROUTE_NORMAL
