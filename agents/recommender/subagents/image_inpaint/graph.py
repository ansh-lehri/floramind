from langgraph.graph import StateGraph, START, END
from langgraph.runtime import Runtime
from .schema import *

from recommender.subagents.image_inpaint  import nodes


def get_image_inpaint_graph() -> StateGraph:

    graph = StateGraph(
        state_schema = PlantImageInpaintSchema,
        output_schema = PlantImageInpaintOutputSchema
    )

    graph.add_node(
        "data_quality_checker",
        nodes.data_quality_checker,
        input_schema = PlantImageInpaintSchema,
        metadata = {
            "description": "Checks the quality of the input data for the image inpainting process. It verifies if all necessary fields are present and if the user image is valid. If any required information is missing or if the user image is not suitable for inpainting, it returns an error with details about the issues found.",
        }
    )

    graph.add_node(
        "inpainting",
        nodes.inpainting,
        input_schema = PlantImageInpaintSchema,
        metadata = {
            "description": "Performs image inpainting to generate new plant pot images based on the user's input image and the plant pot images retrieved. It uses advanced image processing techniques to fill in missing parts of the user's image with relevant plant pot features, creating aesthetically pleasing results that match the user's preferences."
        }
    )

    graph.add_node(
        "plant_pot_images",
        nodes.get_plant_pot_images,
        input_schema = PlantImageInpaintSchema,
        metadata = {
            "description": "Retrieves a set of plant pot images from the database that are relevant to the user's input image and preferences. It uses the user's image and any additional criteria specified in the input schema to filter and select plant pot images that are suitable for the inpainting process."
        }
    )

    # graph.add_node(
    #     "user_image",
    #     nodes.get_user_image,
    #     input_schema = PlantImageInpaintSchema,
    #     metadata = {
    #         "description": "Fetches the user's input image from the specified source and ensures it is available locally for processing. It handles different image sources (e.g., URLs, local uploads) and performs necessary validations to confirm that the image can be used for inpainting. If the image cannot be retrieved or is invalid, it returns an error with details about the issue."
    #     }
    # )

    graph.add_edge(START, "data_quality_checker")
    #graph.add_edge("data_quality_checker", "user_image")
    graph.add_edge("data_quality_checker", "plant_pot_images")
    graph.add_edge("plant_pot_images", "inpainting")
    graph.add_edge("inpainting", END)

    return graph.compile()