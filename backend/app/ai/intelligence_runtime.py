"""Singleton runtime objects for non-mock intelligence execution."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import simplemma
from llm_interface.llm_registry import get_llm_registry
from mcp_client_ops import FastMCPClientOps, MCPClients
from recommender.agents.supervisor.graph import build_supervisor_graph
from recommender.replicate.replicate_client import ReplicateClient

from app.ai.intelligence_config import load_intelligence_config
from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class IntelligenceRuntime:
    graph: Any
    llm_registry: Any
    mcp_clients: MCPClients
    mcp_client_ops: FastMCPClientOps
    replicate_client: ReplicateClient
    lemma_model: Any
    llm_models: list[dict[str, Any]]


_runtime: IntelligenceRuntime | None = None
_init_lock = asyncio.Lock()


async def init_intelligence_runtime() -> None:
    global _runtime
    if _runtime is not None:
        return

    async with _init_lock:
        if _runtime is not None:
            return

        if not settings.REPLICATE_API_TOKEN:
            raise RuntimeError("REPLICATE_API_TOKEN is required when AI_MOCK_MODE=False")

        cfg = load_intelligence_config()
        llm_models = cfg.get("llm", {}).get("models", [])

        registry = get_llm_registry()
        await asyncio.gather(*[registry.get_llm(model) for model in llm_models])

        mcp_clients = MCPClients(
            config={
                "mcpServers": {
                    "prompts_server": {
                        "transport": "streamable-http",
                        "url": "http://127.0.0.1:9001/mcp",
                    }
                }
            }
        )
        await mcp_clients.initialize_clients()
        mcp_ops = FastMCPClientOps(fastmcp_client=mcp_clients.fastmcp_client)

        _runtime = IntelligenceRuntime(
            graph=build_supervisor_graph(),
            llm_registry=registry,
            mcp_clients=mcp_clients,
            mcp_client_ops=mcp_ops,
            replicate_client=ReplicateClient(settings.REPLICATE_API_TOKEN),
            lemma_model=simplemma.load_data("en"),
            llm_models=llm_models,
        )
        logger.info("Intelligence runtime initialized")


def get_intelligence_runtime() -> IntelligenceRuntime:
    if _runtime is None:
        raise RuntimeError("Intelligence runtime not initialized")
    return _runtime


async def close_intelligence_runtime() -> None:
    global _runtime
    _runtime = None

