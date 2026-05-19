# Plan: Implement merge_node.py per PRD (Revised)

## Context

merge_node is the decision center of the FloraMind supervisor graph. It runs
after extraction_node and classification_node (parallel), reconciles their
outputs with the workspace, and produces correct state transitions before
supervisor_node runs. Pure Python — no LLM, no async calls. Never crashes.

---

## Files to Create

```
recommender/agents/supervisor/nodes/merge_node.py
recommender/test/test_merge_node.py
```

## Files Referenced (read-only)

```
state.py        — SupervisorState, ZoneSession, InteractionState, TurnExtraction,
                  WorldModel, ExecutionMetadata, PendingPushback,
                  merge_world_model, merge_metadata, _merge_zone_session
user_schema.py  — MultiZoneExtractionResult, ZoneRequest, GlobalConstraints
```

---

## Critical Implementation Notes

### Return format

```python
return {
    "interaction": InteractionState(...),   # full overwrite — always return complete object
    "world_model": WorldModel(              # sparse via merge_world_model reducer
        zone_sessions={...},
        current_extraction=...,
        extraction_history={...},
        zone_image_hashes={...},
        constraints={...},
    ),
    "metadata": ExecutionMetadata(tools_called=["merge_node"]),
}
```

- `interaction` uses **overwrite** semantics — MUST return a complete
  `InteractionState`, preserving `turn_count`, `intent`, and all fields
  merge_node does not own. Always use `interaction.model_copy(update=updates)`.
- `world_model` uses the `merge_world_model` reducer — return only changed
  fields; fields left as `None`/default are ignored by the reducer.
- **IMPORTANT:** Use `if v is not None` (not `if v`) when filtering
  `world_model_updates`. Empty dict `{}` and `False` are legitimate values
  that must be passed through to the reducer. `None` is the only sentinel
  meaning "don't update this field".

### `_merge_zone_session` — recommendation history

`_merge_zone_session` accumulates `recommendation_history` ONLY via the
rotation trigger: when `update.current_recommendation is not None`, it
rotates the existing recommendation to history, then sets the new one.

There is NO reducer path to achieve "rotate old rec to history AND set
`current = None`" in one atomic step through the reducer.

**Resolution for `new_recommendation` branch:** merge_node MUST manually
rotate the recommendation in Python before returning. Build a new
`ZoneSession` with `recommendation_history` containing the old recommendation
appended, and `current_recommendation = None`. Do NOT defer this to the tool.

**Why deferring is wrong:** If merge_node returns nothing for
`new_recommendation`, `supervisor_node` reads state and sees
`current_recommendation` is still set. The supervisor has no clean signal
that it must generate a fresh recommendation — it may decide to discuss the
existing one instead. Clearing immediately gives the supervisor an unambiguous
signal.

### `_merge_zone_session` — default-value clobbering

Passing a full `ZoneSession` object causes `model_dump(exclude_none=False)`
which includes `status="unstarted"` (not `None`) and would overwrite the
actual status.

**Decision:** For all per-zone updates in `zone_sessions`, build **complete**
`ZoneSession` objects with ALL fields explicitly copied from the current
session, changing only the intended fields. Example:

```python
updated_session = ZoneSession(
    zone_id=current_session.zone_id,
    user_label=current_session.user_label,
    status="active",                          # only this changes
    zone_request=current_session.zone_request,
    image_index=current_session.image_index,
    current_recommendation=current_session.current_recommendation,
    recommendation_history=current_session.recommendation_history,
    turn_activated=current_session.turn_activated or turn_count,
)
```

### `pending_pushback` clearing — centralised in main function

Do NOT clear `pending_pushback` inside individual branch handlers (except
`user_override` and `new_context` which have their own semantics).

Instead, add one centralised step in the main function after branch dispatch:

```python
# After branch dispatch — clear abandoned pushback on all branches
# except user_override (which clears it explicitly with compliance note)
if query_relation != "user_override" and interaction.pending_pushback is not None:
    interaction_updates["pending_pushback"] = None
```

This ensures `pending_pushback` is cleared when the user makes a refinement,
zone_transition, or new_recommendation while a pushback is pending — meaning
they moved on and the pushback is abandoned.

### `clarification_question` — four semantic uses

This single field carries four distinct signals. The supervisor prompt must
handle all four. Document them with a comment block in the node:

```python
# clarification_question semantic values:
#   "zone_selection"   → multiple zones detected, emit zone_selection UI event
#   "need_more_info"   → no zones found, supervisor asks user to describe space
#   "zone_reactivated" → revisiting completed zone, supervisor opens with
#                        "Back to your X..." acknowledgement
#   <string>           → compliance_note from user_override, supervisor appends
#                        to recommendation response then clears this field
```

### `_handle_image` — return, do not mutate

`_handle_image` MUST return updated dicts rather than mutating in place.
Mutation of passed dicts is an antipattern that makes testing harder and
creates subtle bugs.

```python
def _handle_image(...) -> tuple[dict, dict]:
    # returns (updated_sessions_update, updated_zone_image_hashes_update)
```

Caller pattern:

```python
sessions_update, zone_image_hashes_update = _handle_image(
    effective_interaction, world_model, turn_extraction,
    sessions_update, zone_image_hashes_update,
)
```

### `_accumulate_global_constraints` — recursive merge required

`global_constraints` has nested structure (`safety`, `maintenance_lifestyle`,
etc. are dicts). A flat `{**existing, **delta}` merge overwrites entire
nested dicts and loses prior fields within them.

**Fix:** Reuse `_deep_merge_zone_request` (or extract a shared
`_deep_merge_dicts` helper that both functions call).

```python
def _accumulate_global_constraints(parsed, existing_constraints: dict) -> dict:
    if not parsed or not parsed.global_constraints:
        return {}
    delta = {
        k: v
        for k, v in parsed.global_constraints.model_dump(mode="json").items()
        if v is not None
    }
    return _deep_merge_zone_request(existing_constraints, delta)
```

### Combined intent on `zone_transition` — merge extraction delta

When classification outputs `zone_transition` and extraction also contains
a delta for the target zone (combined intent: "Now my bedroom — easy plants"),
merge_node must apply the extraction delta to the target zone after activating
it. Otherwise the refinement content is dropped.

This applies only when the target zone already exists in `zone_sessions`. For
brand new zones, the extraction result is already used to populate
`zone_request`.

---

## Implementation Order

### Step 1 — Helper functions (pure, individually testable)

```python
AGENT_NAME = "merge_node"

VALID_QUERY_RELATIONS = {
    "continuation", "refinement", "new_context", "zone_transition",
    "new_recommendation", "user_override", "context_switch_back",
}

# clarification_question semantic values — all four uses documented here:
#   "zone_selection"   → multiple zones detected, supervisor emits zone_selection UI event
#   "need_more_info"   → no zones extracted, supervisor asks user to describe their space
#   "zone_reactivated" → revisiting a completed/dismissed zone, supervisor opens with
#                        "Back to your X..." acknowledgement
#   <string>           → compliance_note from user_override; supervisor appends to
#                        recommendation response, then clears this field
```

```python
def _parse_extraction_result(raw_result: dict | None) -> MultiZoneExtractionResult | None:
    """
    Parse raw TurnExtraction.raw_result dict into MultiZoneExtractionResult.
    Returns None on any exception — callers handle None as "no extraction data".
    """
    # MultiZoneExtractionResult.model_validate(raw_result)
    # Return None on any exception (log warning with raw_result[:200] for debugging)
```

```python
def _deep_merge_zone_request(existing: dict, delta: dict) -> dict:
    """
    CRITICAL — most important helper. Tested exhaustively before use elsewhere.

    Recursively merge delta into existing. Rules per key in delta:
      delta_val is None                              → skip (keep existing)
      isinstance(delta_val, dict)
        and isinstance(existing.get(key), dict)      → recurse into sub-dict
      isinstance(delta_val, dict)
        and existing.get(key) is not a dict          → overwrite with delta_val
      isinstance(delta_val, list) and not delta_val  → skip (keep existing)
      isinstance(delta_val, list) and delta_val      → overwrite
      scalar non-None                                → overwrite

    Result: existing fields not in delta are preserved.
            new keys in delta are added.
            empty list and None in delta never overwrite existing values.
    """
```

```python
def _create_zone_session(
    zone_request: ZoneRequest,
    turn_count: int,
    status: str = "unstarted",
) -> ZoneSession:
    """
    Create a ZoneSession from a ZoneRequest.
    turn_activated is set only when status == "active".
    """
    # ZoneSession(
    #     zone_id=zone_request.zone_id,
    #     user_label=zone_request.user_label,
    #     status=status,
    #     zone_request=zone_request.model_dump(mode="json"),
    #     image_index=zone_request.linked_image_index,
    #     turn_activated=turn_count if status == "active" else None,
    # )
```

```python
def _find_image_index(
    current_image_hash: str,
    images: dict,
) -> int | str | None:
    """
    Find the key in world_model.images whose original_image.image_hash
    matches current_image_hash. Returns the key or None if not found.
    Logs a warning if not found — caller decides whether to proceed.
    """
    # Iterate images.items(), check image_schema.original_image.image_hash
    # Return key on match, None if no match found
```

```python
def _sync_interaction_helpers(
    zone_sessions: dict[str, ZoneSession],
    active_zone_id: str | None,
) -> dict:
    """
    Build the InteractionState helper fields that must always be in sync
    with zone_sessions. Called last before building the return value.

    Returns dict of updates to apply to interaction:
      current_zone   = zone_sessions[active_zone_id].zone_request if active_zone_id else None
      active_zone_ids = [active_zone_id] if active_zone_id else []
      pending_zones  = [s.zone_request for s in zone_sessions.values()
                        if s.status == "unstarted" and s.zone_request is not None]
    """
```

---

### Step 2 — Branch handlers

Each handler returns `(interaction_updates: dict, world_model_updates: dict)`.
Neither dict is complete — only fields being changed are included.

#### `_handle_user_override(interaction, world_model, turn_count) -> tuple[dict, dict]`

```
1. If interaction.pending_pushback is None:
     log warning: "user_override received but no pending_pushback — treating as continuation"
     return ({}, {})

2. pushback = interaction.pending_pushback
   delta = pushback.original_zone_request_delta        # may be empty dict {}
   active_zone_id = interaction.active_zone_id

3. If active_zone_id is None or active_zone_id not in world_model.zone_sessions:
     log warning: "user_override: no active zone to apply delta to"
     return ({"pending_pushback": None}, {})

4. existing_request = world_model.zone_sessions[active_zone_id].zone_request or {}
   merged_request = _deep_merge_zone_request(existing_request, delta) if delta else existing_request

5. Build updated_session — copy ALL fields from current session, change zone_request only:
     updated_session = ZoneSession(
         zone_id=current.zone_id,
         user_label=current.user_label,
         status=current.status,
         zone_request=merged_request,         # updated
         image_index=current.image_index,
         current_recommendation=current.current_recommendation,
         recommendation_history=current.recommendation_history,
         turn_activated=current.turn_activated,
     )

6. compliance_note = pushback.compliance_note   # None for DESIGN_CONCERN

7. interaction_updates = {
       "pending_pushback": None,
       "clarification_question": compliance_note,  # supervisor reads and appends, then clears
   }

8. world_model_updates = {
       "zone_sessions": {active_zone_id: updated_session},
       "current_extraction": merged_request,
   }
```

#### `_handle_new_context(interaction, world_model, raw_result_dict, turn_count) -> tuple[dict, dict]`

```
1. Store prior workspace in extraction_history BEFORE wiping:
     key = str(turn_count)
     snapshot = {
         "zone_sessions": {zid: s.model_dump() for zid, s in world_model.zone_sessions.items()},
         "active_zone_id": interaction.active_zone_id,
         "wiped_at_turn": turn_count,
     }
     (This is V2 groundwork for context_switch_back — prior workspace preserved)

2. parsed = _parse_extraction_result(raw_result_dict)

3. new_sessions: dict[str, ZoneSession] = {}
   zone_image_hashes_update: dict = {}

4. If parsed and parsed.zones:
     For each ZoneRequest zr in parsed.zones:
       new_sessions[zr.zone_id] = _create_zone_session(zr, turn_count, status="unstarted")
       If zr.linked_image_index is not None:
         image_schema = world_model.images.get(zr.linked_image_index) if world_model.images else None
         If image_schema:
           zone_image_hashes_update[zr.zone_id] = image_schema.original_image.image_hash

5. constraints_update = _accumulate_global_constraints(parsed, world_model.constraints)

6. Zone count decision — determines active_zone_id and clarification state:

     len(new_sessions) == 1:
       only_id = list(new_sessions.keys())[0]
       new_sessions[only_id] = ZoneSession(  # rebuild with active status
           zone_id=new_sessions[only_id].zone_id,
           user_label=new_sessions[only_id].user_label,
           status="active",
           zone_request=new_sessions[only_id].zone_request,
           image_index=new_sessions[only_id].image_index,
           turn_activated=turn_count,
       )
       active_zone_id = only_id
       current_extraction = new_sessions[only_id].zone_request
       clarification_needed = False
       clarification_question = None

     len(new_sessions) > 1:
       active_zone_id = None
       current_extraction = None
       clarification_needed = True
       clarification_question = "zone_selection"

     len(new_sessions) == 0:
       active_zone_id = None
       current_extraction = None
       clarification_needed = True
       clarification_question = "need_more_info"

7. interaction_updates = {
       "active_zone_id": active_zone_id,
       "clarification_needed": clarification_needed,
       "clarification_question": clarification_question,
       "pending_pushback": None,   # full workspace wipe clears any pending pushback
   }

8. world_model_updates = {
       "zone_sessions": new_sessions,           # {} if no zones found — correct, not filtered
       "current_extraction": current_extraction,
       "extraction_history": {key: snapshot},
       "zone_image_hashes": zone_image_hashes_update,
       "constraints": constraints_update,
   }
```

#### `_handle_zone_transition(interaction, world_model, turn_extraction, turn_count) -> tuple[dict, dict]`

```
1. target_zone_id = turn_extraction.target_zone_id
   If target_zone_id is None:
     log warning: "zone_transition received with no target_zone_id — falling back to continuation"
     return ({}, {})

2. active_zone_id = interaction.active_zone_id
   sessions_update: dict[str, ZoneSession] = {}
   clarification_question = None

3. Mark current active zone as complete (if set and exists):
     If active_zone_id and active_zone_id in world_model.zone_sessions:
       current = world_model.zone_sessions[active_zone_id]
       sessions_update[active_zone_id] = ZoneSession(
           zone_id=current.zone_id,
           user_label=current.user_label,
           status="complete",                        # only this changes
           zone_request=current.zone_request,
           image_index=current.image_index,
           current_recommendation=current.current_recommendation,
           recommendation_history=current.recommendation_history,
           turn_activated=current.turn_activated,
       )

4. If target_zone_id in world_model.zone_sessions:
     TARGET EXISTS — use stored zone data, do not re-extract
     target = world_model.zone_sessions[target_zone_id]
     prior_status = target.status

     If prior_status in ("complete", "has_recommendation", "dismissed"):
       clarification_question = "zone_reactivated"
       # Dismissed zones are reactivated here — user changed their mind
       log info: f"Reactivating zone '{target_zone_id}' from status '{prior_status}'"

     sessions_update[target_zone_id] = ZoneSession(
         zone_id=target.zone_id,
         user_label=target.user_label,
         status="active",
         zone_request=target.zone_request,          # preserved from prior work
         image_index=target.image_index,
         current_recommendation=target.current_recommendation,
         recommendation_history=target.recommendation_history,
         turn_activated=target.turn_activated or turn_count,  # set once
     )
     current_extraction = target.zone_request

     COMBINED INTENT — merge extraction delta for target zone if present:
     parsed = _parse_extraction_result(turn_extraction.raw_result)
     If parsed and parsed.zones:
       target_zr = next((zr for zr in parsed.zones if zr.zone_id == target_zone_id), None)
       If target_zr:
         delta_dict = target_zr.model_dump(mode="json")
         existing_req = target.zone_request or {}
         merged_req = _deep_merge_zone_request(existing_req, delta_dict)
         # Rebuild session with merged zone_request
         sessions_update[target_zone_id] = ZoneSession(
             ...all fields same as above...,
             zone_request=merged_req,               # updated with combined intent delta
         )
         current_extraction = merged_req

5. Else (target_zone_id NOT in world_model.zone_sessions — brand new zone):
     TARGET IS NEW — use extraction result to populate zone_request
     parsed = _parse_extraction_result(turn_extraction.raw_result)
     target_zr = None
     If parsed and parsed.zones:
       target_zr = next((zr for zr in parsed.zones if zr.zone_id == target_zone_id), None)

     sessions_update[target_zone_id] = ZoneSession(
         zone_id=target_zone_id,
         user_label=target_zr.user_label if target_zr else target_zone_id,
         status="active",
         zone_request=target_zr.model_dump(mode="json") if target_zr else None,
         image_index=target_zr.linked_image_index if target_zr else None,
         turn_activated=turn_count,
     )
     current_extraction = sessions_update[target_zone_id].zone_request

6. interaction_updates = {
       "active_zone_id": target_zone_id,
       "clarification_question": clarification_question,  # None or "zone_reactivated"
       "clarification_needed": False,
   }

7. world_model_updates = {
       "zone_sessions": sessions_update,
       "current_extraction": current_extraction,
   }
```

#### `_handle_new_recommendation(interaction, world_model) -> tuple[dict, dict]`

```
1. active_zone_id = interaction.active_zone_id
   If active_zone_id is None:
     log warning: "new_recommendation with no active_zone_id — falling back to continuation"
     return ({}, {})

2. If active_zone_id not in world_model.zone_sessions:
     log warning: "new_recommendation: active_zone_id not in zone_sessions — falling back"
     return ({}, {})

3. session = world_model.zone_sessions[active_zone_id]

4. MANUAL ROTATION — cannot use _merge_zone_session reducer for this:
     new_history = list(session.recommendation_history)
     If session.current_recommendation is not None:
       new_history.append(session.current_recommendation)

5. Build updated_session — copy ALL fields, clear current_recommendation:
     updated_session = ZoneSession(
         zone_id=session.zone_id,
         user_label=session.user_label,
         status=session.status,
         zone_request=session.zone_request,          # UNCHANGED — same inputs for fresh rec
         image_index=session.image_index,
         current_recommendation=None,                # cleared — supervisor must generate new
         recommendation_history=new_history,         # rotated manually
         turn_activated=session.turn_activated,
     )

6. return (
       {},                                            # no interaction changes
       {"zone_sessions": {active_zone_id: updated_session}},
   )
   # current_extraction UNCHANGED — same zone_request inputs drive the new recommendation
   # supervisor_node reads current_recommendation=None → naturally calls full_recommendation_tool
```

#### `_handle_refinement(interaction, world_model, raw_result_dict, turn_count) -> tuple[dict, dict]`

```
1. active_zone_id = interaction.active_zone_id
   If active_zone_id is None:
     return ({}, {})

2. parsed = _parse_extraction_result(raw_result_dict)
   If not parsed or not parsed.zones:
     return ({}, {})   # no delta to merge, treat as continuation

3. Find target ZoneRequest from extraction:
     target_zr = next(
         (zr for zr in parsed.zones if zr.zone_id == active_zone_id),
         parsed.zones[0],  # fallback to first zone if zone_id doesn't match
     )

4. existing_request = world_model.zone_sessions[active_zone_id].zone_request or {}
   delta_dict = target_zr.model_dump(mode="json")
   merged_request = _deep_merge_zone_request(existing_request, delta_dict)

5. session = world_model.zone_sessions[active_zone_id]
   updated_session = ZoneSession(
       zone_id=session.zone_id,
       user_label=session.user_label,
       status=session.status,
       zone_request=merged_request,                  # updated with delta
       image_index=session.image_index,
       current_recommendation=session.current_recommendation,
       recommendation_history=session.recommendation_history,
       turn_activated=session.turn_activated,
   )

6. constraints_update = _accumulate_global_constraints(parsed, world_model.constraints)

7. return (
       {},                                            # no interaction changes
       {
           "zone_sessions": {active_zone_id: updated_session},
           "current_extraction": merged_request,
           "constraints": constraints_update,
       },
   )
```

#### `_handle_continuation(interaction, world_model) -> tuple[dict, dict]`

```
1. No zone_session changes.
   No current_extraction changes.
   pending_pushback clearing is handled centrally in main function.

2. return ({}, {})
```

---

### Step 3 — Cross-cutting functions

#### `_handle_image(interaction, world_model, turn_extraction, sessions_update, zone_image_hashes_update) -> tuple[dict, dict]`

```
RETURNS (updated_sessions_update, updated_zone_image_hashes_update).
Do NOT mutate the passed dicts — return new/updated copies.

1. If not turn_extraction.new_image_detected:
     return (sessions_update, zone_image_hashes_update)   # no-op

2. active_zone_id = interaction.active_zone_id
   If active_zone_id is None:
     return (sessions_update, zone_image_hashes_update)
     # Case B — no active zone; Turn 1 multi-zone images already linked
     # by new_context branch via linked_image_index

3. current_image_hash = turn_extraction.current_image_hash
   active_zone_image_changed = turn_extraction.active_zone_image_changed

4. Case C — same image re-uploaded (active_zone_image_changed is False):
     updated_hashes = {**zone_image_hashes_update, active_zone_id: current_image_hash}
     log info: f"Same image re-uploaded for zone '{active_zone_id}' — no re-analysis needed"
     return (sessions_update, updated_hashes)
     # Do NOT clear zones_surface_objects_bbox — prior analysis is still valid

5. Case A/D — new or different image (active_zone_image_changed is True or None):
     image_index = _find_image_index(current_image_hash, world_model.images or {})
     If image_index is None:
       log warning: f"Image hash '{current_image_hash}' not found in world_model.images"
       return (sessions_update, zone_image_hashes_update)  # cannot link, skip

     Find current session — check sessions_update first (may have been updated by branch),
     then fall back to world_model.zone_sessions:
       base_session = sessions_update.get(active_zone_id) or world_model.zone_sessions.get(active_zone_id)
       If base_session is None:
         log warning: f"No session found for active zone '{active_zone_id}'"
         return (sessions_update, zone_image_hashes_update)

     Build updated session with new image_index — copy ALL other fields:
       updated_session = ZoneSession(
           zone_id=base_session.zone_id,
           user_label=base_session.user_label,
           status=base_session.status,
           zone_request=base_session.zone_request,
           image_index=image_index,                  # updated
           current_recommendation=base_session.current_recommendation,
           recommendation_history=base_session.recommendation_history,
           turn_activated=base_session.turn_activated,
       )

     updated_sessions = {**sessions_update, active_zone_id: updated_session}
     updated_hashes = {**zone_image_hashes_update, active_zone_id: current_image_hash}
     return (updated_sessions, updated_hashes)
```

#### `_detect_new_zones(parsed, zone_sessions, turn_count) -> dict`

```
Returns {zone_id: ZoneSession} for zones in parsed.zones NOT already in zone_sessions.
Caller merges this into sessions_update.

1. If parsed is None or not parsed.zones: return {}

2. result = {}
   For each ZoneRequest zr in parsed.zones:
     If zr.zone_id not in zone_sessions:
       result[zr.zone_id] = _create_zone_session(zr, turn_count, status="unstarted")
   return result
```

#### `_accumulate_global_constraints(parsed, existing_constraints: dict) -> dict`

```
Uses _deep_merge_zone_request for recursive nested merge.
Flat merge ({**existing, **delta}) is WRONG — it overwrites entire nested
sub-dicts (safety, maintenance_lifestyle etc.) losing prior fields within them.

1. If not parsed or not parsed.global_constraints: return {}

2. delta = {
       k: v
       for k, v in parsed.global_constraints.model_dump(mode="json").items()
       if v is not None
   }
   If not delta: return {}

3. return _deep_merge_zone_request(existing_constraints, delta)
   # Recursive merge: existing sub-fields preserved, delta sub-fields overwrite/add
```

---

### Step 4 — Main `merge_node` function

```python
def merge_node(state: SupervisorState, config: RunnableConfig) -> dict:
    interaction: InteractionState = state["interaction"]
    world_model: WorldModel = state["world_model"]
    turn_extraction: TurnExtraction = state.get("turn_extraction") or TurnExtraction()

    # ── STEP 1: Validate inputs ───────────────────────────────────────────────
    raw_result_dict = turn_extraction.raw_result
    query_relation = turn_extraction.query_relation or "continuation"

    if query_relation not in VALID_QUERY_RELATIONS:
        logger.warning(
            "Invalid query_relation '%s' — falling back to continuation", query_relation
        )
        query_relation = "continuation"

    # E5: Validate active_zone_id consistency
    active_zone_id = interaction.active_zone_id
    if active_zone_id and active_zone_id not in world_model.zone_sessions:
        logger.error(
            "active_zone_id '%s' not in zone_sessions — clearing to prevent corruption",
            active_zone_id,
        )
        active_zone_id = None
        interaction = interaction.model_copy(update={"active_zone_id": None})

    # ── STEP 2: Branch on query_relation ─────────────────────────────────────
    try:
        if query_relation == "user_override":
            interaction_updates, world_model_updates = _handle_user_override(
                interaction, world_model, interaction.turn_count
            )
        elif query_relation == "new_context":
            interaction_updates, world_model_updates = _handle_new_context(
                interaction, world_model, raw_result_dict, interaction.turn_count
            )
        elif query_relation == "zone_transition":
            interaction_updates, world_model_updates = _handle_zone_transition(
                interaction, world_model, turn_extraction, interaction.turn_count
            )
        elif query_relation == "new_recommendation":
            interaction_updates, world_model_updates = _handle_new_recommendation(
                interaction, world_model
            )
        elif query_relation == "refinement":
            interaction_updates, world_model_updates = _handle_refinement(
                interaction, world_model, raw_result_dict, interaction.turn_count
            )
        elif query_relation == "context_switch_back":
            # V1: context_switch_back is reserved. target_zone_id will be None,
            # so _handle_zone_transition falls back to continuation internally.
            # V2: restore from extraction_history[turn_extraction.switch_back_to_turn]
            logger.warning(
                "context_switch_back received — treating as zone_transition in V1 "
                "(will fall back to continuation as target_zone_id is None)"
            )
            interaction_updates, world_model_updates = _handle_zone_transition(
                interaction, world_model, turn_extraction, interaction.turn_count
            )
        else:
            # continuation + any unrecognised value
            interaction_updates, world_model_updates = _handle_continuation(
                interaction, world_model
            )
    except Exception:
        logger.exception(
            "Unhandled error in merge_node branch '%s' — falling back to empty updates",
            query_relation,
        )
        interaction_updates, world_model_updates = {}, {}

    # ── STEP 2.5: Clear abandoned pending_pushback ────────────────────────────
    # Any branch except user_override that runs while pending_pushback is set
    # means the user moved on — the pushback is abandoned and must be cleared.
    # user_override clears pending_pushback explicitly in its own handler.
    # new_context clears it explicitly in its handler (full wipe).
    # All other branches clear it here centrally.
    if (
        query_relation not in ("user_override", "new_context")
        and interaction.pending_pushback is not None
    ):
        interaction_updates["pending_pushback"] = None

    # ── STEP 3a: New zone detection ───────────────────────────────────────────
    # Skip for new_context (creates all zones explicitly) and zone_transition
    # (uses stored zone data; new zone creation handled inside the handler).
    sessions_update: dict = world_model_updates.get("zone_sessions", {})

    if query_relation not in ("new_context", "zone_transition"):
        parsed = _parse_extraction_result(raw_result_dict)
        # Check against BOTH existing sessions AND sessions already created
        # this turn to avoid creating duplicates
        all_sessions_so_far = {**world_model.zone_sessions, **sessions_update}
        new_zones = _detect_new_zones(parsed, all_sessions_so_far, interaction.turn_count)
        sessions_update = {**sessions_update, **new_zones}

    # ── STEP 3b: Image handling ───────────────────────────────────────────────
    zone_image_hashes_update: dict = world_model_updates.get("zone_image_hashes", {})
    # Use the active_zone_id AFTER branch updates (e.g. after zone_transition activated
    # a new zone, images must link to the new active zone, not the prior one)
    effective_active_zone_id = interaction_updates.get(
        "active_zone_id", interaction.active_zone_id
    )
    effective_interaction = interaction.model_copy(
        update={"active_zone_id": effective_active_zone_id}
    )
    sessions_update, zone_image_hashes_update = _handle_image(
        effective_interaction, world_model, turn_extraction,
        sessions_update, zone_image_hashes_update,
    )

    # ── STEP 3c: Zone selection check ─────────────────────────────────────────
    final_active_zone_id = interaction_updates.get(
        "active_zone_id", interaction.active_zone_id
    )
    all_sessions_final = {**world_model.zone_sessions, **sessions_update}

    if final_active_zone_id is None:
        unstarted = [
            zid for zid, s in all_sessions_final.items()
            if s.status == "unstarted"
        ]
        if unstarted:
            # Only set if branch handler did not already set clarification_needed
            if "clarification_needed" not in interaction_updates:
                interaction_updates["clarification_needed"] = True
                interaction_updates["clarification_question"] = "zone_selection"
        elif not all_sessions_final:
            logger.error(
                "merge_node: no active_zone_id and no zone_sessions after all processing "
                "— state is inconsistent"
            )

    # ── STEP 4: InteractionState sync ─────────────────────────────────────────
    # Always run last — ensures current_zone, active_zone_ids, pending_zones
    # reflect the final state of zone_sessions after all steps above.
    sync = _sync_interaction_helpers(all_sessions_final, final_active_zone_id)
    interaction_updates.update(sync)

    # ── Build return ──────────────────────────────────────────────────────────
    # Consolidate zone_sessions and zone_image_hashes from branch + cross-cutting steps.
    # Use explicit dict merge, not falsy check (empty dict is a valid value).
    branch_sessions = world_model_updates.get("zone_sessions", {})
    world_model_updates["zone_sessions"] = {**branch_sessions, **sessions_update}

    branch_hashes = world_model_updates.get("zone_image_hashes", {})
    world_model_updates["zone_image_hashes"] = {**branch_hashes, **zone_image_hashes_update}

    # Build InteractionState — model_copy preserves all fields merge_node does not own
    updated_interaction = interaction.model_copy(update=interaction_updates)

    # Build WorldModel — use `is not None` filter (not `if v`) so that empty dicts
    # and False booleans are passed through correctly to the merge_world_model reducer.
    # None is the sentinel meaning "don't update this field".
    wm_kwargs = {k: v for k, v in world_model_updates.items() if v is not None}
    updated_world_model = WorldModel(**wm_kwargs) if wm_kwargs else WorldModel()

    return {
        "interaction": updated_interaction,
        "world_model": updated_world_model,
        "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
    }
```

---

## Test File: `recommender/test/test_merge_node.py`

Follows pytest + class-based style of existing `test_supervisor_state.py`.
All tests pure Python — no LLM, no graph. Tests all cases from PRD §11.

### Structure

```
TestDeepMergeZoneRequest          — _deep_merge_zone_request (exhaustive)
TestParseExtractionResult         — _parse_extraction_result
TestSyncInteractionHelpers        — _sync_interaction_helpers
TestAccumulateGlobalConstraints   — _accumulate_global_constraints (nested merge)

TestUserOverride                  — PRD Group 1 (3 tests)
TestNewContext                    — PRD Group 2 (5 tests)
TestZoneTransition                — PRD Group 3 (5 tests + combined_intent)
TestNewRecommendation             — PRD Group 4 (3 tests)
TestRefinement                    — PRD Group 5 (4 tests)
TestContinuation                  — PRD Group 6 (2 tests)
TestImageHandling                 — PRD Group 7 (4 tests)
TestCrossCuttingAndEdgeCases      — PRD Group 8 (4 tests)
TestPendingPushbackClearing       — pushback cleared on all non-override branches
```

### Key test fixture pattern

```python
def _make_state(
    query_relation: str = "continuation",
    raw_result: dict | None = None,
    active_zone_id: str | None = None,
    zone_sessions: dict | None = None,
    images: dict | None = None,
    new_image_detected: bool = False,
    active_zone_image_changed: bool | None = None,
    current_image_hash: str | None = None,
    target_zone_id: str | None = None,
    pending_pushback: PendingPushback | None = None,
    turn_count: int = 1,
) -> SupervisorState:
    """Returns minimal SupervisorState with all required fields populated."""
```

### Additional tests required beyond PRD §11

```
TestDeepMergeZoneRequest — additional cases:
  test_nested_dict_merge_preserves_sibling_keys
    existing: {"safety": {"pets": "cats", "kids": False}}
    delta:    {"safety": {"budget": "low"}}
    result:   {"safety": {"pets": "cats", "kids": False, "budget": "low"}}
    (nested merge must not overwrite entire safety dict)

  test_empty_list_in_delta_does_not_overwrite
    existing: {"plants": ["Snake Plant"]}
    delta:    {"plants": []}
    result:   {"plants": ["Snake Plant"]}

  test_non_empty_list_in_delta_overwrites
    existing: {"plants": ["Snake Plant"]}
    delta:    {"plants": ["Pothos"]}
    result:   {"plants": ["Pothos"]}

TestNewRecommendation — verify rotation happens in merge_node:
  test_new_recommendation_rotates_to_history_immediately
    session.current_recommendation = {"plants": ["A"]}
    → after merge_node: current_recommendation=None
    → after merge_node: recommendation_history=[{"plants": ["A"]}]
    (do not defer to tool)

TestZoneTransition — combined intent:
  test_zone_transition_applies_extraction_delta_for_target
    target zone exists in zone_sessions with zone_request
    extraction also has a ZoneRequest for target_zone_id with maintenance delta
    → merged zone_request has maintenance constraint applied
    → prior zone_request fields preserved

TestPendingPushbackClearing:
  test_pushback_cleared_on_refinement
  test_pushback_cleared_on_zone_transition
  test_pushback_cleared_on_new_recommendation
  test_pushback_cleared_on_continuation
  test_pushback_NOT_cleared_on_user_override
    (user_override clears it explicitly with compliance_note handling)

TestAccumulateGlobalConstraints:
  test_nested_safety_fields_merged_not_overwritten
    existing: {"safety": {"pets_present": "cats"}}
    delta via parsed: {"safety": {"pet_safety_required": "strict"}}
    result: {"safety": {"pets_present": "cats", "pet_safety_required": "strict"}}
```

---

## Verification

```
Run pytest recommender/test/test_merge_node.py -v    — all tests pass
Run pytest recommender/test/test_supervisor_state.py — no regressions

Trace single-zone new_context:
  → zone activates immediately
  → active_zone_id set
  → current_extraction populated
  → clarification_needed=False

Trace multi-zone new_context:
  → clarification_needed=True
  → clarification_question="zone_selection"
  → all zones status="unstarted"

Trace refinement with nested delta:
  → _deep_merge_zone_request preserves existing non-None fields
  → delta non-None fields overwrite correctly
  → nested sub-dicts merged field-by-field (not replaced wholesale)

Trace user_override:
  → delta applied to zone_request
  → pending_pushback cleared
  → compliance_note stored in clarification_question

Trace new_recommendation:
  → current_recommendation rotated to history IMMEDIATELY in merge_node
  → current_recommendation=None after merge_node
  → zone_request unchanged
  → supervisor sees None and calls full_recommendation_tool

Trace zone_transition combined_intent ("Now bedroom — easy plants"):
  → bedroom activated
  → maintenance delta from extraction merged into bedroom.zone_request
  → prior living_room marked complete

Trace pending_pushback clearing:
  → any branch except user_override with pending_pushback set
  → pending_pushback=None in returned interaction
```