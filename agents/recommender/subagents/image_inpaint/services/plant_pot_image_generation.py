import uuid
import logging
import httpx
from pathlib import Path
from pydantic import BaseModel

from recommender.replicate.replicate_client import ReplicateClient, ReplicateError
from recommender.subagents.image_inpaint.schema import (
    PlantPotDesignStyleDefinition, PlantPotImageRecord, ImageSchema, ImageRecord
)
from recommender.graph_schema import AgentError, ErrorSeverity, ErrorCode

logger = logging.getLogger("plant_recommender.inpaint.service")


class ImageGenerationConfig(BaseModel):
    model: str = "bytedance/seedream-4"
    output_format: str = "png"
    output_dir: str = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/recommender/outputs/generated_plant_images"
    download_timeout: int = 60


class ImageGenerationService:

    def __init__(
        self,
        replicate_client: ReplicateClient,
        config: ImageGenerationConfig | None = None,
    ):
        self.client = replicate_client
        self.config = config or ImageGenerationConfig()
        self.output_dir = Path(self.config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def build_prompt(self, definition: PlantPotDesignStyleDefinition) -> str:
        pot   = definition.pot_style
        plant = definition.plant_style
        return (
            f"A photorealistic image of a potted plant for interior decoration. "
            f"Pot: {pot.pot_description}, base diameter {pot.pot_base_size}cm, height {pot.pot_height}cm. "
            f"Plant: {plant.plant_description}, "
            f"leaf width {plant.plant_leaf_width}cm, height {plant.plant_height}cm"
            + (f", leaf color {plant.plant_leaf_color}" if plant.plant_leaf_color else "")
            + (f", style {plant.plant_style}" if plant.plant_style else "")
            + ". White background, studio lighting, top-quality render."
        )

    async def generate(
        self,
        spot_id: tuple[int, int],
        definition: PlantPotDesignStyleDefinition,
        agent_name: str,
    ) -> PlantPotImageRecord | AgentError:
        """
        Generate image for a single spot.
        Returns PlantPotImage on success, AgentError on any failure.
        """
        prompt = self.build_prompt(definition)

        result = await self.client.run_async(
            model=self.config.model,
            input_payload={
                "prompt":        prompt,
                "output_format": self.config.output_format,
            },
        )

        if isinstance(result, ReplicateError):
            return AgentError.from_logic(
                agent_name=agent_name,
                message=f"Replicate generation failed for spot {spot_id}: {result.detail}",
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.MEDIUM,
                recoverable=result.retryable,
                context={"spot_id": spot_id, "model": self.config.model},
                details={"error_type": result.error_type, "detail": result.detail},
            )

        try:
            image_path = await self._download(result.output_url, spot_id)
        except Exception as e:
            return AgentError.from_exception(
                exc=e,
                agent_name=agent_name,
                code=ErrorCode.UNKNOWN,
                severity=ErrorSeverity.MEDIUM,
                recoverable=False,
                context={"spot_id": spot_id, "url": result.output_url},
            )

        return PlantPotImageRecord(
            plant_pot_image=ImageSchema(
                original_image=ImageRecord(
                    image_id=f"generated_{spot_id[0]}_{spot_id[1]}_{uuid.uuid4().hex[:6]}",
                    image_path=image_path,
                    image_source="local",
                ),
                depth_image=None,
                mask_image=None,
            )
        )

    async def _download(self, url: str, spot_id: tuple[int, int]) -> str:
        filename = f"spot_{spot_id[0]}_{spot_id[1]}_{uuid.uuid4().hex[:8]}.{self.config.output_format}"
        filepath = self.output_dir / filename

        async with httpx.AsyncClient(timeout=self.config.download_timeout) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            filepath.write_bytes(resp.content)

        return str(filepath)