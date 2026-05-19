"""Plant catalog schemas."""

from typing import Optional

from pydantic import Field

from app.schemas.common import BaseSchema, PaginatedResponse


class ToxicityInfo(BaseSchema):
    """Plant toxicity information."""

    pets: bool = False
    children: bool = False
    details: Optional[str] = None


class TempRange(BaseSchema):
    """Temperature range for plant care."""

    min: Optional[int] = None
    max: Optional[int] = None


class PlantSummary(BaseSchema):
    """Plant summary for list views."""

    id: str
    common_name: str
    scientific_name: Optional[str] = None
    image_url: Optional[str] = None
    care_level: str
    light_needs: str
    water_needs: str
    toxicity: Optional[ToxicityInfo] = None


class PlantResponse(BaseSchema):
    """Full plant details response."""

    id: str
    common_name: str
    scientific_name: Optional[str] = None
    care_level: str
    light_needs: str
    water_needs: str
    humidity: Optional[str] = None
    temp_range: Optional[TempRange] = None
    toxicity: Optional[ToxicityInfo] = None
    size_category: Optional[str] = None
    growth_rate: Optional[str] = None
    image_url: Optional[str] = None
    description: Optional[str] = None
    care_instructions: Optional[str] = None


class PlantListResponse(PaginatedResponse[PlantSummary]):
    """Paginated list of plants."""

    pass


class PlantSearchParams(BaseSchema):
    """Query parameters for plant search."""

    q: Optional[str] = Field(None, description="Search query")
    care_level: Optional[str] = Field(None, description="easy/moderate/expert")
    light_needs: Optional[str] = Field(None, description="low/medium/bright_indirect/direct")
    pet_safe: Optional[bool] = Field(None, description="Filter toxic plants")
    size: Optional[str] = Field(None, description="small/medium/large/xlarge")
    page: int = Field(1, ge=1)
    limit: int = Field(20, ge=1, le=100)
