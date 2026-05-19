"""AI pipeline state schemas for FloraMind.

These dataclasses define the SupervisorState passed to every AI pipeline
invocation. The context assembler populates them; the AI pipeline reads them.
Sub-Phase 2 (LangGraph) will use these exact schemas unchanged.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class RoomAnalysis:
    """Structured analysis of an uploaded room image."""
    light_level: Optional[str] = None          # low | medium | bright_indirect | direct
    room_style: Optional[str] = None           # free text, e.g. "scandinavian_minimal"
    furniture: list = field(default_factory=list)   # list of str labels
    windows: list = field(default_factory=list)     # list of {position, size} dicts
    dimensions_estimate: Optional[str] = None  # small_room | medium_room | large_room
    depth_map_url: Optional[str] = None        # Replicate output URL, null in stub mode
    model: Optional[str] = None               # "stub" or Replicate model identifier
    analysed_at: Optional[str] = None         # ISO 8601 timestamp


@dataclass
class WorldModel:
    """The AI pipeline's persistent domain understanding of a conversation.

    Loaded from conversations.world_model at the start of every turn.
    Written back to conversations.world_model after every turn.
    Null fields are valid — first-turn conversations start with all nulls.
    """
    current_recommendation: Optional[dict] = None   # Most recent recommendation shown
    result_history: list = field(default_factory=list)  # All prior recommendations
    room_analysis: Optional[RoomAnalysis] = None    # Structured room image analysis
    plant_candidates: list = field(default_factory=list)  # Plants from last search
    detected_spots: list = field(default_factory=list)    # Placement zones from design engine
    entities: dict = field(default_factory=dict)    # Named entities accumulated across turns
    constraints: dict = field(default_factory=dict) # User constraints accumulated across turns
    uploaded_image_url: Optional[str] = None        # URL of the most recently uploaded image
    uploaded_image_hash: Optional[str] = None       # SHA-256 of most recently uploaded image

    # ── New fields for Sub-Phase 2 supervisor agent ──────────────────────────

    current_extraction: Optional[dict] = None
    # Stores the latest resolved MultiZoneExtractionResult as a dict.
    # This is the single source of truth that all supervisor subagents read from.
    # Set and updated by the supervisor's extraction_node each turn.
    # Null on first turn — context assembler leaves it null if nothing is stored.
    # Sub-Phase 1: always null (dummy pipeline does not populate it).
    # Sub-Phase 2: populated by extraction_node after every turn.

    extraction_history: dict = field(default_factory=dict)
    # Prior MultiZoneExtractionResult dicts keyed by turn_count (as string).
    # Example: {"1": {...}, "3": {...}}
    # Used when user switches context back to a prior topic (context_switch_back).
    # Sub-Phase 1: always empty dict (dummy pipeline does not populate it).
    # Sub-Phase 2: supervisor stores retired extractions here on new_context turns.


@dataclass
class TurnSignals:
    """Objective facts about the current turn, computed by the context assembler."""
    has_new_image: bool = False          # Does this turn include an image attachment?
    image_changed: bool = False          # Is the image different from the last uploaded one?
    has_existing_session: bool = False   # Does world_model.current_recommendation exist?
    references_prior_result: bool = False  # Does the message mention a prior plant/entity?
    turn_count: int = 1                  # Number of prior assistant messages + 1


@dataclass
class SessionContext:
    """User identity and preferences for this turn."""
    user_id: str = ""
    tier: str = "anonymous"             # anonymous | free | premium
    preferences: dict = field(default_factory=dict)  # from users.preferences column


@dataclass
class SupervisorState:
    """Complete state passed to the AI pipeline for every turn.

    Populated entirely by the ContextAssembler. The AI pipeline (dummy or real)
    receives this and nothing else. The orchestrator receives the pipeline result
    and persists it.
    """
    messages: list = field(default_factory=list)        # Prior message history dicts
    session: SessionContext = field(default_factory=SessionContext)
    world_model: WorldModel = field(default_factory=WorldModel)
    turn_signals: TurnSignals = field(default_factory=TurnSignals)
    current_message: str = ""
    current_attachments: list = field(default_factory=list)  # Attachment metadata dicts

    # ── New field for Sub-Phase 2 supervisor agent ───────────────────────────

    raw_world_model_json: dict = field(default_factory=dict)
    # Raw JSON dict from conversations.world_model column, before any processing.
    # Set by ContextAssembler before _dict_to_world_model() processes it.
    # Contains both the standard backend WorldModel fields AND the underscore-prefixed
    # intelligence layer persistence keys (_interaction_state, _zone_sessions, etc.).
    # Read by BackendToIntelligenceTranslator to restore intelligence layer state.
    # Never read by Sub-Phase 1 mock pipeline — backward compatible.

    turn_extraction: Optional[dict] = None
    # The raw MultiZoneExtractionResult dict from the extraction LLM for THIS
    # turn only. Ephemeral — set fresh every turn by the supervisor's
    # extraction_node, never carried forward between turns.
    # Sub-Phase 1: always null (dummy pipeline does not populate it).
    # Sub-Phase 2: populated by extraction_node, used by merge logic,
    #              then superseded by world_model.current_extraction.
    # Subagents NEVER read from this field — they read from
    # world_model.current_extraction only.
