"""Placement Engine (Engine C) - Generates placement layouts."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.engines.base import BaseEngine, ConversationContext, EngineResult
from app.models.attachment import Attachment
from app.models.plant import Plant
from app.services.stream_manager import StreamingCallback


class PlacementEngine(BaseEngine):
    """Engine C: Architect for plant placement and arrangement."""

    name = "placement"

    def __init__(self, db: AsyncSession):
        self.db = db

    async def process(
        self,
        content: str,
        attachments: list[Attachment],
        context: ConversationContext,
        callback: StreamingCallback,
    ) -> EngineResult:
        """Generate placement layout for plants in a space."""

        # Step 1: Get space analysis
        space = None
        if attachments:
            await callback.emit_thinking("analyzing_space", "Analyzing your space layout...")
            space = await self.analyze_image(attachments[0])
        elif context.space_analysis:
            space = context.space_analysis

        # Step 2: Get plants (from context or extract from message)
        plants = context.plants
        if not plants:
            await callback.emit_thinking("extracting_plants", "Identifying plants to place...")
            # In production, would use NER or LLM to extract plant names
            plants = []

        # Step 3: Generate placement
        await callback.emit_tool_call("generate_placement", {
            "space": space,
            "plant_count": len(plants),
        })
        placement = await self._generate_placement(space, plants)
        await callback.emit_tool_result("generate_placement", placement)

        return EngineResult(
            plants=plants,
            placement=placement,
        )

    async def _generate_placement(
        self, space: dict | None, plants: list[Plant]
    ) -> dict:
        """Generate optimal placement for plants."""
        placement = {
            "zones": [],
            "plants": [],
            "tips": [],
        }

        # Define zones based on space analysis
        if space:
            space_type = space.get("space_type", "room")
            lighting = space.get("lighting", "medium")

            # Create zones
            placement["zones"] = [
                {
                    "id": "window_area",
                    "name": "Near Window",
                    "light_level": "bright_indirect",
                    "recommended_for": ["high_light"],
                },
                {
                    "id": "corner",
                    "name": "Room Corner",
                    "light_level": "low" if lighting == "low" else "medium",
                    "recommended_for": ["low_light", "statement"],
                },
                {
                    "id": "shelf",
                    "name": "Shelf/Table",
                    "light_level": "medium",
                    "recommended_for": ["small", "trailing"],
                },
                {
                    "id": "floor",
                    "name": "Floor Space",
                    "light_level": lighting,
                    "recommended_for": ["large", "statement"],
                },
            ]

        # Place each plant
        for i, plant in enumerate(plants):
            zone = self._select_zone_for_plant(plant, placement["zones"])
            placement["plants"].append({
                "plant_id": plant.id,
                "plant_name": plant.common_name,
                "zone_id": zone["id"] if zone else "corner",
                "zone_name": zone["name"] if zone else "Corner",
                "position": i + 1,
                "notes": self._get_placement_notes(plant, zone),
            })

        # Add general tips
        placement["tips"] = [
            "Group plants with similar light needs together",
            "Rotate plants periodically for even growth",
            "Keep trailing plants on higher shelves for visual impact",
            "Large floor plants work well in corners to fill space",
        ]

        return placement

    def _select_zone_for_plant(self, plant: Plant, zones: list[dict]) -> dict | None:
        """Select the best zone for a plant based on its needs."""
        if not zones:
            return None

        # Map plant light needs to zone recommendations
        light_map = {
            "low": "low_light",
            "medium": "medium_light",
            "bright_indirect": "high_light",
            "direct": "high_light",
        }

        plant_light_category = light_map.get(plant.light_needs, "medium_light")

        # Find matching zone
        for zone in zones:
            if plant_light_category in zone.get("recommended_for", []):
                return zone

        # Check by size
        size = plant.size_category
        if size in ["large", "xlarge"]:
            for zone in zones:
                if "large" in zone.get("recommended_for", []) or zone["id"] == "floor":
                    return zone
        elif size == "small":
            for zone in zones:
                if "small" in zone.get("recommended_for", []) or zone["id"] == "shelf":
                    return zone

        # Default to first zone
        return zones[0] if zones else None

    def _get_placement_notes(self, plant: Plant, zone: dict | None) -> str:
        """Generate placement notes for a specific plant."""
        notes = []

        if zone:
            if zone["id"] == "window_area":
                notes.append("Keep 2-3 feet from direct sunlight to avoid leaf burn.")
            elif zone["id"] == "corner":
                notes.append("Perfect for filling empty space while staying out of traffic.")
            elif zone["id"] == "shelf":
                notes.append("Great at eye level for easy watering access.")
            elif zone["id"] == "floor":
                notes.append("Use a decorative pot and saucer to protect floors.")

        if plant.water_needs == "high":
            notes.append("Position near a water source for easy maintenance.")

        if plant.size_category in ["large", "xlarge"]:
            notes.append("Leave room for growth - this plant can get quite large!")

        return " ".join(notes)
