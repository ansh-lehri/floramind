from typing import Dict, List, Union, Optional, Any, Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from recommender.data_schemas_enums.user_preference_schema import ExtractionResult
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult
from recommender.data_schemas_enums.location_analyser_schema import LocationAnalyisSchema
from enum import Enum
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict

@dataclass
class PlantRecommenderInputSchema():

    user_query: str
    new_image_loaded: bool = field(default = False)
    images: Dict[str, Any] = field(default_factory = dict)# image_id, image
    user_preference: dict | None = field(default = None)
    location_analysis: Optional[LocationAnalyisSchema] | None = field(default = None)
    image_analysis: str | None = field(default = None)
    extracted_data: MultiZoneExtractionResult | None = field(default = None)    



class ContextSchema(TypedDict):
    fastmcp_client_ops: Any = None
    llm_registry: Any = None
    db_client: Any = None


class ImageRecord(BaseModel):
    image_id: str
    image_path: str
    image_dimension: tuple[int, int] = (0,0) # width, height
    image_base64: Any = None
    image_source: Literal["aws","gcp","local"] = "local"
    image_hash: Any = None
    image_analysed: bool = False
    #image_analysis_matrix_dimesnion: tuple[int, int] = (1000,1000) # width, height
    #compressed_image_path: str | None = None
    # image_base64: Any = None
    # image_original_dimensions: dict[str, Any] = {}
    # image_current_dimensions: dict[str, Any] = {}
    # bounding_box_coordinates_sequence: tuple[str, str, str, str] = ("ymin","xmin","ymax","xmax")
    # image_source: Literal["aws","gcp","local"] = "local"



class ImageSchema(BaseModel):
    
    original_image: ImageRecord
    depth_image: ImageRecord | None = None
    mask_image: ImageRecord | None = None
    compressed_image: ImageRecord | None = None


class ErrorSeverity(str, Enum):
    LOW = "low"           # degraded result, can continue
    MEDIUM = "medium"     # partial failure, orchestrator decides
    HIGH = "high"         # agent failed, needs intervention
    FATAL = "fatal"       # abort the graph

class ErrorCode(str, Enum):
    # General
    UNKNOWN = "unknown"
    TIMEOUT = "timeout"
    VALIDATION_FAILED = "validation_failed"
    LLM_CALL_FAILED = "llm_call_failed"
    PARSING_FAILED = "parsing_failed"
    MISSING_INPUT = "missing_input"
    EXTERNAL_SERVICE_FAILED = "external_service_failed"
    LLM_CHAIN_SETUP_FAILED = "llm_chain_setup_failed"
    LLM_OUTPUT_PARSE_FAILED = "llm_output_parse_failed"
    # Extend per agent by subclassing this enum or just using raw strings

class AgentError(BaseModel):
    agent_name: str
    code: str                          # use ErrorCode or any custom string
    message: str
    severity: ErrorSeverity = ErrorSeverity.HIGH
    recoverable: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    traceback: Optional[str] = None    # attach exc traceback if needed
    context: Dict[str, Any] = {}       # generic k/v for extra info
    details: Optional[Any] = None      # agent-specific structured payload

    @classmethod
    def from_exception(
        cls,
        exc: Exception,
        agent_name: str,
        code: str = ErrorCode.UNKNOWN,
        severity: ErrorSeverity = ErrorSeverity.HIGH,
        recoverable: bool = False,
        context: Dict[str, Any] = {},
        details: Any = None,
    ) -> "AgentError":
        import traceback
        return cls(
            agent_name=agent_name,
            code=code,
            message=str(exc),
            severity=severity,
            recoverable=recoverable,
            traceback=traceback.format_exc(),
            context=context,
            details=details,
        )

    @classmethod
    def from_logic(
        cls,
        agent_name: str,
        message: str,
        code: str = ErrorCode.UNKNOWN,
        severity: ErrorSeverity = ErrorSeverity.HIGH,
        recoverable: bool = True,
        context: Dict[str, Any] = {},
        details: Any = None,
    ) -> "AgentError":
        return cls(
            agent_name=agent_name,
            code=code,
            message=message,
            severity=severity,
            recoverable=recoverable,
            traceback=None,
            context=context,
            details=details,
        )