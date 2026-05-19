from recommender.data_schemas_enums.user_preference_schema import ExtractionResult
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, ImageAnalysis
from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from langgraph.runtime import Runtime
from typing import Dict, Any
from PIL import Image
from dataclasses import asdict
import io, base64
from langchain_core.messages import HumanMessage 

# def encode_image_to_base64(image: Image.Image) -> str:
#     buffered = io.BytesIO()
#     # Ensure we save as JPEG for consistency
#     image.convert("RGB").save(buffered, format="JPEG")
#     img_str = base64.b64encode(buffered.getvalue()).decode("utf-8")
#     return img_str

def encode_image_to_base64(image: Image.Image) -> str:
    # 1. Resize the image to reduce token count
    # Max dimension 1024px is usually plenty for Gemini to see details
    max_size = (1024, 1024) 
    image.thumbnail(max_size, Image.Resampling.LANCZOS) 

    buffered = io.BytesIO()
    
    # 2. Compress the JPEG quality (reduce file size -> reduce string length -> reduce tokens)
    # Quality=85 is a good balance. Optimization=True helps further.
    image.convert("RGB").save(buffered, format="JPEG", quality=85, optimize=True)
    
    img_str = base64.b64encode(buffered.getvalue()).decode("utf-8")
    return img_str


def _get_llm_content(query: str, images: Dict[str, Any]):

    content = []
    if query != "":
        content.append(
            {
                "type": "text", "text": query
            }
        )

    for image_id, image_bytes in images.items():
        content.append(
            {
                "type": "image_url",
                "image_url": f"data:image/jpeg;base64,{image_bytes}"
            }
        )
        content.append(
            {
                "type": "text",
                "text": f"[Image {image_id}]"
            }
        )
    return [HumanMessage(content=content)]
    return content


async def extract_user_preference(
        state: PlantRecommenderInputSchema,
        runtime: Runtime[ContextSchema]
) -> PlantRecommenderInputSchema:
    
    query = state.user_query
    images = state.images
    llm_registry = runtime.context["llm_registry"]
    mcp_client = runtime.context["mcp_client"]

    system_prompt = await mcp_client.get_prompt(
        prompt_name = "image_analysis_sys_prompt",
        #mcp_server_name = "aesthetic_plant_recommender"
    )

    llm_chain = await llm_registry.get_llm_chain_client(
        llm_client = ((await llm_registry.get_llm(
            {
                "model_provider": "gemini",
                "model_name": "gemini-2.0-flash",
                "model_interface_framework_type": "langchain",
                "temperature": 0.1,
            }
        )).llm_client).with_structured_output(ImageAnalysis),
        system_prompt = system_prompt, 
        user_prompt = "",
        output_parsers = [],
        cache_key = "plant_test_120b",
        image_support = True,
        dynamic_human_content = True
    )
    #print(llm_chain)

    llm_content = _get_llm_content(query, images)

    multi_zone_extraction_result = await llm_chain.ainvoke({
        "human_content": llm_content
    })

    return {
        "extracted_data": multi_zone_extraction_result
    }


async def main():
    from clients.llm_clients import build_llm_registry
    from mcp_client_ops import MCPClients, FastMCPClientOps, LangchainMCPClientOps

    llm_registry = await build_llm_registry()
    
    
    mcp_clients = MCPClients(config = {
            "mcpServers": {
                "aesthetic_plant_recommender": {
                    "transport": "streamable-http",
                    "url": "http://127.0.0.1:9001/mcp"
                },
            }
        })
    await mcp_clients.initialize_clients()
    fastmcp_client_ops = FastMCPClientOps(fastmcp_client = mcp_clients.fastmcp_client)

    images = {}
    image_paths = [
        # "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/dark_room.jpeg",
        #"/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/sunny_balcony.jpg",
        #"/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/dark_living.jpeg",
        # "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/bedroom.jpeg",
        # "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/Lake_view.jpg",
        # "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/kids_room_1.jpeg",
        #"/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/living_room_2.jpg",
        #"/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/living_room_3.jpeg",
        # "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/kitchen_1.jpeg",
        "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/kitchen_2.jpg"
    ]
    i = 0
    for image_path in image_paths:
        print(image_path)
        image = Image.open(image_path)
        base64_string = encode_image_to_base64(image)
        images[i] = base64_string
        i+=1
    #contents.append(image)

    resp = await extract_user_preference(
        state = PlantRecommenderInputSchema(
            user_query="",
            images = images
        ),
        runtime = Runtime(
            context = {
                "llm_registry": llm_registry,
                "mcp_client": fastmcp_client_ops
            }
        )
    )

    #print(asdict(resp['extracted_data']))
    #print(resp['extracted_data'])
    # print(type(resp['extracted_data']))

    # print("SOURCE:       ",resp["extracted_data"])
    print(resp['extracted_data'])
    return resp['extracted_data']
    #print(resp['extracted_data'].intent[0].value)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())