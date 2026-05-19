from typing import Dict, list, Any, Optional
from pydantic import BaseModel, Field
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, ZoneRequest, GlobalConstraints
from recommender.data_schemas_enums.location_analyser_schema import LocationAnalyisSchema
from recommender.graph_schema import ImageSchema
from recommender.subagents.design_engine.schema import PlacementSlots

class PlantRecommendationPlacementSchema(BaseModel):

    user_query: str
    zone_info_data: ZoneRequest
    global_constraints: GlobalConstraints
    image: ImageSchema# image_id, image
    available_surfaces_in_zone_data: Dict[str, Any]
    user_preference: dict | None = Field(default = None)
    location_analysis: Optional[LocationAnalyisSchema] | None = Field(default = None)
    image_analysis: str | None = Field(default = None)
    plants_available: Dict[str, Any] = {}
    placement_slots: PlacementSlots | None = None
    plant_placement: Dict[str, Any] = {}


class RuntimeContext(BaseModel):

    mcp_client: Any
    llm_registry: Any
    db_conn: Any
