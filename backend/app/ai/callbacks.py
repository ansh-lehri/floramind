"""Callback handlers for AI streaming."""

from typing import Any, Dict, List, Optional

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.outputs import LLMResult

from app.services.stream_manager import StreamingCallback


class StreamingCallbackHandler(AsyncCallbackHandler):
    """Callback handler that bridges LangChain callbacks to our streaming system."""

    def __init__(self, callback: StreamingCallback):
        self.callback = callback
        self.token_index = 0

    async def on_llm_start(
        self,
        serialized: Dict[str, Any],
        prompts: List[str],
        **kwargs: Any,
    ) -> None:
        """Called when LLM starts processing."""
        await self.callback.emit_thinking(
            stage="generating_response",
            content="Generating response...",
        )

    async def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        """Called when LLM produces a new token."""
        await self.callback.emit_token(token, self.token_index)
        self.token_index += 1

    async def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """Called when LLM finishes processing."""
        pass

    async def on_llm_error(self, error: Exception, **kwargs: Any) -> None:
        """Called when LLM encounters an error."""
        await self.callback.emit_error(
            code="LLM_ERROR",
            message=str(error),
            recoverable=True,
        )

    async def on_tool_start(
        self,
        serialized: Dict[str, Any],
        input_str: str,
        **kwargs: Any,
    ) -> None:
        """Called when a tool starts executing."""
        tool_name = serialized.get("name", "unknown_tool")
        await self.callback.emit_tool_call(tool_name, {"input": input_str})

    async def on_tool_end(self, output: str, **kwargs: Any) -> None:
        """Called when a tool finishes executing."""
        await self.callback.emit_tool_result("tool", output[:500])

    async def on_tool_error(self, error: Exception, **kwargs: Any) -> None:
        """Called when a tool encounters an error."""
        await self.callback.emit_error(
            code="TOOL_ERROR",
            message=str(error),
            recoverable=True,
        )

    async def on_chain_start(
        self,
        serialized: Dict[str, Any],
        inputs: Dict[str, Any],
        **kwargs: Any,
    ) -> None:
        """Called when a chain starts."""
        chain_name = serialized.get("name", "chain")
        await self.callback.emit_thinking(
            stage="processing",
            content=f"Running {chain_name}...",
        )

    async def on_chain_end(self, outputs: Dict[str, Any], **kwargs: Any) -> None:
        """Called when a chain finishes."""
        pass

    async def on_chain_error(self, error: Exception, **kwargs: Any) -> None:
        """Called when a chain encounters an error."""
        await self.callback.emit_error(
            code="CHAIN_ERROR",
            message=str(error),
            recoverable=True,
        )
