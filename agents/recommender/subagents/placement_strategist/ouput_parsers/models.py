from typing import List, Any
from pydantic import BaseModel


class PlantSpotRecommendation(BaseModel):
    spot_id: str
    recommended_pot_size: str
    recommended_pot_height: str
    recommended_pot_design: str
    pot_size_recommendation_reason: str
    recommended_plant_id: str
    recommended_plant_scientific_name: str
    plant_recommendation_reason: str


class PlantPlacement(BaseModel):
    plant_spots: List[PlantSpotRecommendation]


class ParserError(BaseModel):
    failed: bool = True
    error_type: str        # "extraction_failed" | "xml_parse_failed" | "validation_failed"
    raw_output: str
    detail: str