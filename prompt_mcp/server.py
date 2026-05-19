from app import mcp
from prompts.dev.user_preference_extractor.v1 import get_user_preference_extractor_sys_prompt
from prompts.dev.image_analysis.v1 import get_image_analysis_sys_prompt
from prompts.dev.pot_plant_recommendation.v1 import get_pot_plant_recommendation_sys_prompt, get_pot_plant_recommendation_user_prompt
from prompts.dev.conversation_classification.v1 import get_conversation_classification_sys_prompt, get_conversation_classification_user_prompt
# mcp = FastMCP(
#     name = "Prompts Server"
# )

if __name__ == "__main__":
    #mcp.run()
    mcp.run(transport="streamable-http",port=9001)