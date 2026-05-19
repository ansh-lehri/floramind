import copy
from recommender.data_schemas_enums.user_schema import ZoneRequest, DetectedSurface
from recommender.subagents.design_engine.schema import DesignEngineSchema
from typing import TypedDict, Optional
# Assuming you have imported your ZoneRequest schema here
# from schemas import ZoneRequest 


# 2. The Dispatcher Node
def dispatcher_node(
        state: DesignEngineSchema
    ):
    """
    Splits the incoming ZoneRequest into macro and micro requests 
    based on the 'is_macro_surface' flag of its primary_surfaces.
    """
    original_request: ZoneRequest = state.zone_info
    
    # Safety Check: If there's no request or no surfaces, return Nones
    if not original_request or not original_request.spatial_geometry or not original_request.spatial_geometry.primary_surfaces:
        return {
            "macro_zone_request": None, 
            "micro_zone_request": None
        }

    macro_surfaces = []
    micro_surfaces = []

    # 1. Sort the surfaces into the two buckets
    for surface in original_request.spatial_geometry.primary_surfaces:
        if surface.is_macro_surface is True:
            macro_surfaces.append(surface)
        else:
            micro_surfaces.append(surface)

    # 2. Build the Macro Request
    if macro_surfaces:
        # Use Pydantic's deep copy so modifying this doesn't affect the micro request
        macro_request = original_request.model_copy(deep=True) 
        macro_request.spatial_geometry.primary_surfaces = macro_surfaces
    else:
        macro_request = None

    # 3. Build the Micro Request
    if micro_surfaces:
        micro_request = original_request.model_copy(deep=True)
        micro_request.spatial_geometry.primary_surfaces = micro_surfaces
    else:
        micro_request = None

    # 4. Update the LangGraph State
    return {
        "macro_zone_info": macro_request,
        "micro_zone_info": micro_request
    }