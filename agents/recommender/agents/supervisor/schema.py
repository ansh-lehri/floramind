from __future__ import annotations

from typing_extensions import TypedDict
from typing import Annotated, Literal, Optional, Any
from pydantic import BaseModel, Field

class RuntimeContext(BaseModel):

    lemma_model: Any
    replicate_client: Any
    mcp_client: Any
    llm_registry: Any
    event_emitter: Any = None   # AgentEventEmitter — optional, guarded at every call site
