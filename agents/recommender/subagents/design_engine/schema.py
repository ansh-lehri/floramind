from dataclasses import dataclass
from typing import Literal, Any, List, Dict, Tuple
from pydantic import BaseModel, Field
from typing_extensions import TypedDict
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, GlobalConstraints, ZoneRequest
from recommender.graph_schema import ImageSchema


class PlacementSlots(BaseModel):
    possible_areas: Dict[str, Any] | None = None# key is surface_name and value is area coord and radisu
    available_slots_per_surface: Dict[str, Any] | None = None # key is surface_name and value is list of available slots with coord and radius
    best_spots_for_placement: Dict[str, Any] | None = None

class DesignEngineSchema(BaseModel):

    user_query: str
    #user_requirements_schema: MultiZoneExtractionResult
    #user_global_constraints: GlobalConstraints
    zone_info: ZoneRequest
    macro_zone_info: ZoneRequest | None = None
    micro_zone_info: ZoneRequest | None = None
    image: ImageSchema | None = None
    objects_bboxes: dict[str, Any] | None = None
    available_surfaces_in_zone_data: List[dict[str, Any]] | None = None # dict of objects detected and their data like bbox, label, surface obejcts etc.
    micro_placement_slots: PlacementSlots | None = None
    macro_placement_slots: PlacementSlots | None = None
    placement_slots: PlacementSlots | None = None
    #zones_min_clusters_slotes_to_group_mapping: dict[str, Any] = Field(default = dict)
    #surface_clusters_slots_available: dict[str, Any] = Field(default = dict)
    #cluster_rankings: dict[str, float] = Field(default = dict)
    #images: Dict[str, ImageSchema] | None = None


class DesignEngineOutputSchema(BaseModel):
    placement_slots: PlacementSlots


class RuntimeContext(BaseModel):
    llm_registry: Any
    mcp_client: Any
    event_emitter: Any = None

    

class QualityScore(BaseModel):
    light_quality: float = Field(
        ...,
        description = "Score representing the quality of light at the spot."
    )

    space_quality: float = Field(
        ...,
        description = "Score representing the quality of space at the spot."
    )

    aesthetic_quality: float = Field(
        ...,
        description = "Score representing the aesthetic quality at the spot."
    )

class SpotSelected(BaseModel):
    
    circle_id: str = Field(
        ...,
        description = "Unique identifier for the spot (circle) selected."
    )

    coords: List[float] = Field(
        ...,
        description = "Coordinates of the selected spot on the surface."
    )

    validity_score: float = Field(
        ...,
        description = "Validity score showing how valid the filtered circle is for keeping plant on the surface"
    )

    quality_scores: QualityScore = Field(
        default = None,
        description = "quality_score of the pot, showcasing how good it is to keep a plant."
    )

    visual_notes: str = Field(default = "", description = "Observation made about teh circle.")


class SurfaceSpots(BaseModel):

    surface: str = Field(
        ...,
        description = "Name of the surface on which spots are selected."
    )

    spots_selected: List[SpotSelected] = Field(
        default = None,
        description = "List of circles/spots selected for planting on the surface."
    )



class ZoneSpots(BaseModel):
    image_index: int = Field(
        ...,
        description = "Index of the image corresponding to the zone."
    )

    selected_spots: List[SurfaceSpots] = Field(
        ...,
        description = "Map of circle_ids selected for planting on the surface."
    )

class SpotFilterSchema(BaseModel):
    analysis_trace: str = Field(
        ...,
        description = (
            "MANDATORY REASONING STEP:\n"
            "1. List out your observations of each circle for a surface."
        )
    )

    spots_in_zones: List[ZoneSpots] = Field(default = None, description = "List of Selected Spots per Zone where key is zone_id")
