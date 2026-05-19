import os
import uuid
import logging
import numpy as np
from pathlib import Path
from PIL import Image, ImageFilter, ImageStat, ImageDraw
from rembg import remove
from pydantic import BaseModel
from typing import Optional

from recommender.subagents.image_inpaint.schema import (
    PlantPotImageRecord, PlantPotDesignStyleDefinition, ImageSchema, ImageRecord as ImageModel
)

logger = logging.getLogger("plant_recommender.inpaint.service")


class InpaintingConfig(BaseModel):
    working_resolution: int = 1024
    output_dir: str = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/recommender/outputs/inpainted_images"
    default_surface_width_cm: float = 120.0
    default_surface_type: str = "table"


class SpotInpaintResult(BaseModel):
    spot_id: tuple[int, int]
    success: bool
    error_detail: Optional[str] = None


class InpaintingService:

    def __init__(self, config: InpaintingConfig | None = None):
        self.config = config or InpaintingConfig()
        self.output_dir = Path(self.config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    # ── Public ───────────────────────────────────────────────────────────────

    def composite_all_spots(
        self,
        room_image_path: str,
        depth_map_path: str | None,
        spots: dict[tuple[int, int], tuple[PlantPotImageRecord, PlantPotDesignStyleDefinition | None]],
        spot_surface_metadata: dict,
    ) -> tuple[str, list[SpotInpaintResult]]:
        """
        Composites all spot images onto source room image sequentially.
        Returns (output_image_path, list of per-spot results).
        Partial success: failed spots are skipped, succeeded spots are saved.
        """
        # ── Load and scale room ──────────────────────────────────────────────
        room = Image.open(room_image_path).convert("RGB")
        w, h = room.size
        scale = self.config.working_resolution / max(w, h)
        new_w, new_h = int(w * scale), int(h * scale)
        room = room.resize((new_w, new_h), Image.Resampling.LANCZOS)

        # ── Load depth map ───────────────────────────────────────────────────
        depth_map = (
            self._load_depth_map(depth_map_path, (new_w, new_h))
            if depth_map_path else None
        )

        # ── Composite each spot onto running canvas ──────────────────────────
        canvas = room.copy()
        results = []

        for spot_id, (plant_pot_image, style_definition) in spots.items():
            tx = int(spot_id[0] * scale)
            ty = int(spot_id[1] * scale)
            surface_meta = spot_surface_metadata.get(spot_id, {})

            try:
                canvas = self._composite_spot(
                    canvas=canvas,
                    depth_map=depth_map,
                    product_image_path=plant_pot_image.plant_pot_image.original_image.image_path,
                    style_definition=style_definition,
                    surface_meta=surface_meta,
                    tx=tx,
                    ty=ty,
                )
                results.append(SpotInpaintResult(spot_id=spot_id, success=True))
                logger.info("spot_composited", extra={
                    "event":   "spot_composited",
                    "spot_id": spot_id,
                    "tx":      tx,
                    "ty":      ty,
                })

            except Exception as e:
                results.append(SpotInpaintResult(
                    spot_id=spot_id, success=False, error_detail=str(e)
                ))
                logger.warning("spot_composite_failed", extra={
                    "event":        "spot_composite_failed",
                    "spot_id":      spot_id,
                    "error_detail": str(e),
                })

        # ── Save final composite ─────────────────────────────────────────────
        output_filename = f"inpainted_{uuid.uuid4().hex[:8]}.png"
        output_path = str(self.output_dir / output_filename)
        canvas.save(output_path)

        return output_path, results

    # ── Private: per-spot orchestration ─────────────────────────────────────

    def _composite_spot(
        self,
        canvas: Image.Image,
        depth_map: np.ndarray | None,
        product_image_path: str,
        style_definition: PlantPotDesignStyleDefinition | None,
        surface_meta: dict,
        tx: int,
        ty: int,
    ) -> Image.Image:

        # Derive product height from style definition
        product_height_real_cm = (
            style_definition.pot_style.pot_height
            if style_definition else 20.0
        )

        # Derive surface width from metadata, fallback to config default
        surface_width_cm = float(
            surface_meta.get("surface_size") or self.config.default_surface_width_cm
        )

        # Remove background from product image
        raw_prod = Image.open(product_image_path).convert("RGBA")
        clean_prod = remove(raw_prod)

        # Geometry
        room_w, _ = canvas.size
        if depth_map is not None:
            ppcm, product_depth = self._get_scale_factor(
                depth_map, tx, ty, room_w, surface_width_cm
            )
        else:
            ppcm = room_w / surface_width_cm
            product_depth = 0.5

        # Smart adjustments
        clean_prod = self._match_brightness(canvas, clean_prod, tx, ty)
        clean_prod = self._apply_ambient_tint(canvas, clean_prod, tx, ty, strength=0.25)

        # Composite with shadow and occlusion culling
        return self._composite_product(
            room_img=canvas,
            product_img=clean_prod,
            depth_map=depth_map,
            x=tx,
            y=ty,
            ppcm=ppcm,
            product_depth=product_depth,
            product_height_real_cm=product_height_real_cm,
        )

    # ── Helpers (original logic, zero changes) ───────────────────────────────

    def _load_depth_map(self, path: str, target_size: tuple[int, int]) -> np.ndarray:
        if not os.path.exists(path):
            raise FileNotFoundError(f"Depth map missing: {path}")
        depth = Image.open(path).convert("L").resize(target_size, Image.Resampling.NEAREST)
        return np.array(depth).astype(float) / 255.0

    def _get_scale_factor(
        self,
        depth_map: np.ndarray,
        x: int,
        y: int,
        img_width: int,
        surface_width_cm: float,
    ) -> tuple[float, float]:
        h, w = depth_map.shape
        x, y = min(x, w - 1), min(y, h - 1)
        depth_val = depth_map[y, x]
        max_depth = np.max(depth_map)
        scale = (depth_val / max_depth) if max_depth > 0 else 0.5
        if scale < 0.2:
            scale = 0.2
        base_ppcm = img_width / surface_width_cm
        final_ppcm = base_ppcm * scale
        return final_ppcm, depth_val

    def _match_brightness(
        self,
        room_img: Image.Image,
        product_img: Image.Image,
        x: int,
        y: int,
    ) -> Image.Image:
        crop_w, crop_h = 100, 100
        img_w, img_h = room_img.size
        safe_x = min(x, img_w - crop_w)
        safe_y = min(y, img_h - crop_h)
        crop = room_img.crop((safe_x, safe_y, safe_x + crop_w, safe_y + crop_h))
        room_brightness = ImageStat.Stat(crop.convert("L")).mean[0]
        prod_brightness = ImageStat.Stat(product_img.convert("L")).mean[0]
        if prod_brightness == 0:
            return product_img
        ratio = max(0.3, room_brightness / prod_brightness)
        ratio = min(1.0, ratio)
        opacity = int(255 * (1 - ratio))
        dark_overlay = Image.new("RGBA", product_img.size, (0, 0, 0, opacity))
        return Image.alpha_composite(product_img, dark_overlay)

    def _apply_ambient_tint(
        self,
        room_img: Image.Image,
        product_img: Image.Image,
        x: int,
        y: int,
        strength: float = 0.6,
    ) -> Image.Image:
        box = (x, y, x + 100, y + 100)
        img_w, img_h = room_img.size
        safe_box = (
            min(box[0], img_w - 1), min(box[1], img_h - 1),
            min(box[2], img_w),     min(box[3], img_h),
        )
        crop = room_img.crop(safe_box)
        stat = ImageStat.Stat(crop)
        avg_color = tuple(map(int, stat.mean[:3]))
        tint_layer = Image.new("RGBA", product_img.size, avg_color + (255,))
        product_rgb = product_img.convert("RGB")
        tinted_rgb = Image.blend(product_rgb, tint_layer.convert("RGB"), alpha=strength)
        product_alpha = product_img.split()[3]
        tinted_rgb.putalpha(product_alpha)
        return tinted_rgb

    def _composite_product(
        self,
        room_img: Image.Image,
        product_img: Image.Image,
        depth_map: np.ndarray | None,
        x: int,
        y: int,
        ppcm: float,
        product_depth: float,
        product_height_real_cm: float,
    ) -> Image.Image:
        room_w, room_h = room_img.size

        # Resize product
        target_height_px = int(product_height_real_cm * ppcm)
        if target_height_px <= 0:
            target_height_px = 1
        aspect_ratio = product_img.width / product_img.height
        target_width_px = int(target_height_px * aspect_ratio)
        product_resized = product_img.resize(
            (target_width_px, target_height_px), Image.Resampling.LANCZOS
        )

        # Placement
        paste_x = x - (target_width_px // 2)
        paste_y = y - target_height_px

        final_comp = room_img.copy()

        # Shadow
        shadow_w = int(target_width_px * 0.8)
        shadow_h = int(target_height_px * 0.15)
        shadow = Image.new("RGBA", (shadow_w, shadow_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(shadow)
        draw.ellipse((0, 0, shadow_w, shadow_h), fill=(0, 0, 0, 160))
        shadow = shadow.filter(ImageFilter.GaussianBlur(15))
        shadow_x = paste_x + (target_width_px // 2) - (shadow_w // 2)
        shadow_y = paste_y + target_height_px - (shadow_h // 2) - 5
        final_comp.paste(shadow, (shadow_x, shadow_y), shadow)

        # Occlusion culling
        product_arr = np.array(product_resized)
        occlusion_buffer = 0.05

        if depth_map is not None:
            for r in range(target_height_px):
                for c in range(target_width_px):
                    global_y = paste_y + r
                    global_x = paste_x + c
                    if global_y >= room_h or global_x >= room_w or global_y < 0 or global_x < 0:
                        continue
                    if product_arr[r, c, 3] == 0:
                        continue
                    pixel_depth = depth_map[global_y, global_x]
                    if pixel_depth > (product_depth + occlusion_buffer):
                        product_arr[r, c, 3] = 0

        cleaned_product = Image.fromarray(product_arr)
        final_comp.paste(cleaned_product, (paste_x, paste_y), cleaned_product)

        return final_comp