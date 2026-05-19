# FloraMind Supervisor — merge_node PRD
## Implementation Reference for Step 6

> **Document Type:** Node Implementation PRD
> **Location:** `recommender/agent/supervisor/nodes/merge_node.py`
> **Type:** Pure Python. No LLM. No external API calls.
> **Depends on:** state.py, extraction_node output, classification_node output
> **Status:** Final — implement exactly as written

---

## Table of Contents

1. [Responsibility](#1-responsibility)
2. [What merge_node Receives](#2-what-merge_node-receives)
3. [What merge_node Writes](#3-what-merge_node-writes)
4. [Complete Decision Tree](#4-complete-decision-tree)
5. [Per query_relation Logic](#5-per-query_relation-logic)
6. [Cross-Cutting Concerns](#6-cross-cutting-concerns)
7. [Edge Cases](#7-edge-cases)
8. [Error Handling](#8-error-handling)
9. [What merge_node Does NOT Do](#9-what-merge_node-does-not-do)
10. [Implementation Order](#10-implementation-order)
11. [Tests Required](#11-tests-required)

---

## 1. Responsibility

`merge_node` is the **decision center** of the supervisor graph. It runs after
`extraction_node` and `classification_node` complete in parallel. It reconciles
their outputs with the existing workspace state and produces the correct state
transitions before `supervisor_node` runs.

It answers one question: **"Given what the user said and how it was classified,
what should the workspace look like before the supervisor acts?"**

It is pure Python — no LLM, no Replicate, no external calls. Every decision is
deterministic and independently testable.

---

## 2. What merge_node Receives

All inputs come from `SupervisorState`. No external reads.

```python
# From turn_extraction (outputs of the two parallel LLM calls)
turn_extraction.raw_result              # MultiZoneExtractionResult dict or None
turn_extraction.query_relation          # one of 7 values
turn_extraction.target_zone_id         # str or None (zone_transition only)
turn_extraction.new_image_detected     # bool
turn_extraction.active_zone_image_changed  # bool | None
turn_extraction.current_image_hash     # str | None

# From interaction
interaction.active_zone_id             # str or None
interaction.turn_count                 # int
interaction.pending_pushback           # PendingPushback or None

# From world_model
world_model.zone_sessions              # dict[str, ZoneSession]
world_model.zone_image_hashes          # dict[str, str]
world_model.images                     # dict[str|int, ImageSchema] or None
world_model.current_extraction         # dict or None
world_model.extraction_history         # dict
```

---

## 3. What merge_node Writes

`merge_node` writes to these state fields only. Nothing else.

```python
# InteractionState (full overwrite)
interaction.active_zone_id             # updated when zone changes
interaction.clarification_needed       # True when zone selection needed
interaction.clarification_question     # set when clarification_needed=True
interaction.active_zone_ids            # list of active zone_ids
interaction.current_zone               # ZoneRequest dict of active zone
interaction.pending_zones              # list of unstarted ZoneRequest dicts
interaction.pending_pushback           # cleared on user_override

# WorldModel (via merge reducer — partial updates only)
world_model.zone_sessions              # created/updated zone entries
world_model.current_extraction         # updated per zone transition/merge
world_model.extraction_history         # updated on new_context
world_model.zone_image_hashes          # updated when image arrives
world_model.images                     # NOT written here (orchestrator owns)

# ExecutionMetadata
metadata.tools_called                  # ["merge_node"]
```

---

## 4. Complete Decision Tree

```
merge_node entry
        │
        ▼
┌─────────────────────────────────────────────────────┐
│ STEP 1 — Validate inputs                            │
│   raw_result parseable? query_relation valid?       │
│   If not → fallback to continuation                 │
└─────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────┐
│ STEP 2 — Branch on query_relation                   │
└─────────────────────────────────────────────────────┘
        │
        ├── "user_override"      → Section 5.1
        ├── "new_context"        → Section 5.2
        ├── "zone_transition"    → Section 5.3
        ├── "new_recommendation" → Section 5.4
        ├── "refinement"         → Section 5.5
        ├── "continuation"       → Section 5.6
        └── "context_switch_back"→ Section 5.7 (V2 stub)
                │
                ▼
┌─────────────────────────────────────────────────────┐
│ STEP 3 — Post-branch: new zone detection            │
│   For ALL branches except new_context and           │
│   zone_transition: check raw_result for zone_ids    │
│   not yet in zone_sessions → create new ZoneSessions│
└─────────────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────┐
│ STEP 4 — Image handling                             │
│   If new_image_detected → link to active zone       │
│   Update zone_image_hashes                          │
│   Update zone_sessions[active].image_index          │
└─────────────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────┐
│ STEP 5 — Zone selection check                       │
│   If active_zone_id is None AND zone_sessions       │
│   has unstarted zones → clarification_needed = True │
│   If active_zone_id is None AND zone_sessions empty │
│   → something went wrong, log error                 │
└─────────────────────────────────────────────────────┘
                │
                ▼
┌─────────────────────────────────────────────────────┐
│ STEP 6 — Sync InteractionState helpers              │
│   current_zone = zone_sessions[active_zone_id]      │
│   pending_zones = all unstarted zone_requests       │
│   active_zone_ids = [active_zone_id] if set         │
└─────────────────────────────────────────────────────┘
                │
                ▼
             return state updates
```

---

## 5. Per query_relation Logic

### 5.1 — user_override

**What happened:** User re-asserted a request the supervisor pushed back on.
The system must comply, apply the original request delta, and clear the pushback.

**Precondition:** `interaction.pending_pushback` must be set. If it is None
when `user_override` is detected, treat as `continuation` — something went wrong.

```
READ:
  pending_pushback.original_zone_request_delta
  pending_pushback.compliance_note
  pending_pushback.pushback_category

ACTIONS:
  1. Deep merge original_zone_request_delta into
     zone_sessions[active_zone_id].zone_request
     (same merge logic as refinement — non-None fields overwrite)

  2. Update current_extraction to reflect merged zone_request

  3. Store compliance_note in a temporary field for supervisor to use:
     Set interaction.clarification_question = compliance_note
     (Reusing this field as a "supervisor note" — supervisor reads it,
     appends to response, then clears it)
     Set to None if compliance_note is None (DESIGN_CONCERN overrides)

  4. Clear pending_pushback:
     interaction.pending_pushback = None

  5. Do NOT rotate recommendation to history
     (user_override does not generate a new recommendation yet —
     that happens when supervisor calls the tool)

GROUNDWORK FOR LATER:
  The compliance_note stored in clarification_question creates the
  mechanism for supervisor to append warnings/notes after override.
  Supervisor must check clarification_question after user_override
  and append its content to the response, then clear it.
```

---

### 5.2 — new_context

**What happened:** User fundamentally changed topic. Full workspace wipe.

```
READ:
  raw_result (new MultiZoneExtractionResult)

ACTIONS:
  1. Store current workspace in extraction_history before wiping:
     key = str(interaction.turn_count)
     extraction_history[key] = {
         "zone_sessions": {serialize zone_sessions},
         "active_zone_id": active_zone_id,
         "wiped_at_turn": turn_count,
     }
     (This lays groundwork for context_switch_back in V2 — the prior
     workspace is preserved in history even though it is wiped from active)

  2. Clear all active workspace:
     zone_sessions = {}
     active_zone_id = None
     current_extraction = None
     clarification_needed = False
     pending_pushback = None

  3. Parse raw_result into ZoneRequests
     If raw_result is None or empty → leave workspace empty,
     supervisor will ask for more info

  4. For each ZoneRequest in raw_result.zones:
     Create ZoneSession(
         zone_id=zr.zone_id,
         user_label=zr.user_label,
         status="unstarted",
         zone_request=zr.model_dump(mode="json"),
         image_index=zr.linked_image_index,  # may be None
     )
     Add to zone_sessions

  5. Link images to zones (Turn 1 only pattern):
     For each ZoneRequest with linked_image_index is not None:
         zone_image_hashes[zr.zone_id] = images[zr.linked_image_index].hash
         (only if images dict has that index)

  6. If raw_result has global_constraints:
     These apply to all zones — do NOT put in zone_sessions
     They belong in WorldModel.constraints dict (global accumulation)
     Merge global_constraints into world_model.constraints

  7. Zone count decision:
     If len(zone_sessions) == 1:
         Activate the single zone immediately
         zone_sessions[only_id].status = "active"
         zone_sessions[only_id].turn_activated = turn_count
         active_zone_id = only_id
         current_extraction = zone_sessions[only_id].zone_request
         clarification_needed = False

     If len(zone_sessions) > 1:
         Leave all as "unstarted"
         active_zone_id = None
         current_extraction = None
         clarification_needed = True
         clarification_question = "zone_selection"
         (supervisor reads this and emits zone_selection event)

     If len(zone_sessions) == 0:
         active_zone_id = None
         current_extraction = None
         clarification_needed = True
         clarification_question = "need_more_info"
         (supervisor asks user to describe their space)
```

---

### 5.3 — zone_transition

**What happened:** User is moving to a different zone.
Extraction result is IGNORED ENTIRELY — we use stored zone data.

```
READ:
  turn_extraction.target_zone_id   (which zone to move to)
  world_model.zone_sessions        (to find target zone data)

ACTIONS:
  1. Validate target_zone_id:
     If target_zone_id is None:
         Cannot proceed — no target identified
         Fall back to continuation
         Log warning: "zone_transition with no target_zone_id"

  2. Mark current active zone as complete:
     If active_zone_id is not None:
         zone_sessions[active_zone_id].status = "complete"

  3. Check if target zone exists in zone_sessions:

     TARGET EXISTS (status: unstarted, complete, has_recommendation):
         zone_sessions[target_zone_id].status = "active"
         If zone_sessions[target_zone_id].turn_activated is None:
             zone_sessions[target_zone_id].turn_activated = turn_count
         active_zone_id = target_zone_id
         current_extraction = zone_sessions[target_zone_id].zone_request

     TARGET DOES NOT EXIST:
         This means classification identified a zone transition to a brand
         new zone not yet in zone_sessions.
         Create minimal ZoneSession:
             zone_sessions[target_zone_id] = ZoneSession(
                 zone_id=target_zone_id,
                 user_label=target_zone_id,  # placeholder, extraction will fill
                 status="active",
                 zone_request=None,          # will be filled by extraction result
                 turn_activated=turn_count,
             )
         In this case, use the extraction result for the new zone:
             Find ZoneRequest in raw_result.zones where zone_id == target_zone_id
             If found: set zone_request from extraction
             If not found: zone_request stays None, supervisor will ask
         active_zone_id = target_zone_id
         current_extraction = zone_sessions[target_zone_id].zone_request

  4. Reactivation detection:
     If target zone had status "complete" or "has_recommendation":
         Do NOT clear its current_recommendation or recommendation_history
         These are preserved — supervisor will present prior recommendation
         Set a flag in InteractionState to signal supervisor:
         clarification_question = "zone_reactivated"
         (Supervisor reads this and opens with "Back to your X...")

  5. Zone dismissal detection:
     If raw_result contains a zone_id that matches a known zone AND
     the message context indicates dismissal (extraction can capture this):
         zone_sessions[dismissed_id].status = "dismissed"
         (This is best-effort — supervisor prompt handles dismissal language
         more reliably. merge_node handles the mechanical status update.)

IMPORTANT: Extraction result is ignored for the target zone IF it already
exists in zone_sessions with prior data. We trust stored data over
re-extraction of transition messages which are typically sparse.
EXCEPTION: If target zone is brand new (not in zone_sessions), use extraction.
```

---

### 5.4 — new_recommendation

**What happened:** User wants different plants for active zone, no context change.

```
READ:
  zone_sessions[active_zone_id].current_recommendation
  zone_sessions[active_zone_id].recommendation_history

ACTIONS:
  1. Verify active_zone_id is set:
     If None → fall back to continuation (cannot recommend without active zone)

  2. Rotate current recommendation to history:
     If current_recommendation is not None:
         recommendation_history.append(current_recommendation)
     current_recommendation = None

  3. zone_request UNCHANGED — do not merge extraction delta
     (Same inputs must be used to generate new recommendation)

  4. current_extraction UNCHANGED

  5. Set a signal for full_recommendation_tool:
     The tool must check recommendation_history to know which plants
     to exclude from the new recommendation (avoid showing same plants again)
     This is handled by the tool wrapper reading zone_session data —
     merge_node does not need to pass any special signal.

GROUNDWORK FOR LATER:
  The tool wrapper for full_recommendation must implement the
  "remaining candidates" logic — check plant_candidates against
  recommendation_history to find unseen options before re-running search.
  merge_node lays the groundwork by ensuring recommendation_history
  is correctly maintained and current_recommendation is cleared.
```

---

### 5.5 — refinement

**What happened:** User is updating something about the active zone.

```
READ:
  raw_result (extraction delta — only changed fields populated)
  turn_extraction.new_image_detected
  turn_extraction.active_zone_image_changed
  turn_extraction.current_image_hash

ACTIONS:
  1. Verify active_zone_id is set:
     If None → fall back to continuation

  2. Parse raw_result to find ZoneRequest for active zone:
     target_zone_request = find ZoneRequest where zone_id == active_zone_id
     If not found → use first ZoneRequest in raw_result (best effort)
     If raw_result is empty → no zone data to merge, treat as continuation

  3. Deep merge delta into zone_sessions[active_zone_id].zone_request:
     Merge strategy: for each field in the delta ZoneRequest,
     if value is not None/empty → overwrite existing field
     if value is None/empty → keep existing value
     (This preserves all prior context and only updates what changed)

     Nested merge for sub-objects (light_context, style_context etc.):
     Same strategy — field-level merge, not object-level replacement

  4. Update current_extraction to reflect merged zone_request:
     current_extraction = zone_sessions[active_zone_id].zone_request

  5. Handle global_constraints delta:
     If raw_result has non-null global_constraints fields:
     Merge into world_model.constraints (global accumulation)
     These also affect all zones — used by search tool globally

  6. Image handling (if new_image_detected):
     See Section 6.1 — Image Handling

  7. Do NOT rotate recommendation to history:
     The recommendation may still be valid after refinement.
     Supervisor decides whether to regenerate based on what changed.
     (Supervisor prompt rule: always regenerate on refinement)
```

---

### 5.6 — continuation

**What happened:** Conversational turn, nothing spatial changed.

```
ACTIONS:
  1. No zone_session changes
  2. No current_extraction changes
  3. No active_zone_id changes

  4. Image handling only (if new_image_detected):
     See Section 6.1 — Image Handling

  5. Pending pushback check:
     If pending_pushback is set AND query_relation is continuation:
     This means user moved to a different topic — pushback abandoned
     Clear pending_pushback = None
     (Classification already determined this is not user_override)

  That is all. merge_node exits quickly for continuation turns.
```

---

### 5.7 — context_switch_back (V2 STUB)

**What happened:** User wants to restore a prior context from history.

```
V2 — NOT IMPLEMENTED IN V1.
If classification returns context_switch_back, treat as zone_transition.
Log a warning: "context_switch_back received — treating as zone_transition"
Fall through to zone_transition logic.

GROUNDWORK ALREADY LAID:
  extraction_history stores prior workspace snapshots on new_context.
  When V2 is implemented, merge_node reads from extraction_history
  using switch_back_to_turn from turn_extraction.
```

---

## 6. Cross-Cutting Concerns

### 6.1 — Image Handling

Runs AFTER the query_relation branch for all branches.
Skip entirely if new_image_detected is False.

```
new_image_detected is True:

  Case A — active_zone_id is set (post-Turn 1):
    Image belongs to active zone (assumption A2.2 from flow design)
    zone_sessions[active_zone_id].image_index = find_image_index(current_image_hash)
    zone_image_hashes[active_zone_id] = current_image_hash

    find_image_index: iterate world_model.images to find entry
    where image.hash matches current_image_hash.
    If not found: log warning, do not set image_index

  Case B — active_zone_id is None (zone selection state, Turn 1 multi-zone):
    Images were already linked by extraction LLM via linked_image_index
    on new_context branch (Step 5 of Section 5.2)
    No additional action needed here

  Case C — active_zone_image_changed is False (same image re-uploaded):
    Update zone_image_hashes to confirm current hash
    Do NOT clear zones_surface_objects_bbox (same image = prior analysis valid)
    Log info: "Same image re-uploaded for zone X — no re-analysis needed"

  Case D — active_zone_image_changed is True (new/better image):
    Set zone_sessions[active_zone_id].image_index to new index
    Update zone_image_hashes[active_zone_id] = current_image_hash
    image_analysis_node will detect this and re-run analysis
    (merge_node does NOT clear zones_surface_objects_bbox —
    image_analysis_node handles clearing stale data)
```

### 6.2 — New Zone Detection

Runs AFTER query_relation branch for all branches EXCEPT new_context and zone_transition.
(new_context creates all zones explicitly. zone_transition uses stored data.)

```
Parse raw_result.zones (if raw_result is not None):
  For each ZoneRequest zr:
    If zr.zone_id NOT in zone_sessions:
      This is a brand new zone being introduced mid-conversation
      Create ZoneSession(
          zone_id=zr.zone_id,
          user_label=zr.user_label,
          status="unstarted",
          zone_request=zr.model_dump(mode="json"),
          image_index=zr.linked_image_index,
      )
      Add to zone_sessions

    If zr.zone_id IN zone_sessions AND query_relation == "refinement":
      Only then update zone_request with delta
      (handled in Section 5.5)

    If zr.zone_id IN zone_sessions AND query_relation != "refinement":
      Do not touch that zone_session — it was not being refined
```

### 6.3 — InteractionState Sync

Runs LAST, after all branch logic and cross-cutting concerns.
Ensures InteractionState helpers are always consistent with zone_sessions.

```
current_zone:
  If active_zone_id is set AND zone_sessions has that key:
    current_zone = zone_sessions[active_zone_id].zone_request
  Else:
    current_zone = None

active_zone_ids:
  If active_zone_id is set:
    active_zone_ids = [active_zone_id]
  Else:
    active_zone_ids = []

pending_zones:
  [
    session.zone_request
    for session in zone_sessions.values()
    if session.status == "unstarted"
    and session.zone_request is not None
  ]
```

### 6.4 — Global Constraints Accumulation

Runs for new_context and refinement branches when raw_result has global_constraints.

```
global_constraints in raw_result:
  Merge into world_model.constraints dict (flat merge)
  These are conversation-level constraints that apply to ALL zones:
    pet_safe, budget, maintenance_level, user_location etc.

  Merge strategy: update wins (new value overwrites old for same key)
  Never delete existing constraints

  Example:
    existing: {"pet_safe": True}
    delta:    {"budget": "low", "maintenance_level": "beginner"}
    result:   {"pet_safe": True, "budget": "low", "maintenance_level": "beginner"}
```

---

## 7. Edge Cases

### E1 — raw_result is None

Extraction LLM failed or returned unparseable output.

```
If raw_result is None:
  For continuation → fine, no extraction needed anyway
  For new_context  → cannot create zone_sessions, set clarification_needed=True
  For refinement   → no delta to merge, treat as continuation
  For zone_transition → irrelevant, extraction ignored anyway
  For new_recommendation → irrelevant, extraction not used
  For user_override → irrelevant, extraction not used
```

### E2 — zone_transition with target_zone_id not in zone_sessions

```
Create minimal ZoneSession for target as described in Section 5.3.
Attempt to use extraction result to populate zone_request.
If extraction also has no data for this zone:
  zone_request = None
  Supervisor will ask for zone description.
```

### E3 — Multiple zones in extraction on a refinement turn

```
User said something about multiple zones in one message
but classification said refinement (updating active zone).

Resolution:
  Apply refinement to active zone only.
  For any other zone_ids in extraction result:
    If not in zone_sessions → create as unstarted ZoneSession
    If already in zone_sessions → leave untouched

  The message content for new zones is captured in zone_request
  from extraction — the user described them even if classification
  said it was a refinement of the primary zone.
```

### E4 — zone_transition target matches a dismissed zone

```
User previously dismissed a zone and now references it again.

Resolution:
  Re-activate it — user changed their mind.
  zone_sessions[target].status = "active"
  Log info: "Reactivating previously dismissed zone: {target}"
  Treat same as reactivating a completed zone.
```

### E5 — active_zone_id set but zone not in zone_sessions

```
State corruption — should not happen but must be handled.

Resolution:
  Log error with full context.
  Clear active_zone_id = None.
  Set clarification_needed = True.
  Do not crash — supervisor will recover by asking user for context.
```

### E6 — Turn 1 image but raw_result has no zones

```
User uploaded image with "help me with plants" and extraction
returned empty zones (very vague message).

Resolution:
  new_context branch handles: len(zone_sessions) == 0
  clarification_needed = True
  clarification_question = "need_more_info"
  Supervisor asks: "What kind of space is this for?"
```

### E7 — user_override but pending_pushback is None

```
Classification said user_override but no pushback is stored.
State is inconsistent.

Resolution:
  Log warning.
  Treat as continuation.
  Do not apply any delta — there is nothing to apply.
```

### E8 — Refinement turn adds a completely new zone

```
User says: "And I also want to do my bathroom — it's very humid"
while working on living room. Classification says refinement.
raw_result has: living_room delta + new bathroom ZoneRequest.

Resolution:
  Apply refinement to living_room (active zone).
  Create new ZoneSession for bathroom as unstarted.
  Supervisor will mention bathroom is now in workspace.
  (Section 6.2 — New Zone Detection handles this)
```

---

## 8. Error Handling

```
All errors in merge_node:
  Log the error with context.
  Fall back to the safest possible state.
  NEVER crash — supervisor must always be able to run.

Fallback hierarchy:
  Invalid query_relation          → treat as "continuation"
  raw_result parse failure        → treat as if raw_result is None
  Missing active_zone_id          → set clarification_needed=True
  ZoneSession access failure      → log, skip that zone operation
  State inconsistency             → log error, clear inconsistent fields

merge_node does NOT set last_tool_agent_error.
It is a pure Python coordination node, not a tool.
Errors here are internal errors logged for debugging,
not user-facing errors the supervisor acts on.
```

---

## 9. What merge_node Does NOT Do

```
Does NOT call any LLM          → pure Python only
Does NOT call any subagent     → pure Python only
Does NOT read from Redis or DB → state only
Does NOT write to images dict  → orchestrator owns images
Does NOT clear plant_candidates, placement_slots, plant_placement
                               → cleanup_node resets these
Does NOT set last_tool_agent_error
                               → not a tool, errors are internal
Does NOT decide whether to push back on a request
                               → supervisor_node's job
Does NOT generate clarifying questions text
                               → supervisor_node generates the text
                               → merge_node only sets clarification_needed
                                  and clarification_question category
Does NOT decide tool routing   → supervisor_node's job
Does NOT update recommendation_history directly
                               → only via new_recommendation branch
                                  and _merge_zone_session reducer
```

---

## 10. Implementation Order

```
Step 1 — Helper functions (pure, individually testable)
  _parse_extraction_result(raw_result: dict) -> MultiZoneExtractionResult | None
  _deep_merge_zone_request(existing: dict, delta: dict) -> dict
  _create_zone_session(zone_request: ZoneRequest, turn_count: int) -> ZoneSession
  _link_image_to_zone(zone_id, image_hash, images, zone_image_hashes) -> int | None
  _sync_interaction_state(zone_sessions, active_zone_id) -> dict

Step 2 — Branch handlers (one function per query_relation)
  _handle_user_override(state) -> dict
  _handle_new_context(state) -> dict
  _handle_zone_transition(state) -> dict
  _handle_new_recommendation(state) -> dict
  _handle_refinement(state) -> dict
  _handle_continuation(state) -> dict

Step 3 — Cross-cutting functions
  _handle_image(state, zone_sessions_update) -> dict
  _detect_new_zones(raw_result, zone_sessions) -> dict (new sessions only)
  _accumulate_global_constraints(raw_result, existing_constraints) -> dict

Step 4 — Main merge_node function
  Calls Step 1-3 in the correct order per decision tree

Step 5 — Tests (see Section 11)
```

---

## 11. Tests Required

All tests are pure Python. No LLM, no graph, no external calls.

### Group 1 — user_override

```
test_user_override_applies_delta
  pending_pushback set with delta
  query_relation = user_override
  → zone_request updated with delta
  → pending_pushback cleared
  → compliance_note stored

test_user_override_no_pushback_falls_back
  pending_pushback = None
  query_relation = user_override
  → treated as continuation, no changes

test_user_override_compliance_note_none_for_design_concern
  pending_pushback.pushback_category = DESIGN_CONCERN
  compliance_note = None
  → clarification_question not set
```

### Group 2 — new_context

```
test_new_context_single_zone_activates_immediately
  raw_result has 1 zone
  → zone_sessions has 1 entry with status=active
  → active_zone_id set
  → clarification_needed=False

test_new_context_multiple_zones_triggers_selection
  raw_result has 3 zones
  → zone_sessions has 3 entries all unstarted
  → active_zone_id=None
  → clarification_needed=True

test_new_context_clears_prior_workspace
  zone_sessions has prior data
  → all cleared before new zones created
  → prior workspace saved to extraction_history

test_new_context_links_images_to_zones
  raw_result has zones with linked_image_index
  → zone_sessions[zone_id].image_index set correctly

test_new_context_empty_extraction_triggers_clarification
  raw_result is None or zones=[]
  → clarification_needed=True
  → clarification_question="need_more_info"
```

### Group 3 — zone_transition

```
test_zone_transition_existing_unstarted_zone
  target zone exists, status=unstarted
  → current zone → complete
  → target zone → active
  → active_zone_id = target

test_zone_transition_revisit_completed_zone
  target zone exists, status=complete
  → target zone → active
  → current_recommendation preserved
  → clarification_question="zone_reactivated"

test_zone_transition_brand_new_zone
  target_zone_id not in zone_sessions
  → creates new ZoneSession
  → uses extraction result for zone_request

test_zone_transition_no_target_zone_id
  target_zone_id=None
  → falls back to continuation
  → logs warning

test_zone_transition_dismissed_zone_reactivated
  target zone has status=dismissed
  → reactivated to active
```

### Group 4 — new_recommendation

```
test_new_recommendation_rotates_recommendation
  current_recommendation exists
  → rotated to recommendation_history
  → current_recommendation=None

test_new_recommendation_preserves_zone_request
  zone_request has data
  → zone_request unchanged after new_recommendation

test_new_recommendation_no_active_zone_falls_back
  active_zone_id=None
  → treated as continuation
```

### Group 5 — refinement

```
test_refinement_merges_delta_into_zone_request
  existing zone_request has light_context={brightness: medium}
  delta has light_context={brightness: high}
  → merged zone_request has brightness=high
  → other existing fields preserved

test_refinement_null_delta_fields_not_overwritten
  existing has plant_preferences.plant_size=medium
  delta has plant_preferences.plant_size=None
  → existing plant_size=medium preserved

test_refinement_new_constraint_added
  existing has no pet_safe constraint
  delta has global_constraints.safety.pet_safe=True
  → world_model.constraints updated with pet_safe=True

test_refinement_updates_current_extraction
  zone_request updated by refinement
  → current_extraction reflects merged zone_request
```

### Group 6 — continuation

```
test_continuation_no_zone_session_changes
  Any turn data
  → zone_sessions completely unchanged

test_continuation_clears_abandoned_pushback
  pending_pushback set
  query_relation=continuation
  → pending_pushback cleared
```

### Group 7 — Image handling

```
test_image_new_for_active_zone
  new_image_detected=True, active_zone_image_changed=True
  → image_index updated for active zone
  → zone_image_hashes updated

test_image_same_reupload
  new_image_detected=True, active_zone_image_changed=False
  → zone_image_hashes confirmed (same hash)
  → zones_surface_objects_bbox NOT cleared

test_image_no_active_zone
  new_image_detected=True, active_zone_id=None
  → no zone image update (handled by new_context linking)

test_image_hash_not_found_in_images_dict
  current_image_hash not found in world_model.images
  → logs warning, does not crash, image_index stays unchanged
```

### Group 8 — Cross-cutting and edge cases

```
test_new_zone_detected_on_refinement_turn
  raw_result has active zone delta + brand new zone
  → refinement applied to active zone
  → new zone created as unstarted

test_interaction_state_sync_after_each_branch
  After any branch, run sync
  → current_zone = zone_sessions[active_zone_id].zone_request
  → pending_zones = all unstarted zone_requests
  → active_zone_ids = [active_zone_id]

test_active_zone_not_in_zone_sessions
  active_zone_id set but not in zone_sessions
  → logs error
  → active_zone_id cleared
  → clarification_needed=True

test_global_constraints_accumulated
  Two refinement turns each adding constraints
  → world_model.constraints grows, existing keys preserved
```

---

## Hard Constraints

```
- merge_node is pure Python. No LLM, no async calls, no external I/O.
- merge_node never crashes the graph. All errors are caught and handled.
- merge_node never directly writes to:
    world_model.images
    world_model.plant_candidates
    world_model.placement_slots
    world_model.plant_placement
    world_model.inpainted_images
- merge_node never sets last_tool_agent_error.
- The _deep_merge_zone_request function must preserve all existing non-None
  values when the delta provides None/empty for that field.
- zone_sessions entries are never deleted. Status changes only.
  Dismissed zones stay in zone_sessions with status="dismissed".
- pending_pushback is cleared ONLY on user_override or on continuation
  (abandoned pushback). Never on other branches.
```

---

*FloraMind Supervisor — merge_node PRD*
*Implementation reference for recommender/agent/supervisor/nodes/merge_node.py*