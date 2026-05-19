from typing import Literal, Any, Optional, List
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, ZoneRequest, GlobalConstraints
from recommender.graph_schema import AgentError
from recommender.graph_schema import AgentError

# ══════════════════════════════════════════════════════════════════════════════
# Runtime Context
# ══════════════════════════════════════════════════════════════════════════════

class RuntimeContext(TypedDict):
    """Runtime context for plant search subagent."""
    agent_name: str
    db_connection: Any
    event_emitter: Any


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

class PlantFilterConfig(BaseModel):
    """Configuration for plant filtering service."""
    base_table: str = "plants_v3"
    default_temp_min_c: float = 5.0
    max_filter_relaxation_iterations: int = 10


# ══════════════════════════════════════════════════════════════════════════════
# Result Models
# ══════════════════════════════════════════════════════════════════════════════

class ZoneFilterResult(BaseModel):
    """Result of filtering for a single zone."""
    zone_id: str
    success: bool
    plant_count: int = 0
    filters_applied: List[str] = []
    filters_dropped: List[str] = []
    error_detail: Optional[str] = None


# class DataQualityResult(BaseModel):
#     """Result of data quality check."""
#     good_to_have: List[str] = []
#     zones_available: bool = False
#     zones_to_skip: List[dict] = []


# ══════════════════════════════════════════════════════════════════════════════
# State Schema
# ══════════════════════════════════════════════════════════════════════════════

# class PlantSearchSchema(BaseModel):
#     """Main state schema for plant search subagent."""

#     user_query: str = Field(description="Query asked by user")
#     action_type: Literal["recommendation", "search"] = Field(
#         default="recommendation",
#         description="What user query is asking to perform, recommendation of plants or search some information about plants"
#     )
#     multi_zone_extraction_result: MultiZoneExtractionResult = Field(
#         description="MultiZoneExtractionResult dataschema generated after performing data extraction on user query."
#     )
#     plants_to_recommend: int = Field(
#         default=20,
#         description="Count of plants to return in-case action_type is recommendation"
#     )
#     multi_zone_extraction_result_flattened: dict[str, Any] = {}
#     data_quality: dict[str, Any] = {}
#     filtered_plants_per_geometry: dict[str, dict[str, Any]] = {}
#     plant_search: dict[str, Any] = {}
#     error: Optional[AgentError] = None



class PlantInventorySchema(BaseModel):
    """Main state schema for plant search subagent."""
    user_query: str = Field(description="Query asked by user")
    action_type: Literal["recommendation", "search"] = Field(
        default="recommendation",
        description="What user query is asking to perform, recommendation of plants or search some information about plants"
    )
    zone_info: ZoneRequest = Field(description = "Information of each zone extracted from user query")
    global_info: GlobalConstraints = Field(description = "Information valid across zones given by user")
    plants_to_recommend: int = Field(
        default=20,
        description="Count of plants to return in-case action_type is recommendation"
    )

    zone_info_flattened: dict[str, Any] = {}
    global_info_flattened: dict[str, Any] = {}

    plants_inventory: dict[str, Any] = {}
    zone_id: str = ""
    error: Optional[AgentError] | None = None
# ══════════════════════════════════════════════════════════════════════════════
# Output Schemas
# ══════════════════════════════════════════════════════════════════════════════


class PlantInventoryOutput(BaseModel):
    user_query: str
    action_type: str
    zone_id: str
    plants_inventory: dict[str, Any]
    error: Optional[AgentError]


class PlantFilterResults(BaseModel):
    """Output schema for plant filter node."""
    user_query: str
    plants_to_recommend: int
    multi_zone_extraction_result_flattened: dict[str, Any]
    data_quality: dict[str, dict[str, Any]]
    filtered_plants_per_geometry: dict[str, dict[str, Any]]


# class PlantSearchOutputSchema(BaseModel):
#     """Final output schema for plant search subagent."""
#     user_query: str
#     action_type: str
#     plants_to_recommend: int
#     filtered_plants_per_geometry: dict[str, dict[str, Any]]
#     data_quality: dict[str, Any]
#     error: Optional[AgentError] = None
