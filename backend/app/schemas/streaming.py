"""Streaming event schemas."""

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from app.schemas.common import BaseSchema


class StreamEventType(str, Enum):
    """Types of streaming events."""

    THINKING = "thinking"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    TOKEN = "token"
    COMPLETE = "complete"
    ERROR = "error"


class ThinkingData(BaseSchema):
    """Data for thinking events."""

    stage: str
    content: Optional[str] = None


class ToolCallData(BaseSchema):
    """Data for tool call events."""

    tool: str
    input: Optional[dict[str, Any]] = None


class ToolResultData(BaseSchema):
    """Data for tool result events."""

    tool: str
    result: Any


class TokenData(BaseSchema):
    """Data for token streaming events."""

    content: str
    index: int = 0


class CompleteData(BaseSchema):
    """Data for completion events."""

    content: str
    intent: Optional[str] = None
    recommendations: list[dict[str, Any]] = []
    attachments: list[dict[str, Any]] = []


class ErrorData(BaseSchema):
    """Data for error events."""

    code: str
    message: str
    recoverable: bool = True


class StreamEvent(BaseSchema):
    """WebSocket streaming event."""

    type: StreamEventType
    message_id: str
    data: dict[str, Any]
    sequence: Optional[int] = None
    timestamp: datetime = datetime.utcnow()

    @classmethod
    def thinking(
        cls, message_id: str, stage: str, content: Optional[str] = None, sequence: int = 0
    ) -> "StreamEvent":
        return cls(
            type=StreamEventType.THINKING,
            message_id=message_id,
            data={"stage": stage, "content": content},
            sequence=sequence,
        )

    @classmethod
    def tool_call(
        cls, message_id: str, tool: str, input_data: Optional[dict] = None, sequence: int = 0
    ) -> "StreamEvent":
        return cls(
            type=StreamEventType.TOOL_CALL,
            message_id=message_id,
            data={"tool": tool, "input": input_data},
            sequence=sequence,
        )

    @classmethod
    def tool_result(
        cls, message_id: str, tool: str, result: Any, sequence: int = 0
    ) -> "StreamEvent":
        return cls(
            type=StreamEventType.TOOL_RESULT,
            message_id=message_id,
            data={"tool": tool, "result": result},
            sequence=sequence,
        )

    @classmethod
    def token(cls, message_id: str, content: str, index: int = 0, sequence: int = 0) -> "StreamEvent":
        return cls(
            type=StreamEventType.TOKEN,
            message_id=message_id,
            data={"content": content, "index": index},
            sequence=sequence,
        )

    @classmethod
    def complete(
        cls,
        message_id: str,
        content: str,
        intent: Optional[str] = None,
        recommendations: Optional[list] = None,
        attachments: Optional[list] = None,
        sequence: int = 0,
    ) -> "StreamEvent":
        return cls(
            type=StreamEventType.COMPLETE,
            message_id=message_id,
            data={
                "content": content,
                "intent": intent,
                "recommendations": recommendations or [],
                "attachments": attachments or [],
            },
            sequence=sequence,
        )

    @classmethod
    def error(
        cls, message_id: str, code: str, message: str, recoverable: bool = True, sequence: int = 0
    ) -> "StreamEvent":
        return cls(
            type=StreamEventType.ERROR,
            message_id=message_id,
            data={"code": code, "message": message, "recoverable": recoverable},
            sequence=sequence,
        )
