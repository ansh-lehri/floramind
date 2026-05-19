from recommender.subagents.design_engine.spot_filter_prompt import SPOT_FILTERING_PROMPT, SPOT_FILTERING_PROMPT_V2, SPOT_FILTERING_PROMPT_V3

import os
import io
from typing import List, Optional, Literal
from pydantic import BaseModel, Field
from PIL import Image
from google import genai
from google.genai import types
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, ImageAnalysis
from recommender.subagents.design_engine.schema import SpotFilterSchema

def prepare_image_for_gemini(image_path: str) -> types.Part:
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image not found: {image_path}")
    
    with Image.open(image_path) as img:
        # Resize to safe dimensions (max 1024px)
        if max(img.size) > 1024:
            img.thumbnail((1024, 1024))
        
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=85)
        image_bytes = buf.getvalue()
        
    return types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")


def filter_spots(metadata, image_index_to_path, image_zone_mapping):

    client = genai.Client(api_key="AIzaSyCdkggu4vAVWn1jETvo2BJGEIxsB6cum5s")
    user_content_payload: List[types.Part | str] = []
    gemini_compatible_images: List[types.Part] = []
    for index, image_path in image_index_to_path.items():
        gemini_compatible_images.append(
            prepare_image_for_gemini(image_path)
        )

    user_content_payload.extend(gemini_compatible_images)
    prompt_filled = SPOT_FILTERING_PROMPT.format(
        image_mapping=image_zone_mapping,
        metadata_json = metadata
    )

    user_message = f"""
CRITICAL INSTRUCTIONS (MUST FOLLOW):

1. Look at each numbered circle in the image
2. REJECT any circle that is:
   - Floating in mid-air (not touching surface)
   - At the edge of surface (<5cm from edge)
   - Overlapping visible objects
   - Within 15cm of another circle (too clustered)

3. In your analysis_trace, you MUST write:
   - "Circle X: FLOATING - REJECT"
   - "Circle Y: EDGE - REJECT"
   - "Circle Z: OVERLAP - REJECT"
   
   For at least 20+ rejected circles.

4. Expected result: ~60-80% of circles should be REJECTED.
   If you mark >70% as valid, you FAILED the task.

5. DO NOT write identical analysis for all circles.
   Each circle's location is different - describe what you SEE.

Now analyze the provided images and metadata.
"""
    
    user_content_payload.append(f"User Note: {user_message}")


    print("Sending request with Image + User Text...")
    response = client.models.generate_content(
        model="gemini-2.0-flash",
        contents=user_content_payload, # <--- Updated List
        config=types.GenerateContentConfig(
            system_instruction=prompt_filled,
            response_mime_type="application/json",
            response_schema=SpotFilterSchema,
            temperature=0.5,
            max_output_tokens=18000
        )
    )

    print(response)

    print(response.parsed)



    