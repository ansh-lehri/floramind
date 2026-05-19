"""
definitions.py — All FloraMind custom event dataclasses.

Each event extends BaseEvent from agent_event_handler. Field defaults make
every event instantiable with keyword arguments only — no positional args needed.

Visibility guide:
  USER  — forwarded to frontend consumers (show progress/state to the user)
  DEBUG — observability / tracing backends only (Langfuse, LangSmith, etc.)
"""

from dataclasses import dataclass, field
from agent_event_handler.core.definitions import BaseEvent, EventCategory, EventVisibility


# ── Supervisor Node ────────────────────────────────────────────────────────────
# supervisor_node uses raw Groq SDK, so ALL LLM lifecycle events must be manual.

@dataclass
class SupervisorLlmStartEvent(BaseEvent):
    """Emitted just before supervisor calls the Groq LLM."""
    event_name: str = "floramind.supervisor.llm_start"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    turn_count: int = 0
    message_count: int = 0


@dataclass
class SupervisorLlmEndEvent(BaseEvent):
    """Emitted after supervisor receives and converts the Groq response."""
    event_name: str = "floramind.supervisor.llm_end"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    has_tool_calls: bool = False
    tool_name: str = ""          # first tool name if has_tool_calls, else ""


@dataclass
class SupervisorToolCalledEvent(BaseEvent):
    """Emitted when supervisor decides to call a tool (ReAct loop iteration)."""
    event_name: str = "floramind.supervisor.tool_called"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    tool_name: str = ""
    zone_id: str = ""


@dataclass
class SupervisorPushbackEvent(BaseEvent):
    """Emitted when supervisor issues a pushback on the user's request."""
    event_name: str = "floramind.supervisor.pushback"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    pushback_category: str = ""   # PHYSICAL_IMPOSSIBILITY | SURVIVAL_RISK | etc.
    request_summary: str = ""
    zone_id: str = ""


@dataclass
class SupervisorOverrideAcceptedEvent(BaseEvent):
    """Emitted when a user override of a previous pushback is accepted (merge: user_override branch)."""
    event_name: str = "floramind.supervisor.override_accepted"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    request_summary: str = ""


@dataclass
class SupervisorClarificationRequestedEvent(BaseEvent):
    """Emitted when supervisor sets clarification_needed=True."""
    event_name: str = "floramind.supervisor.clarification_requested"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    question_type: str = ""    # "zone_selection" | "need_more_info"
    zone_id: str = ""


@dataclass
class SupervisorResponseEvent(BaseEvent):
    """Emitted when supervisor produces a final text response (no tool calls this turn)."""
    event_name: str = "floramind.supervisor.response"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    has_recommendation: bool = False


# ── Conversation Classification ────────────────────────────────────────────────

@dataclass
class ClassificationStartedEvent(BaseEvent):
    event_name: str = "floramind.classification.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG


@dataclass
class ClassificationCompleteEvent(BaseEvent):
    event_name: str = "floramind.classification.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    query_relation: str = ""
    target_zone_id: str = ""     # empty string if null


# ── Extraction ─────────────────────────────────────────────────────────────────

@dataclass
class ExtractionStartedEvent(BaseEvent):
    event_name: str = "floramind.extraction.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG


@dataclass
class ExtractionCompleteEvent(BaseEvent):
    event_name: str = "floramind.extraction.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_count: int = 0
    has_global_constraints: bool = False


# ── Image Analysis ─────────────────────────────────────────────────────────────

@dataclass
class ImageAnalysisStartedEvent(BaseEvent):
    """User-visible: "Analysing your room…" """
    event_name: str = "floramind.image_analysis.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""


@dataclass
class ImageAnalysisCompleteEvent(BaseEvent):
    event_name: str = "floramind.image_analysis.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    surface_count: int = 0


# ── Merge Node ─────────────────────────────────────────────────────────────────

@dataclass
class MergeIntentResolvedEvent(BaseEvent):
    """Emitted after the merge branch executes — always."""
    event_name: str = "floramind.merge.intent_resolved"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    query_relation: str = ""
    active_zone_id: str = ""


@dataclass
class MergeZoneTransitionEvent(BaseEvent):
    event_name: str = "floramind.merge.zone_transition"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    from_zone_id: str = ""
    to_zone_id: str = ""


@dataclass
class MergeWorkspaceClearedEvent(BaseEvent):
    """Emitted on new_context — full workspace wipe."""
    event_name: str = "floramind.merge.workspace_cleared"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    previous_zone_count: int = 0


@dataclass
class MergeRefinementAppliedEvent(BaseEvent):
    event_name: str = "floramind.merge.refinement_applied"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    fields_changed: list = field(default_factory=list)


# ── Plant Search — Core Level ──────────────────────────────────────────────────

@dataclass
class PlantSearchStartedEvent(BaseEvent):
    event_name: str = "floramind.plant_search.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""


@dataclass
class PlantSearchCompleteEvent(BaseEvent):
    """User-visible: "Found N plants that match your preferences." """
    event_name: str = "floramind.plant_search.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    plant_count: int = 0


@dataclass
class PlantSearchErrorEvent(BaseEvent):
    event_name: str = "floramind.plant_search.error"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    error_msg: str = ""


# ── Plant Search — Subagent Level ─────────────────────────────────────────────

@dataclass
class PlantDbFilterStartedEvent(BaseEvent):
    event_name: str = "floramind.plant_search.db_filter.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    constraint_count: int = 0


@dataclass
class PlantDbFilterCompleteEvent(BaseEvent):
    event_name: str = "floramind.plant_search.db_filter.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    plant_count: int = 0
    filters_relaxed: bool = False


# ── Placement Detection — Core Level ──────────────────────────────────────────

@dataclass
class PlacementDetectionStartedEvent(BaseEvent):
    event_name: str = "floramind.placement.detection.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""


@dataclass
class PlacementDetectionCompleteEvent(BaseEvent):
    event_name: str = "floramind.placement.detection.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    slot_count: int = 0
    surface_count: int = 0


@dataclass
class PlacementDetectionErrorEvent(BaseEvent):
    event_name: str = "floramind.placement.detection.error"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    error_msg: str = ""


# ── Placement Detection — Subagent Level ──────────────────────────────────────

@dataclass
class DesignAreasFoundEvent(BaseEvent):
    event_name: str = "floramind.placement.detection.areas_found"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    surface_count: int = 0
    total_available_area_count: int = 0


@dataclass
class DesignSlotsBestEvent(BaseEvent):
    event_name: str = "floramind.placement.detection.slots_ranked"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    best_slot_count: int = 0


# ── Strategic Placement — Core Level ──────────────────────────────────────────

@dataclass
class PlacementStrategyStartedEvent(BaseEvent):
    event_name: str = "floramind.placement.strategy.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    slot_count: int = 0


@dataclass
class PlacementStrategyCompleteEvent(BaseEvent):
    event_name: str = "floramind.placement.strategy.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    assignments_count: int = 0


@dataclass
class PlacementStrategyErrorEvent(BaseEvent):
    event_name: str = "floramind.placement.strategy.error"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    error_msg: str = ""


# ── Strategic Placement — Subagent Level ──────────────────────────────────────

@dataclass
class StrategyLlmStartEvent(BaseEvent):
    event_name: str = "floramind.placement.strategy.llm.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    slot_count: int = 0
    plant_count: int = 0


@dataclass
class StrategyLlmCompleteEvent(BaseEvent):
    event_name: str = "floramind.placement.strategy.llm.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    assignments_count: int = 0


# ── Inpaint — Core Level ───────────────────────────────────────────────────────

@dataclass
class InpaintStartedEvent(BaseEvent):
    """User-visible: "Rendering plants into your space…" """
    event_name: str = "floramind.inpaint.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    spot_count: int = 0


@dataclass
class InpaintCompleteEvent(BaseEvent):
    event_name: str = "floramind.inpaint.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    spots_rendered: int = 0


@dataclass
class InpaintErrorEvent(BaseEvent):
    event_name: str = "floramind.inpaint.error"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    error_msg: str = ""


# ── Inpaint — Subagent Level ───────────────────────────────────────────────────

@dataclass
class InpaintSpotDoneEvent(BaseEvent):
    """Emitted per-spot during compositing."""
    event_name: str = "floramind.inpaint.compositing.spot_done"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.DEBUG
    zone_id: str = ""
    spot_x: int = 0
    spot_y: int = 0
    surface_name: str = ""
    success: bool = True


# ── Full Pipeline ──────────────────────────────────────────────────────────────

@dataclass
class PipelineStartedEvent(BaseEvent):
    event_name: str = "floramind.pipeline.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    total_steps: int = 4


@dataclass
class PipelineStepCompleteEvent(BaseEvent):
    """Emitted after each pipeline step — enables progress bar on frontend."""
    event_name: str = "floramind.pipeline.step_complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    step_name: str = ""     # plant_search | placement_detection | strategic_placement | inpainting
    steps_done: int = 0
    total_steps: int = 4


@dataclass
class PipelineCompleteEvent(BaseEvent):
    event_name: str = "floramind.pipeline.complete"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""


@dataclass
class PipelineErrorEvent(BaseEvent):
    event_name: str = "floramind.pipeline.error"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    zone_id: str = ""
    failed_step: str = ""
    error_msg: str = ""
