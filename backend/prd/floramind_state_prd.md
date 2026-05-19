# FloraMind Backend PRD — v2.5
## State Translator: Backend SupervisorState → Intelligence Layer SupervisorState

> **Document Version:** 2.5
> **Applies On Top Of:** PRD v2.4 (implement v2.1–v2.4 first)
> **Audience:** Claude Code (AI Coding Agent)
> **Status:** Final — implement exactly as written

---

## Purpose

The backend assembles a `SupervisorState` dataclass (from `app/ai/state.py`) before
every AI turn. The LangGraph intelligence layer's `graph.ainvoke()` expects a
`SupervisorState` TypedDict (from `recommender/agents/supervisor/state.py`). These
are completely different shapes — different field names, different types, different
paradigms (dataclass vs TypedDict, plain dicts vs Pydantic models, string dicts vs
LangChain message objects).

This PRD specifies the `BackendToIntelligenceTranslator` that bridges them.

---

## Background: The Two State Shapes Side by Side

### Backend `SupervisorState` (dataclass, `app/ai/state.py`)

```python
@dataclass
class SupervisorState:
    messages: list              # [{"role": "user"|"assistant", "content": "...", "created_at": "..."}]
    session: SessionContext     # dataclass: user_id, tier, preferences
    world_model: WorldModel     # dataclass: current_recommendation, result_history,
                                #   entities, constraints, current_extraction,
                                #   extraction_history, uploaded_image_url,
                                #   uploaded_image_hash
    turn_signals: TurnSignals   # dataclass: has_new_image, image_changed,
                                #   has_existing_session, references_prior_result,
                                #   turn_count
    current_message: str        # raw text of the current user message
    current_attachments: list   # [{"upload_id", "file_url", "thumbnail_url",
                                #   "mime_type", "file_hash", "dimensions",
                                #   "analysis", "local_image_path"}]
                                # local_image_path added by PRD v2.4 ImagePathResolver
    raw_world_model_json: dict  # raw JSON from conversations.world_model column
                                # ADDED BY THIS PRD — see Change 1
    turn_extraction: Optional[dict]  # always None for Sub-Phase 2 input
```

### Intelligence Layer `SupervisorState` (TypedDict, `recommender/agents/supervisor/state.py`)

```python
class SupervisorState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]  # LangChain message objects
    session: SessionContext          # Pydantic: user_id, tier, preferences
    interaction: InteractionState    # Pydantic: active_zone_id, turn_count,
                                     #   clarification_needed, clarification_question,
                                     #   pending_pushback, pending_zones,
                                     #   active_zone_ids, current_zone, intent,
                                     #   query_relation
    turn_extraction: Optional[TurnExtraction]  # Pydantic: new_image_detected,
                                               #   active_zone_image_changed,
                                               #   current_image_hash, query_relation,
                                               #   raw_result, target_zone_id,
                                               #   switch_back_to_turn
    world_model: Annotated[WorldModel, merge_world_model]  # Pydantic: images,
                                     #   zone_sessions, current_extraction,
                                     #   extraction_history, zone_image_hashes,
                                     #   zones_surface_objects_bbox, placement_slots,
                                     #   plant_candidates, plant_placement,
                                     #   inpainted_images, entities, constraints,
                                     #   current_recommendation, result_history
    metadata: Annotated[ExecutionMetadata, merge_metadata]  # fresh each turn
    last_tool_agent_error: Any                              # None each turn
```

---

## Persistence Architecture: What Lives Where

The backend DB stores only the `conversations.world_model` JSON column. The
intelligence layer fields that must persist across turns are embedded in that JSON
under underscore-prefixed keys. The backend's `_dict_to_world_model()` silently
ignores unknown keys, so these pass through without conflict.

**Stored in `conversations.world_model` JSON (written by result extractor,
read by translator):**

```json
{
    "current_recommendation": {...},
    "result_history": [...],
    "entities": {...},
    "constraints": {...},
    "current_extraction": {...},
    "extraction_history": {"1": {...}},

    "_interaction_state": {
        "active_zone_id": "living_room_1",
        "turn_count": 3,
        "clarification_needed": false,
        "clarification_question": null,
        "pending_pushback": null,
        "pending_zones": [...],
        "active_zone_ids": ["living_room_1"],
        "current_zone": {...},
        "intent": null,
        "query_relation": null
    },
    "_zone_sessions": {
        "living_room_1": {
            "zone_id": "living_room_1",
            "user_label": "Living Room",
            "status": "active",
            "zone_request": {...},
            "image_index": 0,
            "current_recommendation": null,
            "recommendation_history": [],
            "turn_activated": 1
        }
    },
    "_zone_image_hashes": {
        "living_room_1": "abc123def456..."
    },
    "_zones_surface_objects_bbox": {
        "living_room_1": {"sofa": [[0, 0, 100, 100]]}
    },
    "_placement_slots": {
        "living_room_1": {"slots": [...]}
    },
    "_inpainted_images": {
        "living_room_1": "/abs/path/to/inpainted.jpg"
    },
    "_images_metadata": {
        "0": {
            "image_id": "img_upload_abc",
            "file_url": "/uploads/abc.jpg",
            "file_hash": "abc123...",
            "image_analysed": true,
            "depth_image_path": "/tmp/plant_depth_maps/abc123_depth_map.jpg"
        }
    }
}
```

**Field-by-field persistence classification for every intelligence layer field:**

| Intelligence Layer Field                  | Source                                       | Notes                                                              |
|-------------------------------------------|----------------------------------------------|--------------------------------------------------------------------|
| `messages`                                | DB messages table                            | Converted to LangChain HumanMessage/AIMessage                     |
| `session.user_id`                         | Backend SessionContext.user_id               | Direct copy                                                        |
| `session.tier`                            | Backend SessionContext.tier                  | Direct copy — same Literal values                                  |
| `session.preferences`                     | Backend SessionContext.preferences           | Direct copy                                                        |
| `interaction.active_zone_id`              | `_interaction_state`                         | Restored from JSON                                                 |
| `interaction.turn_count`                  | `_interaction_state`                         | Restored from JSON; fallback to turn_signals on first turn        |
| `interaction.clarification_needed`        | `_interaction_state`                         | Restored from JSON                                                 |
| `interaction.clarification_question`      | `_interaction_state`                         | Restored from JSON                                                 |
| `interaction.pending_pushback`            | `_interaction_state`                         | Nested Pydantic — PendingPushback.model_validate on restore       |
| `interaction.intent`                      | `_interaction_state`                         | Restored from JSON                                                 |
| `interaction.query_relation`              | `_interaction_state`                         | Restored from JSON                                                 |
| `interaction.current_zone`                | Derived from zone_sessions                   | Never stored — re-derived each turn to prevent drift              |
| `interaction.pending_zones`               | Derived from zone_sessions                   | Never stored — re-derived each turn to prevent drift              |
| `interaction.active_zone_ids`             | Derived from active_zone_id                  | Never stored — re-derived each turn to prevent drift              |
| `turn_extraction.new_image_detected`      | Computed from turn_signals.has_new_image     | Fresh each turn                                                    |
| `turn_extraction.current_image_hash`      | Computed from current_attachments            | Fresh each turn                                                    |
| `turn_extraction.active_zone_image_changed` | Computed — see logic below                 | Fresh each turn                                                    |
| `turn_extraction.query_relation`          | Default "continuation"                       | classification_node overwrites                                    |
| `turn_extraction.raw_result`              | None                                         | extraction_node sets                                               |
| `turn_extraction.target_zone_id`          | None                                         | classification_node sets on zone_transition                        |
| `turn_extraction.switch_back_to_turn`     | None                                         | classification_node sets on context_switch_back                   |
| `world_model.current_extraction`          | Backend WorldModel.current_extraction        | Direct copy                                                        |
| `world_model.extraction_history`          | Backend WorldModel.extraction_history        | Direct copy                                                        |
| `world_model.entities`                    | Backend WorldModel.entities                  | Direct copy                                                        |
| `world_model.constraints`                 | Backend WorldModel.constraints               | Direct copy                                                        |
| `world_model.current_recommendation`      | Backend WorldModel.current_recommendation    | Direct copy                                                        |
| `world_model.result_history`              | Backend WorldModel.result_history            | Direct copy                                                        |
| `world_model.zone_sessions`               | `_zone_sessions`                             | ZoneSession.model_validate per entry                              |
| `world_model.zone_image_hashes`           | `_zone_image_hashes`                         | Restored from JSON                                                 |
| `world_model.zones_surface_objects_bbox`  | `_zones_surface_objects_bbox`                | Restored from JSON                                                 |
| `world_model.placement_slots`             | `_placement_slots`                           | **Persistent** — NOT ephemeral; cleanup_node does not clear it   |
| `world_model.inpainted_images`            | `_inpainted_images`                          | Restored from JSON                                                 |
| `world_model.images`                      | `_images_metadata` + current_attachments     | Built by _build_images; includes depth_image restoration         |
| `world_model.plant_candidates`            | None                                         | **Ephemeral** — cleanup_node clears per active_zone_id each turn |
| `world_model.plant_placement`             | None                                         | **Ephemeral** — cleanup_node clears per active_zone_id each turn |
| `metadata`                                | Fresh ExecutionMetadata()                    | Reset each turn                                                    |
| `last_tool_agent_error`                   | None                                         | Reset each turn                                                    |

**Why `placement_slots` is NOT None:** Unlike `plant_candidates` and `plant_placement`
which cleanup_node explicitly clears after every turn, `placement_slots` is
documented in the cleanup_node PRD as persistent — it is expensive (derived from
image analysis via `perform_placement_identification`) and preserved across turns
unless a new image arrives. The translator must restore it from `_placement_slots`.
If absent (first turn, or before first image analysis), it is `None`.

**Why `_images_metadata` stores `depth_image_path`:** After `image_analysis_node`
runs, it writes an updated `ImageSchema` with `depth_image` set to an `ImageRecord`
whose `image_path` points to the generated depth map on disk. Downstream tools
(`perform_placement_identification`, inpainting tools) read `image_schema.depth_image`
to get the depth map path. If the translator does not restore `depth_image` from
stored metadata, those tools will find `depth_image=None` on turn 2+ and fail.
The `image_analysed=True` flag prevents `image_analysis_node` from re-running, but
it does not restore the depth image — only the translator can do that.

---

## What Is NOT Changing

- `ContextAssembler` core logic — unchanged except two small additions (Change 2)
- `ConversationService.get_world_model()` and `set_world_model()` — unchanged
- `StorageBackend` implementations — unchanged
- `ImagePathResolver` — used by translator for prior-turn images
- Intelligence layer code — unchanged
- All routes, auth, rate limiting — unchanged

---

## Change 1 — `app/ai/state.py` — Add `raw_world_model_json` Field

Add one field to the `SupervisorState` dataclass, after `current_attachments`:

```python
raw_world_model_json: dict = field(default_factory=dict)
# Raw JSON dict from conversations.world_model column, before any processing.
# Set by ContextAssembler before _dict_to_world_model() processes it.
# Contains both the standard backend WorldModel fields AND the underscore-prefixed
# intelligence layer persistence keys (_interaction_state, _zone_sessions, etc.).
# Read by BackendToIntelligenceTranslator to restore intelligence layer state.
# Never read by Sub-Phase 1 mock pipeline — backward compatible.
```

No other changes to `state.py`.

---

## Change 2 — `app/ai/context_assembler.py` — Two Additions

### 2.1 — Store raw world_model dict before processing

In `assemble()`, immediately after loading `world_model_dict` from DB
**and before** calling `_dict_to_world_model()`, add:

```python
# Step 1: Load world model from DB
world_model_dict = await conv_service.get_world_model(conversation_id)

# Store raw dict BEFORE processing — translator needs the _prefixed keys
raw_world_model_json = world_model_dict or {}          # ← ADD THIS LINE

world_model = self._dict_to_world_model(world_model_dict)
```

Then at the bottom of `assemble()`, when constructing `SupervisorState`, add:

```python
return SupervisorState(
    messages=messages,
    session=SessionContext(...),
    world_model=world_model,
    turn_signals=turn_signals,
    current_message=content,
    current_attachments=current_attachments,
    raw_world_model_json=raw_world_model_json,  # ← ADD THIS
)
```

### 2.2 — Exclude pending and processing messages from history

Change the message filter from:

```python
if m.status != "failed"
```

To:

```python
if m.status == "completed"
```

**Rationale:** The route handler creates a pending assistant message before firing
the background task. Without this filter, the message history passed to the
intelligence layer contains an empty assistant message (`content=""`, `status="pending"`)
at the end. This confuses the LLM into thinking it already responded. Only
`status="completed"` messages represent real conversation history.

---

## Change 3 — `app/ai/state_translator.py` — New File

```python
"""
State Translator — Backend SupervisorState → Intelligence Layer SupervisorState.

Called by AIOrchestrator before graph.ainvoke() when AI_MOCK_MODE=False.
Converts the backend's dataclass-based state into the intelligence layer's
TypedDict + Pydantic model shape.

Responsibilities:
  1. Convert message dicts to LangChain HumanMessage/AIMessage objects
  2. Build intelligence layer SessionContext Pydantic model
  3. Restore InteractionState from _interaction_state in world_model JSON
  4. Build TurnExtraction with computed image signal fields
  5. Build intelligence layer WorldModel including all fields
  6. Return fully assembled intelligence layer SupervisorState TypedDict

Never raises — errors produce safe defaults and are logged.
"""

import logging
from typing import Optional, Any

from langchain_core.messages import AIMessage, HumanMessage

from app.ai.state import SupervisorState as BackendSupervisorState
from app.services.image_path_resolver import ImagePathResolver

logger = logging.getLogger(__name__)


class BackendToIntelligenceTranslator:
    """
    Converts a backend SupervisorState dataclass to the intelligence layer's
    SupervisorState TypedDict for graph.ainvoke().

    One instance can be reused across turns — it holds only stateless helpers.
    """

    def __init__(self):
        self._image_resolver = ImagePathResolver()

    async def translate(
        self,
        backend_state: BackendSupervisorState,
    ) -> dict:
        """
        Translate a backend SupervisorState to an intelligence layer SupervisorState.

        Returns a plain dict matching the SupervisorState TypedDict shape.
        graph.ainvoke() accepts this dict directly.

        Args:
            backend_state: Fully assembled backend state from ContextAssembler.
                           Must have raw_world_model_json populated (PRD v2.5 Change 2).

        Returns:
            dict matching intelligence layer SupervisorState TypedDict.
        """
        # Import intelligence layer types here — not at module level.
        # This is intentional: the intelligence layer is imported only when
        # AI_MOCK_MODE=False. Importing at module level would crash Sub-Phase 1.
        from recommender.agents.supervisor.state import (
            ExecutionMetadata,
            InteractionState,
            PendingPushback,
            SessionContext as ILSessionContext,
            TurnExtraction,
            WorldModel as ILWorldModel,
            ZoneSession,
        )
        from recommender.graph_schema import ImageRecord, ImageSchema

        raw = backend_state.raw_world_model_json or {}

        messages = self._build_messages(backend_state)
        session = self._build_session(backend_state, ILSessionContext)
        interaction = self._build_interaction(
            raw, backend_state, InteractionState, PendingPushback, ZoneSession
        )
        turn_extraction = self._build_turn_extraction(
            backend_state, raw, interaction, TurnExtraction
        )
        world_model = await self._build_world_model(
            backend_state, raw, ImageRecord, ImageSchema, ILWorldModel, ZoneSession
        )

        return {
            "messages": messages,
            "session": session,
            "interaction": interaction,
            "turn_extraction": turn_extraction,
            "world_model": world_model,
            "metadata": ExecutionMetadata(),
            "last_tool_agent_error": None,
        }

    # ══════════════════════════════════════════════════════════════════════════
    # Field builders
    # ══════════════════════════════════════════════════════════════════════════

    def _build_messages(self, backend_state: BackendSupervisorState) -> list:
        """
        Convert backend message dicts to LangChain message objects.

        Backend messages: {"role": "user"|"assistant", "content": "...", "created_at": "..."}

        Conversion rules:
          role="user"      → HumanMessage(content=content)
          role="assistant" → AIMessage(content=content)
          role="system"    → SKIP (injected by supervisor_node via MCP at runtime)
          content=""       → SKIP for assistant (defence in depth after Change 2.2)
        """
        messages = []
        for msg in backend_state.messages:
            role = msg.get("role", "")
            content = msg.get("content", "")

            if role == "user":
                messages.append(HumanMessage(content=content))
            elif role == "assistant":
                if not content:
                    continue
                messages.append(AIMessage(content=content))
            # system → skip

        return messages

    def _build_session(self, backend_state: BackendSupervisorState, ILSessionContext):
        """
        Build intelligence layer SessionContext from backend SessionContext.

        Field mapping (backend → intelligence layer):
          session.user_id     → user_id     (str, direct copy)
          session.tier        → tier        (str, direct copy — same Literal values)
          session.preferences → preferences (dict, direct copy; None → {})
        """
        return ILSessionContext(
            user_id=backend_state.session.user_id,
            tier=backend_state.session.tier,
            preferences=backend_state.session.preferences or {},
        )

    def _build_interaction(
        self,
        raw: dict,
        backend_state: BackendSupervisorState,
        InteractionState,
        PendingPushback,
        ZoneSession,
    ):
        """
        Restore InteractionState from _interaction_state in raw world_model JSON.

        First turn (no _interaction_state stored): returns a fresh InteractionState
        with turn_count from backend TurnSignals.

        Subsequent turns: restores all stored fields. PendingPushback is a nested
        Pydantic model and is validated separately.

        current_zone, pending_zones, and active_zone_ids are ALWAYS re-derived
        from the restored zone_sessions — they are never read directly from
        _interaction_state. This guarantees consistency and prevents drift when
        zone_sessions are updated by the graph between turns.
        """
        stored = raw.get("_interaction_state", {})
        zone_sessions_raw = raw.get("_zone_sessions", {})

        # Parse zone_sessions for deriving current_zone and pending_zones
        zone_sessions: dict = {}
        for zid, zdata in zone_sessions_raw.items():
            try:
                zone_sessions[zid] = ZoneSession.model_validate(zdata)
            except Exception:
                logger.warning(
                    "StateTranslator._build_interaction: "
                    "failed to parse ZoneSession for zone_id='%s' — skipping", zid
                )

        if not stored:
            # First turn — fresh InteractionState
            return InteractionState(
                turn_count=backend_state.turn_signals.turn_count,
                active_zone_id=None,
                clarification_needed=False,
                clarification_question=None,
                pending_pushback=None,
                pending_zones=[],
                active_zone_ids=[],
                current_zone=None,
                intent=None,
                query_relation=None,
            )

        active_zone_id: Optional[str] = stored.get("active_zone_id")

        # Restore PendingPushback (nested Pydantic model)
        pending_pushback = None
        pb_data = stored.get("pending_pushback")
        if pb_data:
            try:
                pending_pushback = PendingPushback.model_validate(pb_data)
            except Exception:
                logger.warning(
                    "StateTranslator._build_interaction: "
                    "failed to parse PendingPushback — clearing it"
                )

        # Derive current_zone from zone_sessions (authoritative source)
        current_zone: Optional[dict] = None
        if active_zone_id and active_zone_id in zone_sessions:
            current_zone = zone_sessions[active_zone_id].zone_request

        # Derive pending_zones from zone_sessions (authoritative source)
        pending_zones: list[dict] = [
            s.zone_request
            for s in zone_sessions.values()
            if s.status == "unstarted" and s.zone_request is not None
        ]

        # Derive active_zone_ids from active_zone_id
        active_zone_ids: list[str] = [active_zone_id] if active_zone_id else []

        return InteractionState(
            turn_count=stored.get("turn_count", backend_state.turn_signals.turn_count),
            active_zone_id=active_zone_id,
            clarification_needed=stored.get("clarification_needed", False),
            clarification_question=stored.get("clarification_question"),
            pending_pushback=pending_pushback,
            pending_zones=pending_zones,
            active_zone_ids=active_zone_ids,
            current_zone=current_zone,
            intent=stored.get("intent"),
            query_relation=stored.get("query_relation"),
        )

    def _build_turn_extraction(
        self,
        backend_state: BackendSupervisorState,
        raw: dict,
        interaction,
        TurnExtraction,
    ):
        """
        Build TurnExtraction with image signal fields computed fresh each turn.

        Fields set:
          new_image_detected       ← backend turn_signals.has_new_image
          current_image_hash       ← file_hash of first image in current_attachments;
                                     None if no image attachments this turn
          active_zone_image_changed ← computed (see logic below)
          query_relation           ← "continuation" (default; classification_node sets)
          raw_result               ← None (extraction_node sets)
          target_zone_id           ← None (classification_node sets on zone_transition)
          switch_back_to_turn      ← None (classification_node sets on context_switch_back)

        active_zone_image_changed logic:
          None  — no active zone; comparison not applicable
          False — no new image this turn (has_new_image=False)
          None  — active zone has no prior hash; merge_node treats as first-ever
                  image for this zone and links it
          False — new image hash matches stored hash for active zone
          True  — new image hash differs from stored hash for active zone
        """
        current_image_hash: Optional[str] = None
        for att in backend_state.current_attachments:
            if att.get("mime_type", "").startswith("image/"):
                current_image_hash = att.get("file_hash")
                break

        active_zone_id = getattr(interaction, "active_zone_id", None)
        zone_image_hashes = raw.get("_zone_image_hashes", {})
        active_zone_image_changed: Optional[bool] = None

        if active_zone_id is None:
            active_zone_image_changed = None
        elif not backend_state.turn_signals.has_new_image:
            active_zone_image_changed = False
        elif active_zone_id not in zone_image_hashes:
            active_zone_image_changed = None  # First image for this zone
        else:
            active_zone_image_changed = (current_image_hash != zone_image_hashes[active_zone_id])

        return TurnExtraction(
            raw_result=None,
            query_relation="continuation",
            new_image_detected=backend_state.turn_signals.has_new_image,
            active_zone_image_changed=active_zone_image_changed,
            current_image_hash=current_image_hash,
            switch_back_to_turn=None,
            target_zone_id=None,
        )

    async def _build_world_model(
        self,
        backend_state: BackendSupervisorState,
        raw: dict,
        ImageRecord,
        ImageSchema,
        ILWorldModel,
        ZoneSession,
    ):
        """
        Build intelligence layer WorldModel from backend WorldModel + raw JSON.

        Every field is accounted for — see the persistence table in the PRD header
        for the authoritative source of each field.
        """
        wm = backend_state.world_model

        # Fields copied directly from backend WorldModel
        current_extraction = wm.current_extraction
        extraction_history = wm.extraction_history or {}
        entities = wm.entities or {}
        constraints = wm.constraints or {}
        current_recommendation = wm.current_recommendation
        result_history = wm.result_history or []

        # Fields restored from _prefixed JSON keys
        zone_image_hashes: dict = raw.get("_zone_image_hashes", {})
        zones_surface_objects_bbox: dict = raw.get("_zones_surface_objects_bbox", {})
        inpainted_images: Optional[dict] = raw.get("_inpainted_images") or None

        # placement_slots: persistent across turns (NOT ephemeral).
        # cleanup_node does NOT clear this. Restored from _placement_slots.
        placement_slots: Optional[dict] = raw.get("_placement_slots") or None

        # Zone sessions
        zone_sessions_raw = raw.get("_zone_sessions", {})
        zone_sessions: Optional[dict] = None
        if zone_sessions_raw:
            zone_sessions = {}
            for zone_id, zone_data in zone_sessions_raw.items():
                try:
                    zone_sessions[zone_id] = ZoneSession.model_validate(zone_data)
                except Exception:
                    logger.warning(
                        "StateTranslator._build_world_model: "
                        "failed to parse ZoneSession for zone_id='%s' — skipping",
                        zone_id,
                    )

        # Images dict — built from prior metadata + current attachments
        images = await self._build_images(
            backend_state, raw, ImageRecord, ImageSchema
        )

        return ILWorldModel(
            current_extraction=current_extraction,
            extraction_history=extraction_history,
            zone_image_hashes=zone_image_hashes,
            images=images if images else None,
            current_recommendation=current_recommendation,
            result_history=result_history,
            entities=entities,
            constraints=constraints,
            zones_surface_objects_bbox=zones_surface_objects_bbox,
            inpainted_images=inpainted_images,
            placement_slots=placement_slots,
            zone_sessions=zone_sessions,
            # Ephemeral — always None at turn start (cleanup_node clears per zone):
            plant_candidates=None,
            plant_placement=None,
        )

    async def _build_images(
        self,
        backend_state: BackendSupervisorState,
        raw: dict,
        ImageRecord,
        ImageSchema,
    ) -> Optional[dict]:
        """
        Build the intelligence layer images dict from two sources:

        SOURCE 1 — _images_metadata (prior turns)
        -----------------------------------------
        Each entry in _images_metadata is keyed by string image index and contains:
          image_id         — string identifier for the image
          file_url         — original upload URL
          file_hash        — SHA-256 hex digest
          image_analysed   — bool; True if image_analysis_node has run on it
          depth_image_path — local filesystem path to the generated depth map.
                             Null/absent if depth map generation has not run or
                             failed. Must be restored into ImageSchema.depth_image
                             so downstream tools (perform_placement_identification,
                             inpainting) can access the depth map on turn 2+.

        The original_image local path is re-resolved via ImagePathResolver every
        turn because S3/MySQL temp file paths may change across server restarts.
        The depth_image_path is stable on local disk — no re-resolution needed.

        SOURCE 2 — current_attachments (this turn)
        ------------------------------------------
        Only image attachments (mime_type starts with "image/") are included.
        Deduplicated against _images_metadata by file_hash.
        New images get index = max(prior_indices) + 1; first image gets index 0.

        ImageRecord fields set on every record:
          image_id        — from metadata or derived from upload_id
          image_path      — resolved local filesystem path; empty string "" (not
                            None) if resolution fails — prevents AttributeError
                            before FileNotFoundError in the intelligence layer
          image_hash      — SHA-256 file_hash from upload metadata
          image_analysed  — True for prior analysed images; False for all new uploads

        ImageSchema fields set:
          original_image   — ImageRecord for the room photo
          depth_image      — ImageRecord pointing to the depth map; restored from
                             depth_image_path in _images_metadata for prior images;
                             None for current-turn images (not yet analysed)
          mask_image       — None (set by inpainting pipeline, not by translator)
          compressed_image — None (set by pipeline, not by translator)

        Returns None if no images exist.
        """
        images_metadata: dict = raw.get("_images_metadata", {})
        known_hashes: set[str] = set()
        images: dict = {}
        max_existing_index = -1

        # ── Build from prior _images_metadata ─────────────────────────────────
        for idx_str, meta in images_metadata.items():
            try:
                idx = int(idx_str)
            except (ValueError, TypeError):
                logger.warning(
                    "StateTranslator._build_images: "
                    "non-integer image index '%s' in _images_metadata — skipping",
                    idx_str,
                )
                continue

            max_existing_index = max(max_existing_index, idx)

            file_url = meta.get("file_url", "")
            file_hash = meta.get("file_hash", "")
            image_id = meta.get("image_id", file_hash or f"img_{idx}")
            image_analysed = bool(meta.get("image_analysed", False))
            depth_image_path: Optional[str] = meta.get("depth_image_path") or None

            if file_hash:
                known_hashes.add(file_hash)

            # Re-resolve local path — S3/MySQL temp paths may change across restarts
            local_path: str = await self._image_resolver.resolve(
                file_url=file_url,
                file_hash=file_hash or None,
            ) or ""
            # "" not None — prevents AttributeError before FileNotFoundError

            if not local_path:
                logger.warning(
                    "StateTranslator._build_images: "
                    "could not resolve local path for prior image idx=%d url='%s' "
                    "— image_analysis_node will fail for this image if it re-runs",
                    idx, file_url[:80],
                )

            original_record = ImageRecord(
                image_id=image_id,
                image_path=local_path,
                image_hash=file_hash or None,
                image_analysed=image_analysed,
            )

            # Restore depth_image from stored path (required by downstream tools)
            depth_record = None
            if depth_image_path:
                depth_record = ImageRecord(
                    image_id=f"{image_id}_depthmap",
                    image_path=depth_image_path,
                    image_hash=None,
                    image_analysed=True,
                )

            images[idx] = ImageSchema(
                original_image=original_record,
                depth_image=depth_record,
                mask_image=None,
                compressed_image=None,
            )

        # ── Add new images from current turn attachments ───────────────────────
        next_index = max_existing_index + 1

        for att in backend_state.current_attachments:
            mime = att.get("mime_type", "")
            if not mime.startswith("image/"):
                continue

            file_hash = att.get("file_hash", "")
            if file_hash and file_hash in known_hashes:
                logger.debug(
                    "StateTranslator._build_images: "
                    "attachment hash '%s' already in images dict — deduplicating",
                    file_hash[:16] if file_hash else "?",
                )
                continue

            local_path = att.get("local_image_path") or ""
            if not local_path:
                logger.warning(
                    "StateTranslator._build_images: "
                    "attachment upload_id='%s' has no local_image_path — "
                    "image_analysis_node will fail if it tries to open this image",
                    att.get("upload_id", "?"),
                )

            upload_id = att.get("upload_id", "")
            image_id = f"img_{upload_id}" if upload_id else f"img_{next_index}"

            images[next_index] = ImageSchema(
                original_image=ImageRecord(
                    image_id=image_id,
                    image_path=local_path,
                    image_hash=file_hash or None,
                    image_analysed=False,   # New upload — not yet analysed
                ),
                depth_image=None,           # Not yet generated
                mask_image=None,
                compressed_image=None,
            )

            if file_hash:
                known_hashes.add(file_hash)

            next_index += 1

        return images if images else None
```

---

## Change 4 — `app/ai/orchestrator.py` — Wire Translator

### 4.1 — Import

```python
from app.ai.state_translator import BackendToIntelligenceTranslator
```

### 4.2 — Replace the `else` branch in `process()`

Current code (raises `NotImplementedError`):

```python
else:
    raise NotImplementedError(...)
```

Replace with:

```python
else:
    from app.services.agent_event_bridge import AgentEventBridge
    from app.ai.langgraph_supervisor import run_langgraph_supervisor  # Sub-Phase 2 placeholder

    translator = BackendToIntelligenceTranslator()
    langgraph_state = await translator.translate(state)

    async with AgentEventBridge(
        redis=self.redis,
        conversation_id=conversation_id,
        message_id=assistant_message_id,
    ):
        result = await run_langgraph_supervisor(langgraph_state)
```

`BackendToIntelligenceTranslator` is instantiated per-request — it is stateless
and safe for concurrent requests. The `ImagePathResolver` inside it is also
stateless.

---

## Verification Checklist

### Unit tests for `BackendToIntelligenceTranslator`

```
_build_messages:
- [ ] user message dict → HumanMessage
- [ ] assistant message dict with content → AIMessage
- [ ] assistant message dict with empty content → skipped
- [ ] system message dict → skipped
- [ ] Mixed list produces correct LangChain sequence

_build_session:
- [ ] user_id, tier, preferences copied correctly
- [ ] preferences=None → empty dict

_build_interaction — first turn (no _interaction_state in raw):
- [ ] Returns fresh InteractionState
- [ ] turn_count from backend turn_signals
- [ ] active_zone_id=None, pending_pushback=None, clarification_needed=False
- [ ] current_zone=None, pending_zones=[], active_zone_ids=[]

_build_interaction — subsequent turns:
- [ ] active_zone_id restored from stored JSON
- [ ] turn_count restored from stored JSON (not from TurnSignals)
- [ ] clarification_needed and clarification_question restored
- [ ] PendingPushback restored correctly via model_validate
- [ ] PendingPushback parse failure → None, warning logged, no crash
- [ ] current_zone derived from zone_sessions[active_zone_id].zone_request
- [ ] pending_zones derived from zone_sessions where status=="unstarted"
- [ ] active_zone_ids=[active_zone_id] when set; [] when None
- [ ] ZoneSession parse failure in zone_sessions_raw → warning, skipped
- [ ] intent and query_relation restored from stored JSON

_build_turn_extraction:
- [ ] new_image_detected from turn_signals.has_new_image
- [ ] current_image_hash from first image attachment file_hash
- [ ] current_image_hash=None when no image attachments
- [ ] active_zone_image_changed=None when no active zone
- [ ] active_zone_image_changed=False when has_new_image=False
- [ ] active_zone_image_changed=None when active zone has no prior hash
- [ ] active_zone_image_changed=False when same hash as stored
- [ ] active_zone_image_changed=True when different hash from stored
- [ ] query_relation="continuation", raw_result=None, target_zone_id=None, switch_back_to_turn=None

_build_world_model:
- [ ] current_extraction, extraction_history, entities, constraints,
      current_recommendation, result_history — all copied from backend WorldModel
- [ ] zone_sessions restored from _zone_sessions via ZoneSession.model_validate
- [ ] ZoneSession parse failure → warning, skipped
- [ ] zone_image_hashes from _zone_image_hashes
- [ ] zones_surface_objects_bbox from _zones_surface_objects_bbox
- [ ] placement_slots from _placement_slots (None when absent or empty dict)
- [ ] inpainted_images from _inpainted_images (None when absent or empty dict)
- [ ] plant_candidates=None (ephemeral)
- [ ] plant_placement=None (ephemeral)

_build_images — prior images from _images_metadata:
- [ ] Integer index parsed correctly
- [ ] Non-integer index → warning, skipped
- [ ] original_image.image_id from metadata
- [ ] original_image.image_path re-resolved via ImagePathResolver each turn
- [ ] original_image.image_hash set from file_hash
- [ ] original_image.image_analysed from metadata flag
- [ ] Resolution failure → image_path="" (empty string, not None), warning logged
- [ ] depth_image set as ImageRecord when depth_image_path present in metadata
- [ ] depth_image.image_id = "{image_id}_depthmap"
- [ ] depth_image.image_path = depth_image_path from metadata
- [ ] depth_image=None when depth_image_path absent or null
- [ ] mask_image=None, compressed_image=None always
- [ ] file_hash added to known_hashes for deduplication

_build_images — current turn attachments:
- [ ] Non-image mime type → skipped
- [ ] Same file_hash as prior image → deduplicated
- [ ] New image at next_index = max_prior + 1
- [ ] First-ever image → index=0
- [ ] image_analysed=False always for current-turn images
- [ ] depth_image=None always for current-turn images
- [ ] image_path from local_image_path on attachment dict
- [ ] local_image_path=None → image_path="", warning logged
- [ ] image_hash set from file_hash
- [ ] No _images_metadata, no current attachments → returns None

translate() integration:
- [ ] Returns dict with exactly 7 keys:
      messages, session, interaction, turn_extraction,
      world_model, metadata, last_tool_agent_error
- [ ] metadata = fresh ExecutionMetadata()
- [ ] last_tool_agent_error = None
```

### Context assembler tests

```
- [ ] raw_world_model_json populated on returned SupervisorState
- [ ] raw_world_model_json is the raw dict from DB, not the processed WorldModel
- [ ] raw_world_model_json={} when DB returns None (first turn)
- [ ] message filter: pending assistant message excluded (status != "completed")
- [ ] message filter: completed messages included
```

---

## Implementation Order

```
Step 1 — app/ai/state.py
  Add raw_world_model_json field to SupervisorState dataclass.

Step 2 — app/ai/context_assembler.py
  Store raw dict before _dict_to_world_model().
  Change message filter to status == "completed".
  Add raw_world_model_json to SupervisorState construction.

Step 3 — app/ai/state_translator.py
  Create file exactly as specified.
  Unit-test each builder with mock inputs before moving to Step 4.

Step 4 — app/ai/orchestrator.py
  Import translator. Replace NotImplementedError with translator + bridge call.
  Verify AI_MOCK_MODE=True still runs mock pipeline (translator not called).
  Verify AI_MOCK_MODE=False calls translator and attempts langgraph_supervisor import.
```

---

## Hard Constraints

- Intelligence layer imports inside `translate()` only — never at module level
- `raw_world_model_json` must be the RAW dict from DB before `_dict_to_world_model()`
- Message filter must use `status == "completed"` not `status != "failed"`
- `image_path` must be empty string `""` (not `None`) when resolution fails
- `image_hash` must be set on every `ImageRecord` from the upload `file_hash`
- `depth_image` must be restored from `depth_image_path` in `_images_metadata`
  when present — downstream tools require it on turn 2+
- `depth_image=None` for all current-turn attachments (not yet analysed)
- `placement_slots` must be restored from `_placement_slots` — it is persistent
- `plant_candidates` and `plant_placement` must always be `None` — they are ephemeral
- `current_zone`, `pending_zones`, `active_zone_ids` must be derived from
  `zone_sessions` — never read from `_interaction_state` directly
- `ZoneSession` and `PendingPushback` parse failures must log and continue — not crash
- The translator is stateless — safe for concurrent request handling

---

*FloraMind Backend PRD v2.5 — State Translator for Intelligence Layer Integration*