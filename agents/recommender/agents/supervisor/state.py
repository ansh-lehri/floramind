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


class ZoneSession(BaseModel):
    """
    Persistent record for one zone across the entire conversation.

    Every zone detected in the conversation gets a ZoneSession. Created when
    the zone is first extracted. Lives until the conversation ends. Never
    deleted — zones can always be revisited.

    Stored in WorldModel.zone_sessions keyed by zone_id.
    All tool wrappers read from zone_sessions[active_zone_id] to get the
    full persistent state of the currently active zone.

    Status lifecycle:
        unstarted → active → has_recommendation → complete
        complete  → active (revisit)
        any       → dismissed (user explicitly skips this zone)
    """

    zone_id: str
    # Unique identifier for this zone.
    # Matches zone_id in ZoneRequest from MultiZoneExtractionResult.
    # Used as the key in WorldModel.zone_sessions and as the key in all
    # per-zone tool output dicts (plant_candidates, placement_slots,
    # zones_surface_objects_bbox, plant_placement, inpainted_images).

    user_label: str = ""
    # Human-readable label the user gave this zone.
    # Example: "living room", "my office", "the balcony"
    # Shown in zone_selection UI cards and pending zone chips.
    # Set from ZoneRequest.user_label during extraction.

    status: Literal[
        "unstarted",           # detected but never worked on
        "active",              # currently being worked on
        "has_recommendation",  # recommendation produced, may still refine
        "complete",            # user moved on (can be reactivated)
        "dismissed",           # user explicitly asked to skip this zone
    ] = "unstarted"
    # Drives all zone navigation logic:
    #   pending zone chips show zones where status == "unstarted"
    #   merge_node checks status on zone_transition to decide reactivation path
    #   supervisor_node reads status on revisit to present prior recommendation

    zone_request: Optional[dict] = None
    # ZoneRequest dict from MultiZoneExtractionResult for this zone.
    # Populated when zone is first extracted (Turn 1 or later description).
    # Updated on refinement turns — delta from new extraction merged in.
    # This is the primary input to all subagent tool wrappers for this zone.
    # Stored as plain dict. Parse with ZoneRequest.model_validate() when needed.
    # Preserved intact when zone is completed — fully available on revisit.

    image_index: Optional[str | int] = None
    # Index into WorldModel.images for this zone's image.
    # Set by merge_node on Turn 1 via linked_image_index from ZoneRequest.
    # Set by merge_node when a new image arrives mid-conversation for active zone.
    # None if this zone has no image yet.
    # Tool wrapper access pattern:
    #   idx = zone_session.image_index
    #   image = state["world_model"].images.get(idx) if idx is not None else None

    current_recommendation: Optional[dict] = None
    # Most recent recommendation produced for this zone.
    # Set by full_recommendation_tool after workflow completes.
    # On new_recommendation turn: rotated into recommendation_history, reset to None.
    # Preserved when zone transitions to complete — shown again on revisit.

    recommendation_history: list = Field(default_factory=list)
    # All prior recommendations for this zone in chronological order.
    # Grows only via current_recommendation rotation in _merge_zone_session.
    # Never set directly. Full history available across all zone transitions.

    turn_activated: Optional[int] = None
    # turn_count value when this zone first became active.
    # None for zones that have never been activated (status == "unstarted").
    # Set once — never updated on subsequent reactivations.
    # Used for analytics and for supervisor context about conversation depth.


class PendingPushback(BaseModel):
    """
    Holds a user request the supervisor pushed back on, keeping the original
    request delta in reserve until the user either overrides or abandons it.

    Set in InteractionState.pending_pushback by supervisor_node when it
    decides to push back on a request instead of executing it.

    Cleared by merge_node when:
      a) query_relation == "user_override" — user re-asserted → comply
      b) user moves to a completely different request — pushback abandoned

    The pushback_category determines the maximum number of pushbacks before
    the system must comply regardless:
      SAFETY_OVERRIDE:    max 2 pushbacks (higher stakes — pet/child safety)
      All other categories: max 1 pushback
    """

    request_summary: str
    # Human-readable summary of what the user asked for.
    # Passed to classification_node as context so it can detect if the
    # next message is re-asserting the same request (→ user_override).
    # Example: "user wants a cactus in low-light room"
    # Example: "user wants 5 large floor plants in small space"

    pushback_category: Literal[
        "PHYSICAL_IMPOSSIBILITY",
        "SURVIVAL_RISK",
        "SAFETY_OVERRIDE",
        "DESIGN_CONCERN",
        "SEMANTICALLY_EMPTY",
    ]
    # Category of the concern that triggered the pushback.
    # Determines max pushback count and whether compliance_note is needed.
    #
    # PHYSICAL_IMPOSSIBILITY:
    #   Request conflicts with physical reality of the space.
    #   Example: 5 large floor plants when has_free_floor_space = "no"
    #   Max pushbacks: 1. Compliance note: yes (explain constraint).
    #
    # SURVIVAL_RISK:
    #   Requested plant will struggle or fail in the zone's conditions.
    #   Example: cactus in low-light room, fern on south-facing windowsill.
    #   Max pushbacks: 1. Compliance note: yes (care warning).
    #
    # SAFETY_OVERRIDE:
    #   Request conflicts with user's own stated safety constraints.
    #   Example: toxic plant when pets_present="cats", pet_safety="strict"
    #   Max pushbacks: 2. Compliance note: yes (safety warning with ⚠).
    #
    # DESIGN_CONCERN:
    #   Request is executable and safe but will produce poor aesthetic result.
    #   Example: maximalist style in tiny bathroom.
    #   Max pushbacks: 1. Compliance note: None (design is opinion, not risk).
    #
    # SEMANTICALLY_EMPTY:
    #   Request cannot produce a meaningfully different result.
    #   Example: "more minimalist" when design_archetype already = "minimalist"
    #   This is NOT a true pushback — it is a clarification request.
    #   The supervisor asks what the user actually means before setting this.
    #   original_zone_request_delta will be empty until clarified.
    #   Max pushbacks: N/A (user picks from offered options, no override needed).

    pushback_count: int = 1
    # How many times the supervisor has pushed back on this specific request.
    # Starts at 1 (set when first pushback occurs).
    # Incremented by supervisor_node each time it pushes back again.
    # When pushback_count reaches the category maximum:
    #   merge_node must comply on the next user_override detection.
    #   supervisor_node must not push back again.

    original_zone_request_delta: dict = Field(default_factory=dict)
    # The zone_request field delta that would execute the user's original request.
    # Held in reserve while supervisor pushes back.
    # Applied by merge_node to zone_sessions[active_zone_id].zone_request
    # when query_relation == "user_override".
    # Example for "user wants cactus":
    #   {"plant_preferences": {"user_prefered_plants": ["cactus"]}}
    # Example for "user wants 5 plants":
    #   {"quantity_preference": {"plant_count_preference": 5}}
    # Empty dict for SEMANTICALLY_EMPTY (no clear delta until user clarifies).

    compliance_note: Optional[str] = None
    # If present, supervisor appends this note once to the recommendation
    # after complying with a user override. Never repeated after that.
    # None for DESIGN_CONCERN — design overrides need no note.
    # None for SEMANTICALLY_EMPTY — compliance follows clarification, no warning.
    #
    # Examples:
    #   SURVIVAL_RISK:
    #     "Note: cacti prefer direct sun. Watch for stretching toward the
    #      window as a sign your plant needs more light than it's getting."
    #   SAFETY_OVERRIDE:
    #     "⚠ Peace Lily is toxic to cats — causes vomiting and oral
    #      irritation if ingested. Place only in rooms your cat cannot access."
    #   PHYSICAL_IMPOSSIBILITY:
    #     "Note: fitting 5 plants here will be tight — the corner and shelf
    #      are your best bets, the others will need the floor space by the door."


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

    # ── New fields ────────────────────────────────────────────────────────────

    active_zone_id: Optional[str] = None
    # Single zone_id string for the currently active zone.
    # Points into WorldModel.zone_sessions.
    # Set by merge_node when a zone becomes active. None during zone selection.
    # Used by all tool wrappers as the key for per-zone output dicts:
    #   plant_candidates[active_zone_id]
    #   placement_slots[active_zone_id]
    #   zones_surface_objects_bbox[active_zone_id]
    #   plant_placement[active_zone_id]
    #   inpainted_images[active_zone_id]
    # Derived from current_zone["zone_id"] — stored separately for clean access
    # without requiring every tool to parse the full ZoneRequest dict.

    pending_pushback: Optional[PendingPushback] = None
    # Set when supervisor pushes back on a user request.
    # Holds the original request delta in reserve pending user override.
    # See PendingPushback model for full field documentation.
    #
    # Read by classification_node:
    #   pending_pushback.request_summary is passed as context so the LLM
    #   can detect when the next message re-asserts the same request
    #   and output query_relation == "user_override".
    #
    # Read by supervisor_node:
    #   pending_pushback.pushback_count is checked before pushing back again.
    #   If count has reached category maximum → comply, do not push back.
    #
    # Written by merge_node on user_override:
    #   Applies original_zone_request_delta to active zone_request.
    #   Stores compliance_note for supervisor to append to response.
    #   Clears pending_pushback = None.
    #
    # Cleared automatically when user moves to a different request
    # (classification detects no override → merge_node clears it).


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
        "zone_transition",
        "new_recommendation",
        "user_override",
    ] = "continuation"
    # Output of Call 2 (classification LLM).
    # Default is "continuation" — safest assumption before classification runs.
    #
    # continuation:
    #   Same zone, same context, nothing new. No state changes.
    #   Supervisor responds conversationally without calling tools.
    #
    # refinement:
    #   Same zone, user updating constraints or preferences.
    #   merge_node merges extraction delta into zone_sessions[active_zone_id].zone_request.
    #   Supervisor calls full_recommendation_tool with updated context.
    #
    # new_context:
    #   Completely new topic. Full workspace reset.
    #   merge_node clears all zone_sessions, builds fresh from extraction result.
    #
    # context_switch_back:
    #   Returning to a prior extraction context (V2 — reserved, not implemented).
    #   merge_node reads switch_back_to_turn from extraction_history.
    #
    # zone_transition:
    #   User moving to a different zone (pending or revisit).
    #   merge_node ignores extraction result entirely.
    #   Activates target zone from zone_sessions using target_zone_id.
    #   Current active zone status → "complete".
    #
    # new_recommendation:
    #   User wants a fresh recommendation for the active zone.
    #   Zone context (zone_request) is preserved completely unchanged.
    #   merge_node rotates current_recommendation into recommendation_history.
    #   Supervisor calls full_recommendation_tool with same context.
    #
    # user_override:
    #   User is re-asserting a request the supervisor pushed back on.
    #   classification_node detects this by matching current message against
    #   InteractionState.pending_pushback.request_summary.
    #   merge_node applies pending_pushback.original_zone_request_delta
    #   to zone_sessions[active_zone_id].zone_request.
    #   pending_pushback is cleared after compliance.

    switch_back_to_turn: Optional[int] = None
    # When query_relation == "context_switch_back", the classification LLM
    # provides the turn number to restore from extraction_history.
    # None for all other query_relation values.

    new_image_detected: bool = False
    # True if the current turn includes an image attachment.
    # Set by orchestrator from backend TurnSignals.has_new_image.

    active_zone_image_changed: Optional[bool] = None
    # None  = no active zone, comparison not applicable (default).
    # False = no new image or same image re-uploaded.
    # True  = new/different image for active zone.
    # Computed by orchestrator before ainvoke().
    # Passed as fact to classification_node — it does not compute this.

    current_image_hash: Optional[str] = None
    # SHA-256 hash of the current turn's image, if present.
    # Used by merge logic to update zone_image_hashes and to link
    # the uploaded image to the active zone in zone_sessions.

    target_zone_id: Optional[str] = None
    # Set by classification_node when query_relation == "zone_transition".
    # Identifies which zone the user wants to switch to.
    # merge_node reads this to activate the correct ZoneSession.
    # None for all other query_relation values.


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

    images: dict[str | int, ImageSchema] | None = None
    # All images uploaded in this conversation keyed by image index or id.
    # Serves as the conversation-level image pool.
    # Set by orchestrator from backend upload metadata before ainvoke().
    # ZoneSession.image_index points into this dict for each zone's image.
    # Replace semantics — orchestrator sets full dict each turn.
    # None if no images have been uploaded yet.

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

    zones_surface_objects_bbox: dict[str, Any] = Field(default_factory=dict)
    # key is zone_id
    # Stores per zone bbox of objects detected.
    # Reducer: merge per zone_id — new/updated entries overwrite, others preserved.

    placement_slots: dict[str, Any] = None
    plant_candidates: dict[str, Any] = None
    plant_placement: dict[str, Any] = None
    inpainted_images: dict[str, Any] = None

    # ── Zone sessions ─────────────────────────────────────────────────────────

    zone_sessions: Optional[dict[str, ZoneSession]] = None
    # Maps zone_id → ZoneSession.
    # Every zone detected in this conversation has an entry here.
    # Created when zone is first extracted. Never deleted — zones can be revisited.
    # Updated when zone status changes, zone_request is refined,
    # image is linked, or recommendation is produced.
    #
    # Reducer: deep merge per zone_id via _merge_zone_session.
    #   New zone_id  → ZoneSession added wholesale.
    #   Existing id  → fields merged individually (non-None values win).
    #   Untouched id → completely unchanged regardless of update.
    #
    # Read active zone:
    #   active_id = state["interaction"].active_zone_id
    #   session = state["world_model"].zone_sessions[active_id]
    #
    # Read all pending (unstarted) zones:
    #   pending = [
    #       s for s in state["world_model"].zone_sessions.values()
    #       if s.status == "unstarted"
    #   ]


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
    # Accumulated via merge reducer (append — both recoverable and unrecoverable).
    # Orchestrator reads this after ainvoke() to persist to monitoring.
    # Supervisor LLM never sees this — kept outside prompt context intentionally.


# ══════════════════════════════════════════════════════════════════════════════
# Section 2 — Reducer Functions
# ══════════════════════════════════════════════════════════════════════════════


def _merge_zone_session(current: ZoneSession, update: ZoneSession | dict) -> ZoneSession:
    """
    Merge an updated ZoneSession into the current ZoneSession.

    Called by merge_world_model for each zone_id present in update.zone_sessions.
    Zone_ids NOT in the update are never touched.

    Accepts either a ZoneSession instance or a plain dict (partial update).
    Returns a ZoneSession instance.

    Rules per field:
        status:                  replace if update provides one
        user_label:              replace if update provides non-empty string
        zone_request:            replace if update provides one
        image_index:             replace if update provides one
        current_recommendation:  rotate existing to history, then replace
                                  (only when update provides one)
        recommendation_history:  never set directly — only via rotation above
        turn_activated:          set once on first activation, never updated
    """
    # Normalise update to dict for uniform access
    if isinstance(update, ZoneSession):
        update_dict = update.model_dump(exclude_none=False)
    else:
        update_dict = update

    # Start from current as base
    merged = current.model_copy(deep=True)

    if update_dict.get("status") is not None:
        merged.status = update_dict["status"]

    if update_dict.get("user_label"):
        merged.user_label = update_dict["user_label"]

    if update_dict.get("zone_request") is not None:
        merged.zone_request = update_dict["zone_request"]

    if update_dict.get("image_index") is not None:
        merged.image_index = update_dict["image_index"]

    if update_dict.get("current_recommendation") is not None:
        if merged.current_recommendation is not None:
            merged.recommendation_history = [
                *merged.recommendation_history,
                merged.current_recommendation,
            ]
        merged.current_recommendation = update_dict["current_recommendation"]

    # recommendation_history: intentionally not handled directly.
    # It only grows via current_recommendation rotation above.
    # Nodes must never set recommendation_history directly.

    if (update_dict.get("turn_activated") is not None
            and merged.turn_activated is None):
        merged.turn_activated = update_dict["turn_activated"]

    return merged


def merge_world_model(current: WorldModel, update: WorldModel) -> WorldModel:
    """
    Merge a partial WorldModel update into the current WorldModel.

    Called by LangGraph automatically when any node returns a dict containing
    a 'world_model' key. The 'update' argument is whatever the node returned —
    it may have only some fields set (others will be their defaults).

    Rules per field:
        current_extraction:         replace if update is not None, keep if None
        extraction_history:         merge dicts — update keys win on conflict
        zone_image_hashes:          merge dicts — update keys win on conflict
        images:                     replace if update is not None, keep if None
        current_recommendation:     rotate current into result_history, then replace
                                     (only when update is not None)
        result_history:             never directly updated — only via rotation above
        entities:                   merge dicts — update keys win on conflict
        constraints:                merge dicts — update keys win on conflict
        zones_surface_objects_bbox: merge per zone_id
        placement_slots:            merge per zone_id
        plant_candidates:           merge per zone_id
        plant_placement:            merge per zone_id
        inpainted_images:           merge per zone_id
        zone_sessions:              deep merge per zone_id via _merge_zone_session
    """
    merged = current.model_copy(deep=True)

    if merged.placement_slots is None:
        merged.placement_slots = {}
    if merged.plant_candidates is None:
        merged.plant_candidates = {}
    if merged.plant_placement is None:
        merged.plant_placement = {}
    if merged.inpainted_images is None:
        merged.inpainted_images = {}

    if update.current_extraction is not None:
        merged.current_extraction = update.current_extraction

    if update.extraction_history:
        merged.extraction_history = {
            **merged.extraction_history,
            **update.extraction_history,
        }

    if update.zone_image_hashes:
        merged.zone_image_hashes = {
            **merged.zone_image_hashes,
            **update.zone_image_hashes,
        }

    if update.images is not None:
        merged.images = update.images

    # current_recommendation: rotate existing into history, then replace.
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

    if update.entities:
        merged.entities = {**merged.entities, **update.entities}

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

    # zone_sessions: deep merge per zone_id.
    # New zone_ids added wholesale.
    # Existing zone_ids merged field-by-field via _merge_zone_session.
    # Zone_ids not in update completely untouched.
    if update.zone_sessions is not None:
        if not update.zone_sessions:
            merged.zone_sessions = {}
        else:
            merged_sessions = dict(merged.zone_sessions or {})
            for zone_id, updated_session in update.zone_sessions.items():
                if zone_id in merged_sessions:
                    merged_sessions[zone_id] = _merge_zone_session(
                        merged_sessions[zone_id],
                        updated_session,
                    )
                else:
                    merged_sessions[zone_id] = (
                        updated_session if isinstance(updated_session, ZoneSession)
                        else ZoneSession.model_validate(updated_session)
                    )
            merged.zone_sessions = merged_sessions
        # merged_sessions = dict(merged.zone_sessions or {})
        # for zone_id, updated_session in update.zone_sessions.items():
        #     if zone_id in merged_sessions:
        #         merged_sessions[zone_id] = _merge_zone_session(
        #             merged_sessions[zone_id],
        #             updated_session,
        #         )
        #     else:
        #         merged_sessions[zone_id] = (
        #             updated_session if isinstance(updated_session, ZoneSession)
        #             else ZoneSession.model_validate(updated_session)
        #         )
        # merged.zone_sessions = merged_sessions

    return merged


def merge_metadata(
    current: ExecutionMetadata,
    update: ExecutionMetadata,
) -> ExecutionMetadata:
    """
    Merge a partial ExecutionMetadata update into the current metadata.

    Rules per field:
        tools_called:       append update list to current list
        tool_durations_ms:  merge dicts — update keys win on conflict
        llm_calls:          sum integers
        errors_log:         append update list to current list
    """
    return ExecutionMetadata(
        tools_called=current.tools_called + update.tools_called,
        tool_durations_ms={
            **current.tool_durations_ms,
            **update.tool_durations_ms,
        },
        llm_calls=current.llm_calls + update.llm_calls,
        errors_log=current.errors_log + update.errors_log,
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

    last_tool_agent_error: Any
    # Set when a tool call fails in a recoverable way.
    # Supervisor reads this to decide next action.
    # Reset to None when a tool call succeeds.
    # Structure:
    # {
    #   "tool": str,          name of the tool that failed
    #   "code": str,          error code e.g. "NO_RESULTS", "TIMEOUT"
    #   "message": str,       internal error message
    #   "user_facing": bool,  True if supervisor should mention this to user
    #   "user_message": str,  soft message for user (only if user_facing=True)
    # }
    # NOT for unrecoverable errors — those go straight to response generation
    # via ToolMessage and are logged in metadata.errors_log.


ALLOWED_MSGPACK_MODULES = [
    SessionContext,
    InteractionState,
    TurnExtraction,
    WorldModel,
    ExecutionMetadata,
    ZoneSession,
    PendingPushback,
]
