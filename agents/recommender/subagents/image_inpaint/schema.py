from dataclasses import dataclass
from typing import Literal, Any, List, Dict, Tuple, Optional
from pydantic import BaseModel, Field
from typing_extensions import TypedDict
from recommender.graph_schema import ImageSchema, ImageRecord
from recommender.graph_schema import AgentError


class PotStyleDefinition(BaseModel):
    pot_description: str
    pot_base_size: int | float
    pot_height: int | float

class PlantStyleDefinition(BaseModel):
    plant_description: str
    plant_leaf_width: int | float
    plant_height: int | float
    plant_leaf_color: str = ""
    plant_style: str | list[str] = ""


class PlantPotDesignStyleDefinition(BaseModel):
    pot_style: PotStyleDefinition
    plant_style: PlantStyleDefinition


class PlantPotImageRecord(BaseModel):
    plant_pot_image: ImageSchema


class PlantImageInpaintSchema(BaseModel):

    user_image: ImageSchema
    spot_surface_metadata: Dict[tuple[int, int], Any]
    plant_inplacement_style_definitions: Dict[tuple[int, int], PlantPotDesignStyleDefinition] | None = None # key is spot_id
    plant_inplacement_images: Dict[tuple[int, int], PlantPotImageRecord] | None = None # key is spot_id
    error: Optional[AgentError] = None
    inpainted_image: ImageSchema | None = None


class PlantImageInpaintOutputSchema(BaseModel):
    user_image: ImageSchema
    error: Optional[AgentError]
    inpainted_image: ImageSchema
    

class RuntimeContext(BaseModel):
    agent_name: str
    event_emitter: Any = None




# {'desk': [{'x': 847, 'y': 717, 'radius': 25, 'zone_id': (847, 717), 'base_penalty': 3.01, 'description': 'Spot is aligned with and right of the laptop, near the front (nestled between laptop and book).'}], 'shelves': [{'x': 514, 'y': 47, 'radius': 5, 'zone_id': (514, 47), 'base_penalty': 0.0, 'description': 'Spot is behind and right of the vases, toward the back.'}]}


# {
#     (847,717): {
#         "surface": "desk",
#         "surface_size": 120,
#         "spot_description": "",
#         "radius": 25,
#     }
# }