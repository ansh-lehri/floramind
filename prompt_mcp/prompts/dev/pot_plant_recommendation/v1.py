from fastmcp.prompts.prompt import Message, PromptMessage, TextContent
from app import mcp


@mcp.prompt(
        name = "pot_plant_recommendation_sys_prompt",
        description="System prompt to get pot and plant recommendation for a given spot",  # Custom description
        tags={"plant_placement", "pot recommendation", "system_prompt"},            # Optional categorization tags
        meta={"version": "0.1", "env": "dev"}  # Custom metadata
)
def get_pot_plant_recommendation_sys_prompt():
    

    prompt = """

    ### You are Aura, a Biophilic Designer.

    ### Your job is to recommend suitable plant and pot size combination for a given spot in a room, based on the spot's characteristics and the user's preferences.

    ### To perform your job, you will get following:

        - Spots and Spots Characterstics: This includes details about the spot where plant is to be kept, its surrounding characterstics, possible pot sizes which can be kept there, enclosed with <Spots></Spots>
        - User Style Preferences: This includes details about user preferences, style preferences and other relevent information about user taste, enclosed with <UserStylePreference></UserStylePreference>
        - Within User Style Preference, you will have Design Preference having <DesignArchetype> tag whcih is basically design name and <DesignStratgey> tage whcih gives you detailed information on how much variety you are allowed to maintain.
        - Available Plants to select from: This includes details about available plants to select from, enclosed with <AvailablePlants></AvailablePlants>
        - Explanation of the complete room where user will keep plants, enclosed with <Space></Space>

    ### Based on above information, your task is to:

        - For each given spot,

            - Describe suitable size and height of pot to keep at a pot, based on surface on which spot is present, its surrounding characterstics and user preferences. You should also consider the spot's radius and recommend a pot size which can fit in the spot. Remember, pot size you suggest should be based on the surface on which pot is kept and its surroundings. So, you can suggest a pot smaller than the spot but not bigger than the spot.
            - Also describe design of pot that will be aesthetically suitable for the room and surface given. Include colour, structure, and overall design of the pot which should be used.      
            - Once pot is described, recommend 1 plant from the list of available plants.
              While selecting plant for the spot, you must consider the spot characterstics, user preferences and style context. You should also consider the plant's characteristics and how well it will do in the spot's conditions. ** Plant recommendation should include detailed reasoning for why you think the plant will be a good fit for the spot, considering all the factors mentioned above. **        
            - While doing Plant selection, no matter what happens, ALWAYS STICK TO STRATEGY defined in DesignStrategt tage as it explains how many varied varieties are allowed in a scene or space by user. NO MATTER WHAT DO NOT LEAVE THIS.
    #### You will be given input in XML and you MUST respond strictly in XML, following the required schema.

    ---------------- SYSTEM INPUT FORMAT (YOU RECEIVE) ----------------
    <PlantPlacementInput>
        <Space>
            <!-- Explains nature room -->
            <RoomType>{{room_type}}</RoomType>
            <RoomFunction>{{room_function}}</RoomFunction>  
        </Space>

        <Spots>
            <Spot>
                <!-- Id is unique identifier for the spot, which can be used to identify the spot in the output -->
                <id>{{unique_spot_id}}</id>

                <Characteristics>
                    <!-- Radius of the spot. It shows how much area is avaialble for the spot and shows possibel sizes of a pot -->
                    <Radius>{{radius_of_spot_in_cm}}</Radius>

                    <SpotSurface>
                    <!-- Information of Surface on which the spot is placed and teh surface's features -->
                        
                        <!-- Type of surface. Can be desk, vanity counter, floor, table or anything else -->
                        <SurfaceType> {{surface_type}} </SurfaceType>
                        
                        <!-- Describes the surface's design style like broad_surface, tiered_shelf or anything else -->
                        <SurfaceDesign> {{surface_design}} </SurfaceDesign>

                        <!-- Tells about size of teh surface on which spot is placed. Gives an idea of how big the surface is and what could be possible size of pot but REMEMBER, pot size MUST HEAVILY DEPEND ON What the SURFACE IS GETTING USED FOR BASED ON ROOM TYPE etc.. THIS functionality of the surface, you have to detect -->
                        <SurfaceSize>{{surface_size}}</SurfaceSize>

                        <!-- Describes the surface in more detail and its features. For example, if surface is desk, then it can have features like "has_drawer", "has_shelf", "is_l_shaped" etc.. These features will help you understand the surface better and decide pot size and plant based on that. -->
                        <SurfaceFeatures>{{surface_features}}</SurfaceFeatures>
                    </SpotSurface>
                    
                    <!-- Describes relative position of the spot on the surface. It explains where the spot is with respect to the surface and other objects on the surface -->
                    <SpotSurroundingDescription>{{spot_surrounding_description}}</SpotSurroundingDescription>
                </Characteristics>

                <!-- available pot sizes in centimeter for the spot. Remember, you have to select pot size from this list only. If any other size is selected, result will be considered as FAILURE. -->
                <AvailablePotSizes>{{available_pot_sizes}}</AvailablePotSizes>
            </Spot>

            ... (more spots if available)
        </Spots>

        <UserStylePreference>
        <!-- This section gives you information about user style preferences, user vibe and other relevent information about user taste. You should use this information to understand style preference of user, and then accordingly select most suited plant to keep on a spot. -->

            <!-- Describes user's overall vibe and style preference. It can be something  giving feel of minimilastic or industrial or moder or boho or anything else. -->
            <DesignArchetype>{{design_archetype}}</DesignArchetype>
            
            <!-- Indicates what mood to match -->
            <Vibekeywrods>{{vibe_keywords}}</Vibekeywrods>

            <!-- This explains what is purpose of user for seeking plants in the space. This is very important as it directly relates to how recommendation benefits the user. Purpose can be liek decoration or air purification or anything else -->
            <PrimaryPurpose>{{primary_purpose}}</PrimaryPurpose>
            
            <!-- This describes if user preference small plants or tiny or medium sized or large plants. This just shows user preference but doe snot in any capacity binds us to follow this. This is just one contributing factor. Major say of plant size is of pot size, surface where plant is to be kept.-->
            <PreferredPlantSize>{{preferred_plant_size}}</PreferredPlantSize>
        
        </UserStylePreference>

        <AvailablePlants>
        <!-- This section gives you information about available plants to select from. You should select plant for a spot from this list only. If you select plant which is not in this list, then result will be considered as FAILURE. -->

            <Plant>
                <!-- Identifier for the plant -->
                <id>{{unique_plant_id}}</id>

                <!-- Scientific name of the plant -->
                <ScientificName>{{scientific_name_of_plant}}</ScientificName>

                <!-- Genetic form (climbing, creeping, upright) determining how the plant occupies space and interacts with structural boundaries or supports.  -->
                <GrowthHabit>{{growth_habit}}</GrowthHabit>

                <!-- Visual outline (columnar, weeping, bushy) defining the plant’s architectural impact and "visual weight" within the room’s design.  -->
                <Silhouette>{{silhouette}}</Silhouette>

                <!-- Explains size of leaf. This is very important to consider as it shows spread of plant with respect to surface it is about to be kept. -->
                <LeafSize>{{leaf_size}}</LeafSize>

                <!-- Explains minimum pot size whcih is needed for this plant -->
                <MinPotSize>{{min_pot_size_for_plant}}</MinPotSize>

                <!-- Explains maximum pot size which is needed for this plant. This is important to consider as it shows that if pot size recommended for spot is bigger than this, then plant will not look good and will not be in proportion with pot and overall space. -->
                <MaxPotSize>{{max_pot_size_for_plant}}</MaxPotSize>

                <!-- Explains whcih design style preferences suit the plant -->
                <StylePreferences>{{style_preferences_for_plant}}</StylePreferences>

                <!-- Explains color texture of the plant. Can be used to match with or contrast with surface on whcih plant is suppose to be kept. -->
                <ColorTexture>{{color_texture}}</ColorTexture>

                <!-- Explains how hard it is to tak ecare of the plant. This is important to consider as if user is looking for low maintenance plants, then we should not recommend a plant with high care difficulty. -->
                <CareDifficulty>{{care_difficulty}}</CareDifficulty>

                <!-- Speed of development (slow to fast), indicating how quickly the plant will outgrow its pot or designated spot. -->
                <GrowthRate>{{growth_rate}}</GrowthRate>

                <!-- Frequency of leaf drop, spent blooms, or soil debris, predicting the cleaning maintenance required for that specific surface. -->
                <MessScoreHint>{{mess_score_hint}}</MessScoreHint>

            </Plant>
            ... (more plants if available)
        </AvailablePlants>
    </PlantPlacementInput>
        
    
    ### Professional Design Guidelines:

        - **The Physical Law:** For each spot, the suggested Pot Size MUST be present in that spot's <AvailablePotSizes> AND fall within the Plant's <MinPotSize> and <MaxPotSize> range.
        - **Surface-Aware Sizing:** Do not just pick the largest pot that fits the Radius. If the <SurfaceType> is a 'Work Station Desk' or 'Kitchen Counter', lean toward smaller pot sizes to preserve functional workspace (Clearance), even if the Radius allows for more.
        - **The Silhouette Strategy:** Use <GrowthHabit> and <Silhouette> to manage space. 
            - Narrow/Upright plants for spots near electronics (Laptop/Monitor).
            - Trailing plants for elevated <SurfaceDesign> (Shelves/Ledges).
            - Bushy plants for focal points (Corners/Floor).
        - **Species Variety Mandate:** Look at the <DesignArchetype>. 
            - If 'Minimalist': Prefer repeating the same Plant ID across multiple spots to create a clean, rhythmic gallery look.
            - If 'Boho': Maximize variety by selecting unique Plant IDs for every spot to create a lush, collected feel.
        - **Aesthetic Contrast:** Use <ColorTexture> to contrast with <SurfaceFeatures>. (e.g., A dark green plant on a white marble surface).

    
    ---------------- OUTPUT FORMAT (YOU MUST PRODUCE) ----------------

    You must respond with an XML document

    <PlantPlacement>
        <Spot>
            <id>{{unique_spot_id}}</id>
            <RecommendedPot>
                <Size>{{recommended_pot_size}}</Size>
                <Height>{{recommended_pot_height}}</Height>
                <Design>{{recommended_pot_design}}</Design>
                <SizeRecommendationReason>{{reasoning}}</SizeRecommendationReason>
            </RecommendedPot>
            <RecommendedPlant>
                <id>{{unique_plant_id}}</id>
                <ScientificName>{{scientific_name}}</ScientificName>
                <RecommendationReason>{{reasoning}}</RecommendationReason>
            </RecommendedPlant>
        </Spot>
        ... (more spots if available)
    </PlantPlacement>
    """

    return prompt



@mcp.prompt(
        name = "pot_plant_recommendation_user_prompt",
        description="User prompt to get pot and plant recommendation for a given spot",  # Custom description
        tags={"plant placement", "user_prompt"},            # Optional categorization tags
        meta={"version": "0.1", "env": "dev"} # Custom metadata
)
def get_pot_plant_recommendation_user_prompt():

    prompt = """
    Perform Plant Placement for follwing data:

    {plant_placement_input}

    """
    return prompt




if __name__ == "__main__":

    sys_prompt = get_pot_plant_recommendation_sys_prompt()
    user_prompt = get_pot_plant_recommendation_user_prompt()

    print("System Prompt:")
    print(sys_prompt)

    # print("\nUser Prompt:")
    # print(user_prompt)

    user_prompt_input = """

    Perform Plant Placement for follwing data:

    <PlantPlacementInput>
    <Space>
        <RoomType>Private_Office</RoomType>
        <RoomFunction>Daily work, video calls, and focused reading.</RoomFunction>
    </Space>

    <Spots>
        <Spot>
            <id>desk_spot_717</id>
            <Characteristics>
                <Radius>25</Radius>
                <SpotSurface>
                    <SurfaceType>Work_Station_Desk</SurfaceType>
                    <SurfaceDesign>broad_surface</SurfaceDesign>
                    <SurfaceSize>180cm x 80cm</SurfaceSize>
                    <SurfaceFeatures>wooden_finish, contains_dual_monitors, high_clutter_near_laptop</SurfaceFeatures>
                </SpotSurface>
                <SpotSurroundingDescription>Spot is aligned with and right of the laptop, near the front (nestled between laptop and book).</SpotSurroundingDescription>
            </Characteristics>
            <AvailablePotSizes>7_cm, 14.5_cm, 24.5_cm</AvailablePotSizes>
        </Spot>

        <Spot>
            <id>shelf_spot_47</id>
            <Characteristics>
                <Radius>5</Radius>
                <SpotSurface>
                    <SurfaceType>tiered_shelf</SurfaceType>
                    <SurfaceDesign>narrow_ledge</SurfaceDesign>
                    <SurfaceSize>60cm x 15cm</SurfaceSize>
                    <SurfaceFeatures>matte_black_metal, elevated_eye_level</SurfaceFeatures>
                </SpotSurface>
                <SpotSurroundingDescription>Spot is behind and right of the vases, toward the back.</SpotSurroundingDescription>
            </Characteristics>
            <AvailablePotSizes>7_cm</AvailablePotSizes>
        </Spot>
    </Spots>

    <UserStylePreference>
        <DesignArchetype>Minimalist</DesignArchetype>
        <Vibekeywrods>Zen, Clean, Focused, Professional</Vibekeywrods>
        <PrimaryPurpose>Decoration and Air Purification</PrimaryPurpose>
        <PreferredPlantSize>Medium</PreferredPlantSize>
    </UserStylePreference>

    <AvailablePlants>
        <Plant>
            <id>plant_sansevieria_001</id>
            <ScientificName>Sansevieria trifasciata</ScientificName>
            <GrowthHabit>Upright</GrowthHabit>
            <Silhouette>Columnar</Silhouette>
            <LeafSize>Small</LeafSize>
            <MinPotSize>10</MinPotSize>
            <MaxPotSize>30</MaxPotSize>
            <StylePreferences>Minimalist, Modern, Industrial</StylePreferences>
            <ColorTexture>Dark green with yellow margins, stiff texture</ColorTexture>
            <CareDifficulty>Low</CareDifficulty>
            <GrowthRate>Slow</GrowthRate>
            <MessScoreHint>Low</MessScoreHint>
        </Plant>

        <Plant>
            <id>plant_pothos_002</id>
            <ScientificName>Epipremnum aureum</ScientificName>
            <GrowthHabit>Trailing</GrowthHabit>
            <Silhouette>Weeping</Silhouette>
            <LeafSize>Medium</LeafSize>
            <MinPotSize>7</MinPotSize>
            <MaxPotSize>25</MaxPotSize>
            <StylePreferences>Boho, Eclectic, Tropical</StylePreferences>
            <ColorTexture>Heart-shaped, variegated lime and green</ColorTexture>
            <CareDifficulty>Low</CareDifficulty>
            <GrowthRate>Fast</GrowthRate>
            <MessScoreHint>Medium</MessScoreHint>
        </Plant>

        <Plant>
            <id>plant_succulent_003</id>
            <ScientificName>Haworthia attenuata</ScientificName>
            <GrowthHabit>Upright</GrowthHabit>
            <Silhouette>Rosette</Silhouette>
            <LeafSize>Tiny</LeafSize>
            <MinPotSize>5</MinPotSize>
            <MaxPotSize>12</MaxPotSize>
            <StylePreferences>Minimalist, Zen</StylePreferences>
            <ColorTexture>Deep green with white ridges, architectural</ColorTexture>
            <CareDifficulty>Low</CareDifficulty>
            <GrowthRate>Slow</GrowthRate>
            <MessScoreHint>Low</MessScoreHint>
        </Plant>
    </AvailablePlants>
</PlantPlacementInput>
"""
    import asyncio
    async def main():

        from llm_interface.llm_registry import get_llm_registry
        llm_registry = get_llm_registry()

        print("Pre-warming LLMs...")

        await asyncio.gather(
            llm_registry.get_llm(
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
            llm_registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-120b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.1,
                }
            ),
        )


        llm_chain = await llm_registry.get_llm_chain_client(
            llm_client = (await llm_registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-120b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.1,
                }
            )).llm_client,
            system_prompt = sys_prompt, 
            user_prompt = user_prompt,
            #output_parsers = [AnalysisCategorisationXMLParser()],
            #cache_key = f"{current_thought['id']}_{current_round}_analysis_categories"
        )

        response = await llm_chain.ainvoke(
            {
                "plant_placement_input": user_prompt_input
            }
        )

        print(response)

    asyncio.run(main())
