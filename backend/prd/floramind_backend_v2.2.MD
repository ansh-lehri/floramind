# FloraMind Backend PRD — Delta v2.2
## Changes Required for Supervisor Agent Integration

> **Document Version:** 2.2 Delta (Sub-Phase 1 Additions)
> **Applies On Top Of:** PRD v2.1 (implement v2.1 first, then apply this delta)
> **Audience:** Claude Code (AI Coding Agent)
> **Status:** Final — implement exactly as written

---

## Purpose

This document describes the **only changes** required to the Sub-Phase 1 backend
to make it ready for the Sub-Phase 2 LangGraph supervisor agent. Every instruction
in PRD v2.1 remains valid. This document adds to it — it does not replace anything.

Read PRD v2.1 in full first. Then apply every change in this document.

---

## What Is NOT Changing

- All route handlers — unchanged
- WebSocket infrastructure — unchanged
- Stream manager and streaming event shapes — unchanged
- Upload service — unchanged
- Image analysis pipeline — unchanged
- Storage backends — unchanged
- DB migration `0002` — unchanged (JSON columns absorb new fields automatically)
- Rate limiting — unchanged
- Auth — unchanged
- All frozen components from Section 8 of v2.1 — unchanged

---

## Change 1 — `app/ai/state.py` — Extend WorldModel and SupervisorState

### 1.1 WorldModel — Add Two Fields

In the `WorldModel` dataclass, add these two fields **after** the existing
`uploaded_image_hash` field:

```python
@dataclass
class WorldModel:
    """The AI pipeline's persistent domain understanding of a conversation.

    Loaded from conversations.world_model at the start of every turn.
    Written back to conversations.world_model after every turn.
    Null fields are valid — first-turn conversations start with all nulls.
    """
    current_recommendation: Optional[dict] = None
    result_history: list = field(default_factory=list)
    room_analysis: Optional[RoomAnalysis] = None
    plant_candidates: list = field(default_factory=list)
    detected_spots: list = field(default_factory=list)
    entities: dict = field(default_factory=dict)
    constraints: dict = field(default_factory=dict)
    uploaded_image_url: Optional[str] = None
    uploaded_image_hash: Optional[str] = None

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
```

**Important:** Do not change any other field in `WorldModel`. Do not reorder
existing fields. Field order matters for `dataclasses.asdict()` serialisation.

### 1.2 SupervisorState — Add turn_extraction Field

In the `SupervisorState` dataclass, add this field **after** `current_attachments`:

```python
@dataclass
class SupervisorState:
    """Complete state passed to the AI pipeline for every turn."""
    messages: list = field(default_factory=list)
    session: SessionContext = field(default_factory=SessionContext)
    world_model: WorldModel = field(default_factory=WorldModel)
    turn_signals: TurnSignals = field(default_factory=TurnSignals)
    current_message: str = ""
    current_attachments: list = field(default_factory=list)

    # ── New field for Sub-Phase 2 supervisor agent ───────────────────────────

    turn_extraction: Optional[dict] = None
    # The raw MultiZoneExtractionResult dict from the extraction LLM for THIS
    # turn only. Ephemeral — set fresh every turn by the supervisor's
    # extraction_node, never carried forward between turns.
    # Sub-Phase 1: always null (dummy pipeline does not populate it).
    # Sub-Phase 2: populated by extraction_node, used by merge logic,
    #              then superseded by world_model.current_extraction.
    # Subagents NEVER read from this field — they read from
    # world_model.current_extraction only.
```

---

## Change 2 — `app/ai/context_assembler.py` — Load New WorldModel Fields

### 2.1 `_dict_to_world_model` — Handle New Fields

The existing `_dict_to_world_model` method must be updated to load the two new
fields from the DB JSON. If the fields are absent (old conversations, first turn),
they must default correctly without raising.

Replace the existing `_dict_to_world_model` method with:

```python
def _dict_to_world_model(self, data: Optional[dict]) -> WorldModel:
    """Convert a raw dict from DB to a WorldModel dataclass."""
    if not data:
        return WorldModel()
    room_analysis_data = data.get("room_analysis")
    return WorldModel(
        current_recommendation=data.get("current_recommendation"),
        result_history=data.get("result_history", []),
        room_analysis=self._dict_to_room_analysis(room_analysis_data),
        plant_candidates=data.get("plant_candidates", []),
        detected_spots=data.get("detected_spots", []),
        entities=data.get("entities", {}),
        constraints=data.get("constraints", {}),
        uploaded_image_url=data.get("uploaded_image_url"),
        uploaded_image_hash=data.get("uploaded_image_hash"),
        # New fields — default to None/empty if absent (backward compatible)
        current_extraction=data.get("current_extraction"),
        extraction_history=data.get("extraction_history", {}),
    )
```

No other changes to `context_assembler.py`.

---

## Change 3 — `app/ai/orchestrator.py` — Handle New WorldModel Fields

### 3.1 `_merge_world_model` — Preserve New Fields Through Merge

The existing `_merge_world_model` method uses `dataclasses.replace(current)` which
copies all fields including the new ones. However, the method must explicitly handle
`current_extraction` and `extraction_history` to avoid them being silently dropped
or overwritten by world_model_updates from the dummy pipeline.

Replace the existing `_merge_world_model` method with:

```python
def _merge_world_model(
    self,
    current: WorldModel,
    updates: dict,
    state: SupervisorState,
) -> WorldModel:
    """Merge pipeline world_model_updates into the existing WorldModel.

    current_extraction and extraction_history are managed exclusively by the
    Sub-Phase 2 supervisor agent. This method never modifies them — it only
    preserves whatever is already in the WorldModel. The dummy pipeline in
    Sub-Phase 1 leaves them null/empty, which is correct.
    """
    import dataclasses
    wm = dataclasses.replace(current)  # shallow copy — preserves all fields

    if "current_recommendation" in updates:
        if wm.current_recommendation:
            wm.result_history = [*wm.result_history, wm.current_recommendation]
        wm.current_recommendation = updates["current_recommendation"]

    if "entities" in updates:
        wm.entities = {**wm.entities, **updates["entities"]}

    if "constraints" in updates:
        wm.constraints = {**wm.constraints, **updates["constraints"]}

    if "plant_candidates" in updates:
        wm.plant_candidates = updates["plant_candidates"]

    if "detected_spots" in updates:
        wm.detected_spots = updates["detected_spots"]

    # Always update image tracking if a new image was uploaded this turn
    if state.turn_signals.has_new_image and state.current_attachments:
        for att in state.current_attachments:
            if att.get("mime_type", "").startswith("image/"):
                wm.uploaded_image_url = att.get("file_url")
                wm.uploaded_image_hash = att.get("file_hash")
                break

    # current_extraction and extraction_history: never touched here.
    # Sub-Phase 2 supervisor manages these directly via LangGraph state.
    # dataclasses.replace() already copied them from current — they are preserved.

    return wm
```

---

## Change 4 — `app/ai/mock_responses.py` — Document New Fields Are Not Populated

The `run_dummy_pipeline` function returns a `world_model_updates` dict. In Sub-Phase
1 this dict must **not** include `current_extraction` or `extraction_history` —
these fields are managed only by the Sub-Phase 2 supervisor.

No code change is needed here — the existing dummy pipeline already does not include
these keys. This is documented explicitly so the implementing agent does not add them.

Add this comment inside `run_dummy_pipeline`, immediately before the
`world_model_updates` dict is built:

```python
# NOTE: current_extraction and extraction_history are intentionally absent.
# These fields are managed exclusively by the Sub-Phase 2 LangGraph supervisor.
# The dummy pipeline leaves them null/empty — this is correct for Sub-Phase 1.
world_model_updates = {
    "current_recommendation": {
        "plants": MOCK_PLANTS,
        "rendered_image_url": None,
    },
    "entities": {p["common_name"]: True for p in MOCK_PLANTS},
}
```

---

## Change 5 — WorldModel JSON Schema in DB

This is documentation only — no code change. The `conversations.world_model`
JSON column now has this complete schema:

```json
{
  "current_recommendation": null,
  "result_history": [],
  "room_analysis": null,
  "plant_candidates": [],
  "detected_spots": [],
  "entities": {},
  "constraints": {},
  "uploaded_image_url": null,
  "uploaded_image_hash": null,
  "current_extraction": null,
  "extraction_history": {}
}
```

`current_extraction` when populated will be a serialised `MultiZoneExtractionResult`
dict. Its internal structure is defined in `recommender/data_schemas_enums/graph_schema.py`
and is not validated by the backend — it is passed through opaquely.

`extraction_history` when populated will be a dict keyed by turn_count as a string:
```json
{
  "1": { "...MultiZoneExtractionResult dict..." },
  "4": { "...MultiZoneExtractionResult dict..." }
}
```

The backend stores and retrieves these as raw JSON — it does not parse or validate
their internal structure. Only the supervisor agent interprets them.

---

## Change 6 — Verification Checklist Additions

Add these items to Section 9.6 (Sub-Phase 2 Readiness) of v2.1:

```
Sub-Phase 2 Readiness (additional checks):
- [ ] WorldModel dataclass has current_extraction field (Optional[dict], default None)
- [ ] WorldModel dataclass has extraction_history field (dict, default empty dict)
- [ ] SupervisorState dataclass has turn_extraction field (Optional[dict], default None)
- [ ] _dict_to_world_model loads current_extraction from DB JSON without error
- [ ] _dict_to_world_model loads extraction_history from DB JSON without error
- [ ] Old conversations (no current_extraction key in JSON) load without error —
      current_extraction defaults to None, extraction_history defaults to {}
- [ ] _merge_world_model does not modify current_extraction or extraction_history
- [ ] dataclasses.asdict(world_model) includes current_extraction and extraction_history
      in the serialised dict written to conversations.world_model
- [ ] After a dummy pipeline turn, conversations.world_model JSON contains
      current_extraction: null and extraction_history: {} (not absent)
```

---

## Implementation Order for This Delta

Apply after PRD v2.1 is fully implemented and verified.

```
Step 1 — app/ai/state.py
  Add current_extraction and extraction_history to WorldModel.
  Add turn_extraction to SupervisorState.
  Verify: dataclasses.asdict(WorldModel()) includes all new fields with correct defaults.

Step 2 — app/ai/context_assembler.py
  Replace _dict_to_world_model with updated version.
  Verify: loading an old world_model dict (no new keys) returns WorldModel with
          current_extraction=None, extraction_history={}.

Step 3 — app/ai/orchestrator.py
  Replace _merge_world_model with updated version.
  Verify: after a dummy pipeline turn, world_model written to DB contains
          current_extraction and extraction_history keys (null and {} respectively).

Step 4 — app/ai/mock_responses.py
  Add the comment. No functional change.

Step 5 — Run full verification checklist from v2.1 Section 9 plus additions above.
```

---

## Hard Constraints For This Delta

- Do not add any LangGraph imports to any backend file
- Do not add any supervisor logic to orchestrator, pipeline, or context assembler
- Do not validate or parse the contents of current_extraction or extraction_history
  in any backend file — treat them as opaque JSON blobs
- Do not remove any existing field from WorldModel or SupervisorState
- Do not change TurnSignals — it is complete as-is for Sub-Phase 1
- The dummy pipeline must continue to work identically after these changes

---

*FloraMind Backend PRD Delta v2.2 — Sub-Phase 1 Additions for Supervisor Readiness*