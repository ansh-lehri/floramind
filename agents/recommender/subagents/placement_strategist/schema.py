from dataclasses import dataclass
from typing import Literal, Any, List, Dict, Tuple, Optional
from pydantic import BaseModel, Field
from typing_extensions import TypedDict
from recommender.graph_schema import AgentError
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, GlobalConstraints, ZoneRequest


class PlacementStrategistSchema(BaseModel):
    user_query: str
    zone_info: ZoneRequest
    placement_slots: Dict[str,Any]
    plants_available: Dict[str, Any]
    plant_placement: Dict[str, Any] | None = None
    error: Optional[AgentError] = None


class PlacementStrategistOutputSchema(BaseModel):
    user_query: str
    plant_placement: Dict[str, Any]
    error: Optional[AgentError] | None = None


class RuntimeContext(TypedDict):
    agent_name: str
    mcp_connection: Any
    llm_registry: Any
    event_emitter: Any

