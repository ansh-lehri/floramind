from typing import Union, Optional, Dict, List
from pydantic import BaseModel, Field


class WaterQualityAnalysisSchema(BaseModel):
    pass


class AirQualityAnalysisSchema(BaseModel):
    pass

class SoilQualityAnalysisSchema(BaseModel):
    pass

class LocationAnalyisSchema(BaseModel):

    water_quality: Optional[WaterQualityAnalysisSchema] = None
    air_quality: Optional[AirQualityAnalysisSchema] = None
    soil_quality: Optional[SoilQualityAnalysisSchema] = None