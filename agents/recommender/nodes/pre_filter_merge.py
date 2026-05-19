from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from langgraph.runtime import Runtime

async def pre_filter_merge(
        state: PlantRecommenderInputSchema,
        runtime: Runtime[ContextSchema]
) -> PlantRecommenderInputSchema:
    user_preference = state.get("user_preference")
    location_analysis = state.get("location_analysis")
    image_analysis = state.get("image_analysis",{})
    
    final_filter = user_preference.copy()

    if location_analysis != None:
        pass

    if image_analysis != None:
        pass

    return {
        "final_filter": final_filter
    }


    # merge all of them togteher, with user_preference > image_analysis and location_analysis.
    # return to PlatRecommenderInputSchema.
    # make a new filed called final_filters something.. which is deep copy of user_preference
    # and fileds which are None there being overriden by image_analysis and location_analysis.
