from __future__ import annotations

from typing import Annotated, Literal, Optional, Any
from pydantic import BaseModel, Field
from langgraph.graph.message import add_messages
from langchain_core.messages import AnyMessage
from typing_extensions import TypedDict
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from recommender.graph_schema import ImageSchema

# ══════════════════════════════════════════════════════════════════════════════
# Section 1 — Sub-models
# ══════════════════════════════════════════════════════════════════════════════


class SessionContext(BaseModel):
    """
    User identity and tier for this session. Set once per turn by the orchestrator
    before graph.ainvoke(). Never modified by any node inside the graph.
    """
    user_id: str = ""
    tier: Literal["anonymous", "free", "premium"] = "anonymous"
    preferences: dict = Field(default_factory=dict)
    # preferences is the raw preferences dict from users.preferences DB column.
    # Subagents may read from this to personalise results.


class InteractionState(BaseModel):
    """
    Per-turn operational data updated by classification_node and supervisor_node.
    Tracks what is happening in the current turn.
    """
    intent: Optional[str] = None
    # Classified intent for this turn.
    # Values: "recommend" | "recommend_place" | "placement" | "validation"
    #         | "styling" | "qa" | None (not yet classified)
    # Set by classification_node. Read by supervisor_node for routing hints.

    query_relation: Optional[Literal[
        "continuation",
        "refinement",
        "new_context",
        "context_switch_back",
    ]] = None
    # How the current turn relates to the prior turn's context.
    # Set by classification_node. Read by merge logic in extraction_node.
    # None means not yet classified (before classification_node runs).

    turn_count: int = 1
    # Number of completed assistant turns + 1 (i.e. current turn number).
    # Starts at 1. Incremented by cleanup_node after each turn completes.
    # Set by orchestrator from backend TurnSignals.turn_count on first invocation.

    clarification_needed: bool = False
    # True when supervisor_node determines it cannot proceed without more info.
    # When True, supervisor generates a clarifying question instead of recommendations.

    clarification_question: Optional[str] = None
    # The clarifying question to ask the user.
    # Only meaningful when clarification_needed=True.

    active_zone_ids: list[str] = Field(default_factory=list)
    # zone_id values from world_model.current_extraction that are active
    # in the current turn. Set by extraction_node after merge.
    # Supervisor uses this to know which zones to route tool calls for.

    current_zone: Optional[dict] = None
    # The ZoneRequest dict currently being worked on.
    # Passed to classification_node as context.
    # Set by merge_node when a zone is selected.
    
    pending_zones: list[dict] = Field(default_factory=list)
    # ZoneRequest dicts waiting to be processed.
    # Populated by merge_node when extraction finds multiple zones.
    # Passed to classification_node as zone labels only (not full dicts).
    # Shrinks by one each time user transitions to next zone.

class TurnExtraction(BaseModel):
    """
    Ephemeral state for the current turn's pre-processing phase. Holds raw outputs
    from extraction_node and classification_node before they are merged into
    world_model. Reset to None at the start of each new turn by cleanup_node.

    Subagents MUST NOT read from this field. They read from
    world_model.current_extraction only, which is the resolved, merged result.
    """
    raw_result: Optional[dict] = None
    # The raw MultiZoneExtractionResult dict from Call 1 (extraction LLM).
    # Stored as dict — nodes that need to parse it import MultiZoneExtractionResult
    # from data_schemas_enums and call MultiZoneExtractionResult(**raw_result).
    # None until extraction_node completes.

    query_relation: Literal[
        "continuation",
        "refinement",
        "new_context",
        "context_switch_back",
    ] = "continuation"
    # Output of Call 2 (classification LLM).
    # Default is "continuation" — safest assumption before classification runs.

    switch_back_to_turn: Optional[int] = None
    # When query_relation == "context_switch_back", the classification LLM
    # provides the turn number to restore from extraction_history.
    # None for all other query_relation values.

    new_image_detected: bool = False
    # True if the current turn includes an image attachment.
    # Set by orchestrator from backend TurnSignals.has_new_image.

    image_hash_changed: bool = False
    # True if the image in this turn is different from world_model's last image.
    # Set by orchestrator from backend TurnSignals.image_changed.
    # Passed as a fact to classification_node — it does not compute this itself.

    current_image_hash: Optional[str] = None
    # SHA-256 hash of the current turn's image, if present.
    # Used by merge logic to update world_model.zone_image_hashes.


class WorldModel(BaseModel):
    """
    The accumulated domain understanding of the conversation. This is the single
    source of truth that all subagents read from. It persists across turns —
    loaded from conversations.world_model in DB at start of turn, written back
    at end of turn by the orchestrator.

    This model has a custom reducer (merge_world_model). Nodes never replace the
    entire WorldModel — they return a partial dict of only the fields they changed,
    and the reducer merges them in.
    """

    # ── Extraction layer ──────────────────────────────────────────────────────

    current_extraction: Optional[dict] = None
    # The latest resolved MultiZoneExtractionResult, stored as dict.
    # This is the primary input to all subagent tool wrappers.
    # Updated every turn by extraction_node + merge logic.
    # On first turn: None (no prior context).
    # On continuation turns: unchanged from prior turn.
    # On refinement turns: prior extraction merged with delta from new turn.
    # On new_context turns: prior extraction retired to extraction_history,
    #                        new extraction becomes current.

    extraction_history: dict = Field(default_factory=dict)
    # Prior MultiZoneExtractionResult dicts keyed by str(turn_count).
    # Example: {"1": {...MultiZoneExtractionResult...}, "4": {...}}
    # Grows over the conversation — never cleared.
    # Used when query_relation == "context_switch_back" to restore prior context.
    # Reducer: merge (new keys added, existing keys updated, nothing deleted).

    zone_image_hashes: dict = Field(default_factory=dict)
    # Maps zone_id → SHA-256 hash of the image associated with that zone.
    # Example: {"living_room": "abc123...", "bedroom": "def456..."}
    # Used to detect when a user uploads a different image for the same zone.
    # Reducer: merge per zone_id — new/updated hashes overwrite, others preserved.

    # ── Image analysis layer ──────────────────────────────────────────────────

    images: dict[str | int, ImageSchema] = None
    # Raw image analysis result from backend (Replicate depth map + scene analysis).
    # Set by orchestrator from backend WorldModel.room_analysis before ainvoke().
    # Stored as dict — subagents that need it import RoomAnalysis and parse it.
    # Replace semantics — if a new image is present, this is replaced entirely.
    # None if no image has been analysed yet.

    # ── Recommendation layer ──────────────────────────────────────────────────

    current_recommendation: Optional[dict] = None
    # The most recent recommendation shown to the user.
    # When a new recommendation is set, the prior one is rotated into
    # result_history before replacement. Never lost.

    result_history: list = Field(default_factory=list)
    # All prior recommendations in chronological order.
    # Only appended to — never directly overwritten by node updates.
    # Grows by one entry each time current_recommendation is replaced.

    # ── Accumulated knowledge ─────────────────────────────────────────────────

    entities: dict = Field(default_factory=dict)
    # Named entities accumulated across turns.
    # Keys are entity names (e.g. plant common names, room labels).
    # Values are whatever the node stored (True, a dict, etc.).
    # Example: {"Snake Plant": True, "living_room": {"zone_id": "living_room"}}
    # Reducer: merge — new keys added, existing keys updated, nothing deleted.

    constraints: dict = Field(default_factory=dict)
    # User constraints accumulated across turns.
    # Example: {"pet_safe": True, "budget": "low", "max_maintenance": "weekly"}
    # Reducer: merge — new keys added, existing keys updated, nothing deleted.

    zones_surface_objects_bbox: dict[str, Any] = Field(default_factory=dict) # key is zone_id
    # Stores per zone bbox of objects detected
    # Example format: {'zone_1': {"Det-0": {"x0": 23.095857620239258, "y0": 529.2359619140625, "x1": 1197.255615234375, "y1": 1123.7977294921875, "score": 0.8088564276695251, "cls": "desk"}, "Det-1": {"x0": 668.05322265625, "y0": 557.3668212890625, "x1": 808.9868774414062, "y1": 664.8502197265625, "score": 0.6918833255767822, "cls": "laptop"}, "Det-2": {"x0": 1.2434507608413696, "y0": 0.0, "x1": 680.0147094726562, "y1": 650.3020629882812, "score": 0.6286585330963135, "cls": "cabinet"}, "Det-3": {"x0": 12.27025032043457, "y0": 17.53766441345215, "x1": 221.41929626464844, "y1": 353.7499694824219, "score": 0.4194171130657196, "cls": "cabinet"}, "Det-4": {"x0": 229.84832763671875, "y0": 201.81613159179688, "x1": 299.18817138671875, "y1": 300.4993591308594, "score": 0.3632693886756897, "cls": "vases"}, "Det-5": {"x0": 234.00189208984375, "y0": 227.05618286132812, "x1": 265.7699890136719, "y1": 299.2893371582031, "score": 0.3481822907924652, "cls": "vases"}, "Det-6": {"x0": 868.5491333007812, "y0": 562.8452758789062, "x1": 966.6201171875, "y1": 612.4763793945312, "score": 0.31333667039871216, "cls": "book"}, "Det-7": {"x0": 264.1808166503906, "y0": 204.24949645996094, "x1": 294.673583984375, "y1": 295.8877868652344, "score": 0.23414798080921173, "cls": "vases"}, "Det-8": {"x0": 421.2620544433594, "y0": 0.1802729070186615, "x1": 669.2307739257812, "y1": 96.21027374267578, "score": 0.2187352031469345, "cls": "shelves"}, "Det-9": {"x0": 546.5347290039062, "y0": 752.875244140625, "x1": 662.5985717773438, "y1": 803.3963623046875, "score": 0.15325835347175598, "cls": "papers"}, "Det-10": {"x0": 220.65036010742188, "y0": 246.52359008789062, "x1": 562.7908935546875, "y1": 406.20208740234375, "score": 0.1487533450126648, "cls": "decorative objects"}, "Det-11": {"x0": 271.4976806640625, "y0": 316.2113037109375, "x1": 316.7903137207031, "y1": 389.6321716308594, "score": 0.12751473486423492, "cls": "decorative objects"}, "Det-12": {"x0": 264.7947692871094, "y0": 251.58792114257812, "x1": 298.56884765625, "y1": 297.3941650390625, "score": 0.12713390588760376, "cls": "vases"}, "Det-13": {"x0": 219.5186767578125, "y0": 370.8558349609375, "x1": 394.58551025390625, "y1": 587.92333984375, "score": 0.11843934655189514, "cls": "cabinet"}, "Det-14": {"x0": 583.205078125, "y0": 645.3417358398438, "x1": 616.1010131835938, "y1": 673.3270874023438, "score": 0.11841446906328201, "cls": "cup"}, "Det-15": {"x0": 1140.4420166015625, "y0": 296.7983703613281, "x1": 1166.9923095703125, "y1": 338.5198059082031, "score": 0.11374800652265549, "cls": "decorative objects"}, "Det-16": {"x0": 537.2528076171875, "y0": 317.3507995605469, "x1": 676.8545532226562, "y1": 504.5061340332031, "score": 0.10165370255708694, "cls": "cabinet"}, "Det-17": {"x0": 276.849609375, "y0": 324.257568359375, "x1": 301.0628967285156, "y1": 387.0576477050781, "score": 0.10090915858745575, "cls": "vases"}, "Det-18": {"x0": 275.55328369140625, "y0": 530.7296752929688, "x1": 1191.1810302734375, "y1": 883.4686279296875, "score": 0.09135502576828003, "cls": "desk"}, "Det-19": {"x0": 488.3213806152344, "y0": 18.748287200927734, "x1": 636.9467163085938, "y1": 82.30104064941406, "score": 0.07762294262647629, "cls": "decorative objects"}, "Det-20": {"x0": 387.7898254394531, "y0": 342.42578125, "x1": 540.88623046875, "y1": 551.0892944335938, "score": 0.07300885766744614, "cls": "cabinet"}, "Det-21": {"x0": 219.90850830078125, "y0": 128.85292053222656, "x1": 672.94140625, "y1": 307.8538818359375, "score": 0.0729372501373291, "cls": "shelves"}, "Det-22": {"x0": 187.51736450195312, "y0": 653.6232299804688, "x1": 300.3092041015625, "y1": 726.3746337890625, "score": 0.06677267700433731, "cls": "book"}, "Det-23": {"x0": 582.5355224609375, "y0": 23.361724853515625, "x1": 627.3801879882812, "y1": 72.79938507080078, "score": 0.06637950986623764, "cls": "vases"}, "Det-24": {"x0": 330.9667663574219, "y0": 206.76681518554688, "x1": 397.0913391113281, "y1": 284.1910705566406, "score": 0.0657835453748703, "cls": "book"}, "Det-25": {"x0": 1133.892333984375, "y0": 368.62139892578125, "x1": 1198.962158203125, "y1": 476.92095947265625, "score": 0.06465498358011246, "cls": "shelves"}, "Det-26": {"x0": 372.8101806640625, "y0": 332.2220458984375, "x1": 453.4325866699219, "y1": 364.4623718261719, "score": 0.06196916475892067, "cls": "book"}, "Det-27": {"x0": 137.68939208984375, "y0": 622.86572265625, "x1": 300.5892333984375, "y1": 731.8681030273438, "score": 0.05944658815860748, "cls": "decorative objects"}, "Det-28": {"x0": 582.0713500976562, "y0": 265.4932556152344, "x1": 663.3170776367188, "y1": 330.11126708984375, "score": 0.05486700311303139, "cls": "book"}, "Det-29": {"x0": 500.21759033203125, "y0": 24.86061668395996, "x1": 524.422119140625, "y1": 60.483238220214844, "score": 0.052104104310274124, "cls": "decorative objects"}, "Det-30": {"x0": 271.8270263671875, "y0": 133.1572265625, "x1": 667.1868286132812, "y1": 202.861328125, "score": 0.051432956010103226, "cls": "shelves"}}}

    placement_slots: dict[str, Any] = None
    plant_candidates: dict[str, Any] = None
    plant_placement: dict[str, Any] = None
    inpainted_images: dict[str, Any] = None

class ExecutionMetadata(BaseModel):
    """
    Operational metadata for monitoring, debugging, and cost tracking. Accumulated
    across the ReAct loop — each tool call appends to it.
    """
    tools_called: list[str] = Field(default_factory=list)
    # Names of every tool called this turn, in order.
    # Example: ["search_plants", "strategise_placement"]
    # Reducer: append — lists concatenated, never reset mid-turn.

    tool_durations_ms: dict = Field(default_factory=dict)
    # Wall-clock duration of each tool call in milliseconds.
    # Example: {"search_plants": 340, "strategise_placement": 1200}
    # Reducer: merge — new keys added, existing keys updated.

    llm_calls: int = 0
    # Total number of LLM calls made this turn (across all nodes).
    # Reducer: sum integers.

    errors_log: list[dict] = Field(default_factory=list)
    # All errors that occurred this turn, for logging and debugging.
    # Accumulated via merge reducer (append).
    # Orchestrator reads this after ainvoke() to persist to monitoring.
    # Supervisor LLM never sees this — it's outside the prompt context.

# ══════════════════════════════════════════════════════════════════════════════
# Section 2 — Reducer Functions
# ══════════════════════════════════════════════════════════════════════════════


def merge_world_model(current: WorldModel, update: WorldModel) -> WorldModel:
    """
    Merge a partial WorldModel update into the current WorldModel.

    Called by LangGraph automatically when any node returns a dict containing
    a 'world_model' key. The 'update' argument is whatever the node returned —
    it may have only some fields set (others will be their defaults).

    Rules per field:
        current_extraction:     replace if update is not None, keep if None
        extraction_history:     merge dicts — update keys win on conflict
        zone_image_hashes:      merge dicts — update keys win on conflict
        images:         replace if update is not None, keep if None
        current_recommendation: rotate current into result_history, then replace
                                 (only when update is not None)
        result_history:         never directly updated — only via recommendation rotation
        entities:               merge dicts — update keys win on conflict
        constraints:            merge dicts — update keys win on conflict
    """
    # Start from current as base
    merged = current.model_copy(deep=True)

    if merged.placement_slots == None:
        merged.placement_slots = {}
    if merged.plant_candidates == None:
        merged.plant_candidates = {}
    if merged.plant_placement == None:
        merged.plant_placement = {}
    if merged.inpainted_images == None:
        merged.inpainted_images = {}

    # current_extraction: replace if update provides one
    if update.current_extraction is not None:
        merged.current_extraction = update.current_extraction

    # extraction_history: always merge
    if update.extraction_history:
        merged.extraction_history = {
            **merged.extraction_history,
            **update.extraction_history,
        }

    # zone_image_hashes: always merge
    if update.zone_image_hashes:
        merged.zone_image_hashes = {
            **merged.zone_image_hashes,
            **update.zone_image_hashes,
        }

    # images: replace if update provides one
    if update.images is not None:
        merged.images = update.images

    # current_recommendation: rotate existing into history, then replace
    # result_history: intentionally not handled here.
    # It only grows via current_recommendation rotation above.
    # Nodes must never set result_history directly.
    
    if update.current_recommendation is not None:
        if merged.current_recommendation is not None:
            merged.result_history = [
                *merged.result_history,
                merged.current_recommendation,
            ]
        merged.current_recommendation = update.current_recommendation

    # entities: merge
    if update.entities:
        merged.entities = {**merged.entities, **update.entities}

    # constraints: merge
    if update.constraints:
        merged.constraints = {**merged.constraints, **update.constraints}

    if update.zones_surface_objects_bbox:
        merged.zones_surface_objects_bbox = {
            **merged.zones_surface_objects_bbox,
            **update.zones_surface_objects_bbox,
        }

    if update.placement_slots:
        merged.placement_slots = {
            **merged.placement_slots,
            **update.placement_slots,
        }

    if update.plant_candidates:
        merged.plant_candidates = {
            **merged.plant_candidates,
            **update.plant_candidates,
        }
    
    if update.plant_placement:
        merged.plant_placement = {
            **merged.plant_placement,
            **update.plant_placement,
        }

    if update.inpainted_images:
        merged.inpainted_images = {
            **merged.inpainted_images,
            **update.inpainted_images,
        }

    return merged


def merge_metadata(
    current: ExecutionMetadata,
    update: ExecutionMetadata,
) -> ExecutionMetadata:
    """
    Merge a partial ExecutionMetadata update into the current metadata.

    Called by LangGraph automatically when any node returns a dict containing
    a 'metadata' key.

    Rules per field:
        tools_called:       append update list to current list
        tool_durations_ms:  merge dicts — update keys win on conflict
        llm_calls:          sum integers
        last_error:         take update value if not None, keep current if None
    """
    return ExecutionMetadata(
        tools_called=current.tools_called + update.tools_called,
        tool_durations_ms={
            **current.tool_durations_ms,
            **update.tool_durations_ms,
        },
        llm_calls=current.llm_calls + update.llm_calls,
        # last_error=(
        #     update.last_error
        #     if update.last_error is not None
        #     else current.last_error
        # ),
    )


# ══════════════════════════════════════════════════════════════════════════════
# Section 3 — SupervisorState TypedDict
# ══════════════════════════════════════════════════════════════════════════════


class SupervisorState(TypedDict):
    """
    Complete state for the FloraMind supervisor agent graph.

    Every node receives the full state and returns a partial dict containing
    only the fields it modified. LangGraph calls the reducer for each field
    to merge the partial update into the full state.

    Field reducers:
        messages:        add_messages (LangGraph built-in — append-only)
        session:         none (overwrite)
        interaction:     none (overwrite)
        turn_extraction: none (overwrite)
        world_model:     merge_world_model (custom)
        metadata:        merge_metadata (custom)
    """

    messages: Annotated[list[AnyMessage], add_messages]
    # Full conversation message history. LangGraph's add_messages reducer
    # appends new messages and deduplicates by ID. Never manually overwrite.
    # Includes HumanMessage, AIMessage, ToolMessage entries.

    session: SessionContext
    # User identity and tier. Set by orchestrator before ainvoke().
    # No reducer — overwrite. No node should modify this during graph execution.

    interaction: InteractionState
    # Per-turn operational state. Updated by classification_node and cleanup_node.
    # No reducer — overwrite the full object when updating.

    turn_extraction: Optional[TurnExtraction]
    # Ephemeral pre-processing outputs. Set by extraction_node and
    # classification_node. Reset to None by cleanup_node.
    # No reducer — overwrite. Subagents must not read from this.

    world_model: Annotated[WorldModel, merge_world_model]
    # Accumulated domain understanding. Custom merge reducer.
    # Nodes return only the fields they changed — reducer merges them in.

    metadata: Annotated[ExecutionMetadata, merge_metadata]
    # Operational metadata. Custom merge reducer.
    # Tool wrappers append to tools_called and tool_durations_ms.

    last_tool_agent_error: Any = None
    # Set when a tool call fails in a recoverable way.
    # Supervisor reads this to decide next action.
    # Reset to None when a tool call succeeds.
    # Structure: {"tool": "search_plants", "code": "NO_RESULTS", "message": "..."}
    # NOT for unrecoverable errors — those go straight to response generation.

ALLOWED_MSGPACK_MODULES = [
    SessionContext,
    InteractionState,
    TurnExtraction,
    WorldModel,
    ExecutionMetadata,
]