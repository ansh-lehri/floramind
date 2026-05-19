"""Search Engine (Engine A) - Retrieves and ranks plants."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.engines.base import BaseEngine, ConversationContext, EngineResult
from app.models.attachment import Attachment
from app.services.plant_service import PlantService
from app.services.stream_manager import StreamingCallback


class SearchEngine(BaseEngine):
    """Engine A: Search and recommend plants based on constraints."""

    name = "search_recommend"

    def __init__(self, db: AsyncSession):
        self.plant_service = PlantService(db)

    async def process(
        self,
        content: str,
        attachments: list[Attachment],
        context: ConversationContext,
        callback: StreamingCallback,
    ) -> EngineResult:
        """Search and rank plants based on user requirements."""

        # Step 1: Extract constraints from user message
        await callback.emit_thinking("understanding", "Understanding your requirements...")
        constraints = await self.extract_constraints(content)

        # Step 2: Analyze image if present
        if attachments:
            await callback.emit_tool_call("analyze_image", {"attachment_id": attachments[0].id})
            analysis = await self.analyze_image(attachments[0])
            await callback.emit_tool_result("analyze_image", analysis)

            # Merge image analysis into constraints
            if analysis.get("lighting"):
                constraints["light"] = analysis["lighting"]
            context.space_analysis = analysis

        # Step 3: Search plant database
        await callback.emit_tool_call("search_plants", constraints)
        plants = await self.plant_service.search_by_constraints(
            light=constraints.get("light"),
            care=constraints.get("care"),
            pet_safe=constraints.get("pet_safe"),
            size=constraints.get("size"),
            limit=10,
        )
        await callback.emit_tool_result("search_plants", f"Found {len(plants)} matching plants")

        # Step 4: Rank plants by relevance
        ranked_plants = await self._rank_plants(plants, constraints)

        return EngineResult(
            plants=ranked_plants,
            constraints=constraints,
        )

    async def _rank_plants(self, plants, constraints: dict) -> list:
        """Rank plants by how well they match constraints."""
        # Simple ranking based on constraint matches
        scored = []
        for plant in plants:
            score = 0

            # Light match
            if constraints.get("light"):
                if plant.light_needs == constraints["light"]:
                    score += 3
                elif plant.light_needs in ["low", "medium"]:  # Flexible
                    score += 1

            # Care level match
            if constraints.get("care"):
                if plant.care_level == constraints["care"]:
                    score += 2

            # Pet safety match
            if constraints.get("pet_safe"):
                if plant.is_pet_safe:
                    score += 3
                else:
                    score -= 5  # Penalize toxic plants heavily

            # Size match
            if constraints.get("size"):
                if plant.size_category == constraints["size"]:
                    score += 1

            scored.append((plant, score))

        # Sort by score descending
        scored.sort(key=lambda x: x[1], reverse=True)

        return [plant for plant, score in scored]
