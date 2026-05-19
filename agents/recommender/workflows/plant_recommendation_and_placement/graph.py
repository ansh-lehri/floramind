from langgraph.graph import StateGraph, START, END
from langgraph.runtime import Runtime
from .schema import *

import nodes


def get_plant_and_placement_recommendation() -> StateGraph:

    graph = StateGraph(
        state_schema = PlantRecommendationPlacementSchema
    )

    graph.add_node(
        "perform_plant_filtering",
        nodes.perform_plant_filtering   
    )

    graph.add_node(
        "perform_spot_identification",
        nodes.perform_spot_identification   
    )

    graph.add_node(
        "perform_placement_strategy",
        nodes.perform_plant_placement_strategy   
    )

    graph.add_node(
        "perform_image_inpainting",
        nodes.perform_image_inpainting   
    )


    graph.add_edge(START, "perform_plant_filtering")
    graph.add_edge(START, "perform_spot_identification")

    graph.add_edge("perform_plant_filtering", "perform_placement_strategy")
    graph.add_edge("perform_spot_identification", "perform_placement_strategy")
    graph.add_edge("perform_placement_strategy", "perform_image_inpainting")

    graph.add_edge("perform_image_inpainting", END)

    return graph.compile() 
