"""Validator Engine (Engine B) - Validates plant/placement choices."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.engines.base import BaseEngine, ConversationContext, EngineResult
from app.models.attachment import Attachment
from app.services.plant_service import PlantService
from app.services.stream_manager import StreamingCallback


class ValidatorEngine(BaseEngine):
    """Engine B: Validate plant choices for a given space/conditions."""

    name = "validator"

    def __init__(self, db: AsyncSession):
        self.plant_service = PlantService(db)

    async def process(
        self,
        content: str,
        attachments: list[Attachment],
        context: ConversationContext,
        callback: StreamingCallback,
    ) -> EngineResult:
        """Validate if a plant is suitable for given conditions."""

        # Step 1: Extract what user is validating
        await callback.emit_thinking("understanding", "Understanding what you want to validate...")
        subject = await self._extract_validation_subject(content)

        # Step 2: Analyze space if image provided
        space_conditions = {}
        if attachments:
            await callback.emit_tool_call("analyze_space", {"attachment_id": attachments[0].id})
            analysis = await self.analyze_image(attachments[0])
            await callback.emit_tool_result("analyze_space", analysis)
            space_conditions = analysis

        # Step 3: Run validation checks
        await callback.emit_tool_call("validate_plant_fit", subject)
        validation = await self._validate(subject, space_conditions)
        await callback.emit_tool_result("validate_plant_fit", validation)

        return EngineResult(
            validation=validation,
            constraints=space_conditions,
        )

    async def _extract_validation_subject(self, content: str) -> dict:
        """Extract what the user wants to validate."""
        subject = {
            "plant_name": None,
            "conditions": {},
        }

        content_lower = content.lower()

        # Common plant names to look for
        common_plants = [
            "snake plant", "pothos", "monstera", "fiddle leaf fig",
            "peace lily", "spider plant", "zz plant", "rubber plant",
            "philodendron", "calathea", "fern", "succulent", "cactus",
        ]

        for plant in common_plants:
            if plant in content_lower:
                subject["plant_name"] = plant.title()
                break

        # Extract conditions from query
        if "low light" in content_lower or "dark" in content_lower:
            subject["conditions"]["light"] = "low"
        if "pet" in content_lower:
            subject["conditions"]["pet_safe"] = True
        if "bedroom" in content_lower:
            subject["conditions"]["location"] = "bedroom"
        if "bathroom" in content_lower:
            subject["conditions"]["humidity"] = "high"

        return subject

    async def _validate(self, subject: dict, space_conditions: dict) -> dict:
        """Run validation checks."""
        validation = {
            "is_suitable": True,
            "score": 100,
            "issues": [],
            "recommendations": [],
        }

        plant_name = subject.get("plant_name", "").lower()
        conditions = {**subject.get("conditions", {}), **space_conditions}

        # Light validation
        light = conditions.get("light", conditions.get("lighting"))
        if light:
            low_light_plants = ["snake plant", "pothos", "zz plant", "peace lily"]
            bright_light_plants = ["monstera", "fiddle leaf fig", "cactus", "succulent"]

            if light == "low" and plant_name in bright_light_plants:
                validation["issues"].append(
                    f"{plant_name.title()} needs bright indirect light, but your space has low light."
                )
                validation["score"] -= 30
            elif light in ["bright", "direct"] and plant_name in low_light_plants:
                validation["recommendations"].append(
                    f"{plant_name.title()} prefers lower light - consider moving away from direct sunlight."
                )
                validation["score"] -= 10

        # Pet safety validation
        if conditions.get("pet_safe"):
            toxic_plants = ["peace lily", "pothos", "monstera", "philodendron"]
            if plant_name in toxic_plants:
                validation["issues"].append(
                    f"Warning: {plant_name.title()} is toxic to pets!"
                )
                validation["score"] -= 50

        # Humidity validation
        if conditions.get("humidity") == "high":
            humidity_lovers = ["fern", "calathea", "peace lily"]
            if plant_name not in humidity_lovers:
                validation["recommendations"].append(
                    f"{plant_name.title()} may struggle in high humidity."
                )

        # Determine overall suitability
        validation["is_suitable"] = validation["score"] >= 60

        # Add summary
        if validation["is_suitable"]:
            validation["summary"] = f"{subject.get('plant_name', 'This plant')} should work well in your space!"
        else:
            validation["summary"] = f"{subject.get('plant_name', 'This plant')} may not be the best choice for your conditions."

        return validation
