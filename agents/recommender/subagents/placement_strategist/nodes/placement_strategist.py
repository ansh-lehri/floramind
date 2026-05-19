from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity
from recommender.data_schemas_enums.user_schema import *
from recommender.subagents.placement_strategist.schema import PlacementStrategistSchema, RuntimeContext
from recommender.subagents.placement_strategist.utils.fetch_prompts import get_prompt
from recommender.subagents.placement_strategist.services.plant_placement import build_plant_placement_xml
from recommender.subagents.placement_strategist.ouput_parsers.plant_placement import PlantPlacementOutputParser
from recommender.subagents.placement_strategist.ouput_parsers.models import PlantPlacement, ParserError
from langgraph.runtime import Runtime
from recommender.agents.events import StrategyLlmStartEvent, StrategyLlmCompleteEvent

from typing import Any

async def get_pot_plant_placement(
        state: PlacementStrategistSchema,
        runtime: Runtime[RuntimeContext]
):  
    try:
        agent_name = runtime.context["agent_name"]
    except Exception as error:
        return {
            "error": AgentError.from_logic(
                agent_name = "",
                message = f"Error while extracting necessary connections from runtime context: {str(error)}",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.MISSING_INPUT,
                details = f"no agent name was provided."
            )
        }
    
    try:
        mcp_client = runtime.context["mcp_connection"]
        llm_registry = runtime.context["llm_registry"]
    except Exception as error:
        return {
            "error": AgentError.from_logic(
                agent_name = agent_name,
                message = f"Error while extracting necessary connections from runtime context: {str(error)}",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.MISSING_INPUT,
                details = f"mcp_connection and llm_registry are required in runtime context."
            )
        }


    event_emitter = runtime.context.get("event_emitter")

    try:
        zone_info: ZoneRequest = state.zone_info
        plants_available: dict[str, dict[Any]] = state.plants_available
        placement_slots: dict[str, dict[str, Any]] = state.placement_slots
    except Exception as error:
        return {
            "error": AgentError.from_logic(
                agent_name = agent_name,
                message = f"Error while extracting necessary information from state: {str(error)}",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.MISSING_INPUT,
                details = f"zone_info, plants_available, placement_slots are required fileds."
            )
        }
    

    # Call the MCP to get the pot plant placement prompts
    pot_plant_placement_system_prompt = await get_prompt(
        mcp_client = mcp_client,
        prompt_name = "pot_plant_recommendation_sys_prompt",
        mcp_server_name = "",
        version = "",
        agent_name = agent_name
    )

    pot_plant_placement_user_prompt = await get_prompt(
        mcp_client = mcp_client,
        prompt_name = "pot_plant_recommendation_user_prompt",
        mcp_server_name = "",
        version = "",
        agent_name = agent_name
    )
    
    if isinstance(pot_plant_placement_system_prompt, AgentError):
        return {"error": pot_plant_placement_system_prompt}
    if isinstance(pot_plant_placement_user_prompt, AgentError):
        return {"error": pot_plant_placement_user_prompt}
    
    # Build the XML for plant placement using the prompts and the extracted information
    
    plant_placement_xml = build_plant_placement_xml(
        placement_slots = placement_slots,
        zone_info = zone_info,
        plants_available = plants_available,
    )

    # Dummy Logging - Replace with actual logging

    try:
        pot_plant_placement_llm_chain = await llm_registry.get_llm_chain_client(
            llm_client = (await llm_registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-120b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.1,
                }
            )).llm_client,
            system_prompt = pot_plant_placement_system_prompt, 
            user_prompt = pot_plant_placement_user_prompt,
            output_parsers = [PlantPlacementOutputParser()],
            #cache_key = f"{current_thought['id']}_{current_round}_selected_signals"
        )
    except Exception as error:
        return {
            "error": AgentError.from_logic(
                agent_name = agent_name,
                message = f"Error while setting up LLM chain for pot plant placement: {str(error)}",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.LLM_CHAIN_SETUP_FAILED,
                details = f"Check if prompts are correctly formatted and the LLM client supports the specified model."
            )
        }
    
    slot_count = sum(len(v) for v in placement_slots.values()) if isinstance(placement_slots, dict) else 0
    if event_emitter:
        event_emitter.emit(
            StrategyLlmStartEvent(
                zone_id=zone_info.zone_id,
                slot_count=slot_count,
                plant_count=len(plants_available),
            ),
            source_node="get_pot_plant_placement",
        )

    try:
        plant_placement_response = await pot_plant_placement_llm_chain.ainvoke(
            {
                "plant_placement_input": plant_placement_xml
            }
        )
        if isinstance(plant_placement_response, ParserError):
            return {
                "error": AgentError.from_logic(
                    agent_name = agent_name,
                    message = f"LLM chain returned output that failed to parse for pot plant placement: {plant_placement_response.detail}",
                    severity = ErrorSeverity.HIGH,
                    code = ErrorCode.EXTERNAL_SERVICE_FAILED,
                    details = f"Raw LLM output: {plant_placement_response.raw_output}"
                )
            }
    except Exception as error:
        return {
            "error": AgentError.from_logic(
                agent_name = agent_name,
                message = f"Error while invoking LLM chain for pot plant placement: {str(error)}",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.EXTERNAL_SERVICE_FAILED,
                details = f"Check if the LLM service is reachable and the input is correctly formatted."
            )
        }
    
    assignments_count = len(getattr(plant_placement_response, "plant_spots", []))
    if event_emitter:
        event_emitter.emit(
            StrategyLlmCompleteEvent(zone_id=zone_info.zone_id, assignments_count=assignments_count),
            source_node="get_pot_plant_placement",
        )

    return {
        "plant_placement": plant_placement_response.model_dump()
    }

    

