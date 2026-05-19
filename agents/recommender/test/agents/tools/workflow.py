# test_tool_harness.py
import asyncio
from langgraph.graph import StateGraph, MessagesState, START
from langgraph.prebuilt import ToolNode
from langchain_core.messages import HumanMessage
from typing import TypedDict, Any
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.agents.tools.plant_recommendation_and_placement import run_full_plant_recommendation_pipeline
from recommender.agents.supervisor.state import SupervisorState, WorldModel, InteractionState, ExecutionMetadata, SessionContext
from recommender.graph_schema import ImageSchema, Image
from recommender.data_schemas_enums.user_schema import *

from mcp_client_ops import MCPClients, FastMCPClientOps, LangchainMCPClientOps
from llm_interface.llm_registry import get_llm_registry

# # --- Minimal state that mirrors your supervisor state ---
class TestState(MessagesState):
    world_model: WorldModel
    interaction: InteractionState
    session: Any  # your session schema

# # --- Build a minimal graph with just the ToolNode ---

tools = [run_full_plant_recommendation_pipeline]
tool_node = ToolNode(tools)

graph = StateGraph(SupervisorState)
graph.add_node("tools", tool_node)
graph.add_edge(START, "tools")
app = graph.compile()


if __name__ == "__main__":

    from langchain_core.messages import AIMessage
    import uuid

    async def test():

        import mysql.connector

        tool_call_id = str(uuid.uuid4())

        mcp_clients = MCPClients(config = {
            "mcpServers": {
                "prompts_server": {
                    "transport": "streamable-http",
                    "url": "http://127.0.0.1:9001/mcp"
                }
            }
        })
        await mcp_clients.initialize_clients()

    # fastmcp_client_ops = FastMCPClientOps(fastmcp_client = mcp_clients.fastmcp_client)

    #await mcp_clients.initialize_clients()

        fastmcp_client_ops = FastMCPClientOps(fastmcp_client = mcp_clients.fastmcp_client)
    


        registry = get_llm_registry()

        print("Pre-warming LLMs...")

        await asyncio.gather(
            registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-20b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.7,
                    "streaming": True,
                    "tool_calling": True,
                    "tools": []
                }
            ),
            registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-120b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.1,
                }
            ),
        )

        db_config = {
            "host": "localhost",
            "user": "root",
            "password": "Lehri@525",
            "database": "plant_recommendation"
        }

        connection = mysql.connector.connect(**db_config)

        # Simulate the AIMessage the supervisor would emit
        ai_message = AIMessage(
            content="",
            tool_calls=[{
                "id": tool_call_id,
                "name": "run_full_plant_recommendation_pipeline",
                "args": {
                    "user_query": "suggest plants for my living room corner"
                }
            }]
        )

        # Build your minimal but realistic world_model
        test_state = {
            "messages": [ai_message],
            "world_model": WorldModel(
                current_extraction={'analysis_trace': 'I0: type=indoor, furniture=[desk, chair, shelves, cabinets], windows=1 large, light=bright, notes=[city view], surface_objects={desk: [laptop, book, cup, paper], shelves: [books, vases, decorative objects, small plant], cabinets: [], floor: []}.\n\nTEXT ANALYSIS:\nThe user wants plant suggestions for the room.\n\nENTITY RESOLUTION & LINKING:\n*   Image Entities:\n    *   I0 = {coarse_type=office, location_clues=city view, light_clues=bright, size_clues=standard, usage_clues=work, unique_items=[desk, shelves]}\n*   Text Entities:\n    *   T1 = {coarse_type=room, location_clues=none, light_clues=none, size_clues=none, usage_clues=none, unique_items=none}\n*   Similarity Matrix:\n    *   T1 (room) vs I0 (office image, bright) => MEDIUM MATCH (type+light match)\n*   Assignment:\n    *   Assign I0 to T1.\n\nSUPREME COURT LOGIC:\nNo conflicts detected.\n\nOBJECT DETECTION ON SURFACES:\nDesk: laptop, book, cup, paper\nShelves: books, vases, decorative objects, small plant\nCabinets: None\nFloor: None', 'intent': ['recommendation'], 'reasoning': 'The user wants plant suggestions for the room in the image. The image shows an office with a desk, shelves, and cabinets. The lighting is bright. I will suggest plants that are suitable for an office environment with bright light.', 'global_constraints': None, 'zones': [{'zone_id': 'office_1', 'user_label': 'room', 'linked_image_index': 0, 'source_type': 'linked_match', 'space_context': {'room_label': 'Private_Office', 'room_scale': 'standard', 'layout_shape': None}, 'spatial_geometry': {'primary_surfaces': [{'surface_name': 'desk', 'archetype': 'broad_surface', 'surface_size_cm': 200.0, 'surface_features': 'black and wood finish', 'surface_objects': [{'object_name': 'laptop', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'book', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'cup', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'paper', 'clearance_type': 'RADIAL', 'is_anchor': False}], 'is_macro_surface': False, 'pot_size_ranking': ['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], 'pot_style_and_structure_description': 'A sleek, minimalist ceramic pot in a neutral color like white or gray would complement the modern design of the desk. The pot should have clean lines and a simple shape to avoid cluttering the workspace.', 'number_of_plants_possible_to_keep': 1, 'reason_for_plant_count': 'The desk already has a laptop, book, cup, and paper on it, so there is limited space for plants. A small pot would be the most suitable option.', 'group_id': None}, {'surface_name': 'shelves', 'archetype': 'tiered_shelf', 'surface_size_cm': 50.0, 'surface_features': 'wood and black finish', 'surface_objects': [{'object_name': 'books', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'vases', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'decorative objects', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'small plant', 'clearance_type': 'RADIAL', 'is_anchor': False}], 'is_macro_surface': False, 'pot_size_ranking': ['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], 'pot_style_and_structure_description': 'A set of small, decorative pots in varying heights and textures would add visual interest to the shelves. Consider using terracotta, ceramic, or metal pots in earthy tones or metallic finishes.', 'number_of_plants_possible_to_keep': 2, 'reason_for_plant_count': 'The shelves already have books, vases, and decorative objects on them, but there is still some space for a few small plants. The existing plant can be complemented with 2 more plants.', 'group_id': None}], 'surface_materials': ['wood', 'laminate'], 'primary_micro_zones': [], 'has_free_floor_space': 'yes', 'object_refs': ['desk', 'chair', 'shelves', 'cabinets'], 'anchor_points': []}, 'light_context': {'natural_vs_artificial': 'string', 'direct_indirect': 'indirect', 'brightness_level': 'High', 'hours_of_direct_sun': '1_3_hours', 'light_direction': 'string', 'shadow_hardness': 'string', 'glare_risk': 'string'}, 'zone_environment': {'environment_type': 'indoor', 'humidity_hints': 'average', 'wind_exposure_hints': None}, 'zone_purpose': 'work', 'usage_context': {'primary_purpose': 'aesthetic', 'secondary_purposes': [], 'room_function': 'string'}, 'style_context': {'design_archetype': 'modern', 'current_style_tags': [], 'target_style_tags': [], 'dominant_palette': [], 'clutter_level_current': 'string', 'desired_clutter_level': 'string', 'vibe_keywords': []}, 'plant_preferences': {'plant_size_preference': 'desktop', 'leaf_size_preference': 'string', 'growth_habit_preference': 'string', 'flowering_preference': 'string', 'fragrance_preference': None, 'plant_aesthetic_preference': 'string', 'user_prefered_plants': []}, 'zone_safety': None, 'quantity_preference': None}]},   # valid MultiZoneExtractionResult dict
                images={
                    0: ImageSchema(
                        original_image = ImageRecord(
                            image_id = "uimage_1",
                            image_path = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/office_table_1.jpg"
                        ),
                        depth_image = ImageRecord(
                            image_id = "uimage_depth_1",
                            image_path = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/replicate-prediction-37s2xmwyhsrga0cwazcv4pnejm.png"
                        )
                    )
                },
                zones_surface_objects_bbox = {'room_1': {"Det-0": {"x0": 23.131763458251953, "y0": 529.7791137695312, "x1": 1197.204833984375, "y1": 1123.523681640625, "score": 0.8293227553367615, "cls": "desk"}, "Det-1": {"x0": 667.9012451171875, "y0": 556.9913940429688, "x1": 809.3168334960938, "y1": 664.8206787109375, "score": 0.715122401714325, "cls": "laptop"}, "Det-2": {"x0": 2.083547592163086, "y0": 0.0, "x1": 679.4085693359375, "y1": 651.4979858398438, "score": 0.38512441515922546, "cls": "shelves"}, "Det-3": {"x0": 229.8038330078125, "y0": 201.81838989257812, "x1": 299.238037109375, "y1": 300.400390625, "score": 0.3714590072631836, "cls": "vases"}, "Det-4": {"x0": 233.95578002929688, "y0": 226.9346160888672, "x1": 265.8245849609375, "y1": 299.25079345703125, "score": 0.3559720814228058, "cls": "vases"}, "Det-5": {"x0": 868.5676879882812, "y0": 562.666015625, "x1": 966.55224609375, "y1": 612.1785888671875, "score": 0.34014713764190674, "cls": "book"}, "Det-6": {"x0": 264.2125549316406, "y0": 204.1562042236328, "x1": 294.5030212402344, "y1": 295.7481384277344, "score": 0.218978613615036, "cls": "vases"}, "Det-7": {"x0": 421.33221435546875, "y0": 0.2287125438451767, "x1": 668.96728515625, "y1": 96.27630615234375, "score": 0.20749685168266296, "cls": "shelves"}, "Det-8": {"x0": 546.434326171875, "y0": 752.7713012695312, "x1": 662.5526733398438, "y1": 803.205810546875, "score": 0.17842403054237366, "cls": "paper"}, "Det-9": {"x0": 583.4776611328125, "y0": 645.2241821289062, "x1": 614.969970703125, "y1": 672.9456176757812, "score": 0.11669931560754776, "cls": "cup"}, "Det-10": {"x0": 264.907958984375, "y0": 258.14190673828125, "x1": 298.4825744628906, "y1": 297.13287353515625, "score": 0.10931063443422318, "cls": "vases"}, "Det-11": {"x0": 276.843994140625, "y0": 324.20001220703125, "x1": 301.09674072265625, "y1": 386.9151916503906, "score": 0.10090363025665283, "cls": "vases"}, "Det-12": {"x0": 276.0154724121094, "y0": 530.9473266601562, "x1": 1190.6754150390625, "y1": 883.2484741210938, "score": 0.09215111285448074, "cls": "desk"}, "Det-13": {"x0": 331.0343322753906, "y0": 206.7395477294922, "x1": 397.1312561035156, "y1": 284.0892639160156, "score": 0.0748182162642479, "cls": "book"}, "Det-14": {"x0": 188.41799926757812, "y0": 669.8993530273438, "x1": 300.06005859375, "y1": 726.4354858398438, "score": 0.07440812140703201, "cls": "book"}, "Det-15": {"x0": 1133.9185791015625, "y0": 368.5560302734375, "x1": 1198.9603271484375, "y1": 476.87542724609375, "score": 0.07185101509094238, "cls": "shelves"}, "Det-16": {"x0": 582.4578247070312, "y0": 23.251768112182617, "x1": 627.4371948242188, "y1": 72.810546875, "score": 0.0689905658364296, "cls": "vases"}, "Det-17": {"x0": 219.16943359375, "y0": 128.2917022705078, "x1": 673.6700439453125, "y1": 308.0089111328125, "score": 0.06762184202671051, "cls": "shelves"}, "Det-18": {"x0": 395.7933349609375, "y0": 282.21600341796875, "x1": 450.31201171875, "y1": 340.6396789550781, "score": 0.0646950826048851, "cls": "small plant"}, "Det-19": {"x0": 582.2216796875, "y0": 265.39727783203125, "x1": 663.1257934570312, "y1": 329.9823303222656, "score": 0.06009785085916519, "cls": "book"}, "Det-20": {"x0": 227.22694396972656, "y0": 260.3381042480469, "x1": 530.8160400390625, "y1": 400.398681640625, "score": 0.05901992693543434, "cls": "vases"}, "Det-21": {"x0": 488.68682861328125, "y0": 18.69420623779297, "x1": 633.92919921875, "y1": 81.3895492553711, "score": 0.05850737541913986, "cls": "vases"}, "Det-22": {"x0": 271.6256103515625, "y0": 316.1140441894531, "x1": 316.5871887207031, "y1": 389.67181396484375, "score": 0.05847003683447838, "cls": "vases"}, "Det-23": {"x0": 271.9002990722656, "y0": 132.97987365722656, "x1": 666.760009765625, "y1": 202.7373046875, "score": 0.05547704920172691, "cls": "shelves"}, "Det-24": {"x0": 372.599853515625, "y0": 332.0623779296875, "x1": 453.8243408203125, "y1": 364.8603820800781, "score": 0.054332491010427475, "cls": "book"}, "Det-25": {"x0": 218.33070373535156, "y0": 236.50045776367188, "x1": 578.1046142578125, "y1": 322.93817138671875, "score": 0.05398423224687576, "cls": "shelves"}, "Det-26": {"x0": 2.024545192718506, "y0": 0.0, "x1": 695.8666381835938, "y1": 31.146785736083984, "score": 0.05083653703331947, "cls": "shelves"}}}
            ),
            "interaction": InteractionState(
                current_zone = {'zone_id': 'room_1', 'user_label': 'room', 'linked_image_index': 0, 'source_type': 'linked_match', 'space_context': {'room_label': 'Private_Office', 'room_scale': 'standard', 'layout_shape': None}, 'spatial_geometry': {'primary_surfaces': [{'surface_name': 'desk', 'archetype': 'broad_surface', 'surface_size_cm': 200.0, 'surface_features': 'black and wood finish', 'surface_objects': [{'object_name': 'laptop', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'book', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'cup', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'paper', 'clearance_type': 'RADIAL', 'is_anchor': False}], 'is_macro_surface': False, 'pot_size_ranking': ['14.5_cm', '7_cm', '24.5_cm', '34.5_cm', '40_cm'], 'pot_style_and_structure_description': 'A sleek, minimalist ceramic pot in a neutral color like white or gray would complement the modern design of the desk. The pot should have a clean, simple shape without excessive ornamentation.', 'number_of_plants_possible_to_keep': 1, 'reason_for_plant_count': 'The desk has a few items on it, so there is space for one small plant pot.', 'group_id': None}, {'surface_name': 'shelves', 'archetype': 'tiered_shelf', 'surface_size_cm': 50.0, 'surface_features': 'wood and black finish', 'surface_objects': [{'object_name': 'books', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'vases', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'decorative objects', 'clearance_type': 'RADIAL', 'is_anchor': False}, {'object_name': 'small plant', 'clearance_type': 'RADIAL', 'is_anchor': False}], 'is_macro_surface': False, 'pot_size_ranking': ['7_cm', '14.5_cm', '24.5_cm', '34.5_cm', '40_cm'], 'pot_style_and_structure_description': 'A set of small, decorative pots in varying heights and textures would add visual interest to the shelves. The pots could be made of ceramic, terracotta, or metal, and should complement the colors and materials of the shelves and the surrounding decor.', 'number_of_plants_possible_to_keep': 2, 'reason_for_plant_count': 'The shelves have some items on them, but there is space for a few small plant pots.', 'group_id': None}], 'surface_materials': ['wood', 'laminate'], 'primary_micro_zones': [], 'has_free_floor_space': 'yes', 'object_refs': ['desk', 'chair', 'shelves', 'cabinets'], 'anchor_points': []}, 'light_context': {'natural_vs_artificial': 'string', 'direct_indirect': 'indirect', 'brightness_level': 'High', 'hours_of_direct_sun': '1_3_hours', 'light_direction': 'string', 'shadow_hardness': 'string', 'glare_risk': 'string'}, 'zone_environment': {'environment_type': 'indoor', 'humidity_hints': 'average', 'wind_exposure_hints': None}, 'zone_purpose': 'work', 'usage_context': {'primary_purpose': 'aesthetic', 'secondary_purposes': [], 'room_function': 'string'}, 'style_context': {'design_archetype': 'modern', 'current_style_tags': [], 'target_style_tags': [], 'dominant_palette': [], 'clutter_level_current': 'string', 'desired_clutter_level': 'string', 'vibe_keywords': []}, 'plant_preferences': {'plant_size_preference': 'desktop', 'leaf_size_preference': 'string', 'growth_habit_preference': 'string', 'flowering_preference': 'string', 'fragrance_preference': 'unscented', 'plant_aesthetic_preference': 'string', 'user_prefered_plants': []}, 'zone_safety': {'placement_constraints': []}, 'quantity_preference': {'plant_count_preference': 3}}
            ),
            "session": SessionContext(
                user_id = "U1"
            ),
            "metadata": ExecutionMetadata()
        }

        #print("TEST SATTAAAA: : : : : :     ",test_state)
        result = await app.ainvoke(
            test_state,
            context = {
                "agent_name": "placement_strategist",
                "db_connection": connection,
                "mcp_connection": fastmcp_client_ops,
                "llm_registry": registry,
            }
        )

        # Check what came back
        for msg in result["messages"]:
            print(type(msg).__name__, "→", msg.content)
    
        print("Updated world_model:", result.get("world_model"))

    asyncio.run(test())



# a = ZoneRequest(
#         zone_id="office_1",
#         user_label="office",
#         linked_image_index=0,
#         source_type=ZoneSourceType.LINKED_MATCH,

#         space_context=SpaceContext(
#             room_label="Private_Office",
#             room_scale="standard",
#             layout_shape=None
#         ),

#         spatial_geometry=SpatialGeometry(
#             primary_surfaces=[
#                 DetectedSurface(
#                     surface_name="desk",
#                     archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
#                     surface_size_cm=200.0,
#                     surface_features="black and wood finish",
#                     surface_objects=[
#                         "laptop",
#                         "book",
#                         "cup",
#                         "paper"
#                     ],
#                     pot_size_ranking=[
#                         "INDOOR_7_cm",
#                         "INDOOR_14.5_cm",
#                         "INDOOR_24.5_cm",
#                         "INDOOR_34.5_cm",
#                         "INDOOR_40_cm"
#                     ],
#                     group_id=None
#                 ),
#                 DetectedSurface(
#                     surface_name="shelves",
#                     archetype=SurfaceArchetypeEnum.TIERED_SHELF,
#                     surface_size_cm=50.0,
#                     surface_features="wood and black finish",
#                     surface_objects=[
#                         "books",
#                         "vases",
#                         "decorative objects"
#                     ],
#                     pot_size_ranking=[
#                         "INDOOR_7_cm",
#                         "INDOOR_14.5_cm",
#                         "INDOOR_24.5_cm",
#                         "INDOOR_34.5_cm",
#                         "INDOOR_40_cm"
#                     ],
#                     group_id=None
#                 ),
#                 DetectedSurface(
#                     surface_name="cabinets",
#                     archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
#                     surface_size_cm=60.0,
#                     surface_features="wood finish",
#                     surface_objects=[
#                         "books"
#                     ],
#                     pot_size_ranking=[
#                         "INDOOR_7_cm",
#                         "INDOOR_14.5_cm",
#                         "INDOOR_24.5_cm",
#                         "INDOOR_34.5_cm",
#                         "INDOOR_40_cm"
#                     ],
#                     group_id=None
#                 )
#             ],
#             surface_materials=[
#                 "wood",
#                 "laminate"
#             ],
#             primary_micro_zones=[],
#             has_free_floor_space=FloorSpaceEnum.AVAILABLE,
#             object_refs=[
#                 "desk",
#                 "chair",
#                 "shelves",
#                 "cabinets"
#             ],
#             anchor_points=[]
#         )
# )



# a = ZoneRequest(
#     zone_id="room_1",
#     user_label="room",
#     linked_image_index=0,
#     source_type=ZoneSourceType.LINKED_MATCH,

#     space_context=SpaceContext(
#         room_label="Private_Office",
#         room_scale="standard",
#         layout_shape=None
#     ),

#     spatial_geometry=SpatialGeometry(
#         primary_surfaces=[
#             DetectedSurface(
#                 surface_name="desk",
#                 archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
#                 surface_size_cm=200.0,
#                 surface_features="black and wood finish",
#                 surface_objects=[
#                     PhysicalObstacle(
#                         object_name="laptop",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     ),
#                     PhysicalObstacle(
#                         object_name="book",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     ),
#                     PhysicalObstacle(
#                         object_name="cup",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     ),
#                     PhysicalObstacle(
#                         object_name="paper",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     )
#                 ],
#                 is_macro_surface=False,
#                 pot_size_ranking=[
#                     "14.5_cm",
#                     "7_cm",
#                     "24.5_cm",
#                     "34.5_cm",
#                     "40_cm"
#                 ],
#                 pot_style_and_structure_description="A sleek, minimalist ceramic pot in a neutral color like white or gray would complement the modern design of the desk. The pot should have a clean, simple shape without excessive ornamentation.",
#                 number_of_plants_possible_to_keep=1,
#                 reason_for_plant_count="The desk has a few items on it, so there is space for one small plant pot.",
#                 group_id=None
#             ),
#             DetectedSurface(
#                 surface_name="shelves",
#                 archetype=SurfaceArchetypeEnum.TIERED_SHELF,
#                 surface_size_cm=50.0,
#                 surface_features="wood and black finish",
#                 surface_objects=[
#                     PhysicalObstacle(
#                         object_name="books",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     ),
#                     PhysicalObstacle(
#                         object_name="vases",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     ),
#                     PhysicalObstacle(
#                         object_name="decorative objects",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     ),
#                     PhysicalObstacle(
#                         object_name="small plant",
#                         clearance_type="RADIAL",
#                         is_anchor=False
#                     )
#                 ],
#                 is_macro_surface=False,
#                 pot_size_ranking=[
#                     "7_cm",
#                     "14.5_cm",
#                     "24.5_cm",
#                     "34.5_cm",
#                     "40_cm"
#                 ],
#                 pot_style_and_structure_description="A set of small, decorative pots in varying heights and textures would add visual interest to the shelves. The pots could be made of ceramic, terracotta, or metal, and should complement the colors and materials of the shelves and the surrounding decor.",
#                 number_of_plants_possible_to_keep=2,
#                 reason_for_plant_count="The shelves have some items on them, but there is space for a few small plant pots.",
#                 group_id=None
#             )
#         ],
#         surface_materials=[
#             "wood",
#             "laminate"
#         ],
#         primary_micro_zones=[],
#         has_free_floor_space=FloorSpaceEnum.AVAILABLE,
#         object_refs=[
#             "desk",
#             "chair",
#             "shelves",
#             "cabinets"
#         ],
#         anchor_points=[]
#     ),

#     light_context=LightContext(
#         natural_vs_artificial="string",
#         direct_indirect=DirectIndirectEnum.INDIRECT,
#         brightness_level=BrightnessEnum.HIGH,
#         hours_of_direct_sun=SunHoursEnum.MORNING,
#         light_direction="string",
#         shadow_hardness="string",
#         glare_risk="string"
#     ),

#     zone_environment=ZoneEnvironment(
#         environment_type=EnvironmentTypeEnum.INDOOR,
#         humidity_hints=HumidityEnum.AVERAGE,
#         wind_exposure_hints=None
#     ),

#     zone_purpose=ZonePurposeEnum.WORK,

#     usage_context=UsageContext(
#         primary_purpose=PrimaryPurposeEnum.DECOR,
#         secondary_purposes=[],
#         room_function="string"
#     ),

#     style_context=StyleContext(
#         design_archetype=DesignArchetypeEnum.MODERN,
#         current_style_tags=[],
#         target_style_tags=[],
#         dominant_palette=[],
#         clutter_level_current="string",
#         desired_clutter_level="string",
#         vibe_keywords=[]
#     ),

#     plant_preferences=PlantPreferences(
#         plant_size_preference=PlantSizePrefEnum.TINY,
#         leaf_size_preference="string",
#         growth_habit_preference="string",
#         flowering_preference="string",
#         fragrance_preference=FragrancePrefEnum.NO_SMELL,
#         plant_aesthetic_preference="string",
#         user_prefered_plants=[]
#     ),

#     zone_safety=ZoneSpecificSafety(
#         placement_constraints=[]
#     ),

#     quantity_preference=ZoneQuantity(
#         plant_count_preference=3
#     )
# )
# print(a.model_dump(mode="json"))