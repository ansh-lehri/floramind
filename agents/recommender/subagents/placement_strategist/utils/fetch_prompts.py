from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity
from typing import Any

async def get_prompt(
    mcp_client: Any,
    prompt_name: str,
    mcp_server_name: str = "",
    version: str = "",
    agent_name: str = "",
) -> str | AgentError:

    try:
        prompt = await mcp_client.get_prompt(
            prompt_name = prompt_name,
            mcp_server_name = mcp_server_name,
            version = version
        )
        if prompt is None or prompt.strip() == "":
            return AgentError.from_logic(
                agent_name = agent_name,
                message = f"Received empty system prompt from MCP for pot plant placement.",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.EXTERNAL_SERVICE_FAILED,
                details = f"MCP did not return a valid psystem rompt for pot plant placement."
            )
    except Exception as error:
        return {
            "error": AgentError.from_logic(
                agent_name = agent_name,
                message = f"Error while calling MCP to get the pot plant placement prompt: {str(error)}",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.EXTERNAL_SERVICE_FAILED,
                details = f"Failed to retrieve pot plant placement prompt from MCP."
            )
        }
    
    return prompt