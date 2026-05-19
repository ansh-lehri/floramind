"""Plant catalog routes."""

import math
from typing import Optional

from fastapi import APIRouter, Query

from app.api.deps import PlantServiceDep
from app.schemas.plant import (
    PlantListResponse,
    PlantResponse,
    PlantSummary,
    TempRange,
    ToxicityInfo,
)

router = APIRouter()


@router.get("", response_model=PlantListResponse)
async def search_plants(
    plant_service: PlantServiceDep,
    q: Optional[str] = Query(None, description="Search query"),
    care_level: Optional[str] = Query(None, description="easy/moderate/expert"),
    light_needs: Optional[str] = Query(None, description="low/medium/bright_indirect/direct"),
    pet_safe: Optional[bool] = Query(None, description="Filter toxic plants"),
    size: Optional[str] = Query(None, description="small/medium/large/xlarge"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
):
    """Search and filter plants."""
    plants, total = await plant_service.search(
        query=q,
        care_level=care_level,
        light_needs=light_needs,
        pet_safe=pet_safe,
        size=size,
        page=page,
        limit=limit,
    )

    pages = math.ceil(total / limit) if total > 0 else 1

    return PlantListResponse(
        items=[
            PlantSummary(
                id=p.id,
                common_name=p.common_name,
                scientific_name=p.scientific_name,
                image_url=p.image_url,
                care_level=p.care_level,
                light_needs=p.light_needs,
                water_needs=p.water_needs,
                toxicity=ToxicityInfo(**p.toxicity) if p.toxicity else None,
            )
            for p in plants
        ],
        total=total,
        page=page,
        pages=pages,
        has_more=page < pages,
    )


@router.get("/{plant_id}", response_model=PlantResponse)
async def get_plant(
    plant_id: str,
    plant_service: PlantServiceDep,
):
    """Get plant details."""
    plant = await plant_service.get_by_id(plant_id)

    return PlantResponse(
        id=plant.id,
        common_name=plant.common_name,
        scientific_name=plant.scientific_name,
        care_level=plant.care_level,
        light_needs=plant.light_needs,
        water_needs=plant.water_needs,
        humidity=plant.humidity,
        temp_range=TempRange(**plant.temp_range) if plant.temp_range else None,
        toxicity=ToxicityInfo(**plant.toxicity) if plant.toxicity else None,
        size_category=plant.size_category,
        growth_rate=plant.growth_rate,
        image_url=plant.image_url,
        description=plant.description,
        care_instructions=plant.care_instructions,
    )
