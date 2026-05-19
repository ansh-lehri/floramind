from langgraph.runtime import Runtime
from recommender.subagents.design_engine.schema import DesignEngineSchema, RuntimeContext
from recommender.subagents.design_engine.constants import ARCHETYPE_BASE_SCORE_MAP, ARCHETYPE_SENSITIVITY_MAP, ROOM_FRICTION_MAP

import math

async def rank_surface_clusters(
        state: DesignEngineSchema,
        runtime: Runtime[RuntimeContext]
) -> DesignEngineSchema:
    
    surface_clusters_slots_available = state.surface_clusters_slots_available
    cluster_score_map = {}

    for cluster, surfaces_metadata in surface_clusters_slots_available.items():

        max_surface_score = -9999

        for surface, surface_metadata in surfaces_metadata.items():
            archetype = surface_metadata["archetype"]
            zone_purpose = surface_metadata["zone_purpose"]
            anchor_points = surface_metadata["anchor_points"]

            base_score = ARCHETYPE_BASE_SCORE_MAP.get(archetype, 2) # 2 is default score.. score in mid
            zone_purpose_score = ROOM_FRICTION_MAP.get(zone_purpose)
            surface_sensitivity_score = ARCHETYPE_SENSITIVITY_MAP.get(archetype, 1) #1 is default intermediate value

            penalty = zone_purpose_score * surface_sensitivity_score

            new_surface_score = base_score - penalty

            if new_surface_score > max_surface_score:
                max_surface_score = new_surface_score

        total_surfaces = len(surfaces_metadata.keys())
        cluster_density_score = math.log2(total_surfaces) if total_surfaces > 0 else 0

        cluster_score_map[cluster] = round(max_surface_score + cluster_density_score, 1)

        sorted_cluster_score_map = {k: v for k, v in sorted(cluster_score_map.items(), key=lambda item: item[1], reverse=True)}

        return {
            "cluster_rankings": sorted_cluster_score_map
        }

    


        



            