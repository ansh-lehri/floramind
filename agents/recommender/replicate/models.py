from enum import Enum
from typing import Any
from pydantic import BaseModel


class ReplicateErrorType(str, Enum):
    RATE_LIMIT       = "rate_limit"
    TIMEOUT          = "timeout"
    MODEL_ERROR      = "model_error"
    CONNECTION_ERROR = "connection_error"
    UNKNOWN          = "unknown"
    API_ERROR        = "api_error"


class ReplicateError(BaseModel):
    error_type: ReplicateErrorType
    model: str
    detail: str
    retryable: bool


class ReplicateResult(BaseModel):
    model: str
    output: Any          # raw model output (url, list, etc.)
    output_url: str      # first url extracted from output