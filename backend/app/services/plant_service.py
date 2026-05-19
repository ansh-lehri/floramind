"""Plant catalog service."""

from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.plant import Plant


class PlantService:
    """Service for plant catalog operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, plant_id: str) -> Plant:
        """Get plant by ID."""
        result = await self.db.execute(select(Plant).where(Plant.id == plant_id))
        plant = result.scalar_one_or_none()

        if not plant:
            raise NotFoundError("Plant not found")

        return plant

    async def search(
        self,
        query: Optional[str] = None,
        care_level: Optional[str] = None,
        light_needs: Optional[str] = None,
        pet_safe: Optional[bool] = None,
        size: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
    ) -> tuple[list[Plant], int]:
        """Search and filter plants."""
        stmt = select(Plant)

        # Apply filters
        filters = []

        if query:
            search_term = f"%{query}%"
            filters.append(
                or_(
                    Plant.common_name.ilike(search_term),
                    Plant.scientific_name.ilike(search_term),
                    Plant.description.ilike(search_term),
                )
            )

        if care_level:
            filters.append(Plant.care_level == care_level)

        if light_needs:
            filters.append(Plant.light_needs == light_needs)

        if pet_safe is not None:
            if pet_safe:
                # Filter for pet-safe plants (toxicity.pets is false or null)
                filters.append(
                    or_(
                        Plant.toxicity.is_(None),
                        func.json_extract(Plant.toxicity, "$.pets") == False,
                    )
                )
            else:
                # Filter for toxic plants
                filters.append(
                    func.json_extract(Plant.toxicity, "$.pets") == True
                )

        if size:
            filters.append(Plant.size_category == size)

        if filters:
            stmt = stmt.where(*filters)

        # Count total
        count_stmt = select(func.count()).select_from(stmt.subquery())
        count_result = await self.db.execute(count_stmt)
        total = count_result.scalar() or 0

        # Apply pagination
        offset = (page - 1) * limit
        stmt = stmt.order_by(Plant.common_name).offset(offset).limit(limit)

        # Execute
        result = await self.db.execute(stmt)
        plants = list(result.scalars().all())

        return plants, total

    async def get_by_ids(self, plant_ids: list[str]) -> list[Plant]:
        """Get multiple plants by IDs."""
        if not plant_ids:
            return []

        result = await self.db.execute(
            select(Plant).where(Plant.id.in_(plant_ids))
        )
        return list(result.scalars().all())

    async def search_by_constraints(
        self,
        light: Optional[str] = None,
        care: Optional[str] = None,
        pet_safe: Optional[bool] = None,
        size: Optional[str] = None,
        limit: int = 10,
    ) -> list[Plant]:
        """Search plants by AI-extracted constraints."""
        stmt = select(Plant)
        filters = []

        if light:
            # Map user descriptions to our categories
            light_map = {
                "low": "low",
                "medium": "medium",
                "indirect": "bright_indirect",
                "bright": "bright_indirect",
                "direct": "direct",
                "sunny": "direct",
            }
            mapped_light = light_map.get(light.lower(), light)
            filters.append(Plant.light_needs == mapped_light)

        if care:
            care_map = {
                "easy": "easy",
                "beginner": "easy",
                "low maintenance": "easy",
                "moderate": "moderate",
                "medium": "moderate",
                "hard": "expert",
                "expert": "expert",
                "advanced": "expert",
            }
            mapped_care = care_map.get(care.lower(), care)
            filters.append(Plant.care_level == mapped_care)

        if pet_safe:
            filters.append(
                or_(
                    Plant.toxicity.is_(None),
                    func.json_extract(Plant.toxicity, "$.pets") == False,
                )
            )

        if size:
            filters.append(Plant.size_category == size.lower())

        if filters:
            stmt = stmt.where(*filters)

        stmt = stmt.order_by(Plant.common_name).limit(limit)

        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def create_plant(
        self,
        common_name: str,
        care_level: str,
        light_needs: str,
        water_needs: str,
        scientific_name: Optional[str] = None,
        humidity: Optional[str] = None,
        temp_range: Optional[dict] = None,
        toxicity: Optional[dict] = None,
        size_category: Optional[str] = None,
        growth_rate: Optional[str] = None,
        image_url: Optional[str] = None,
        description: Optional[str] = None,
        care_instructions: Optional[str] = None,
    ) -> Plant:
        """Create a new plant entry."""
        plant = Plant(
            common_name=common_name,
            scientific_name=scientific_name,
            care_level=care_level,
            light_needs=light_needs,
            water_needs=water_needs,
            humidity=humidity,
            temp_range=temp_range,
            toxicity=toxicity,
            size_category=size_category,
            growth_rate=growth_rate,
            image_url=image_url,
            description=description,
            care_instructions=care_instructions,
        )

        self.db.add(plant)
        await self.db.flush()
        await self.db.refresh(plant)
        return plant
