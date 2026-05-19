# Plan: Implement clarification_handler.py

## Context and Use Case

`clarification_handler` processes turns where `clarification_needed == True`.
It is the node that handles direct responses to system-generated questions —
primarily zone selection (user clicked a zone card from the UI) but also any
other structured clarification scenario.

### Why it exists

When `clarification_needed == True`, the user is answering a specific question
the system asked. These answers are typically short and structured. Running the
full extraction + classification LLM pipeline on them would be wasteful — the
answer is deterministic and the handler can process it in pure Python in
milliseconds.

### The three scenarios it handles

**Scenario 1 — Zone selection (`clarification_question == "zone_selection"`)**
User saw a zone selection UI (cards rendered by frontend from the supervisor's
`zone_selection` streaming event). They clicked one. The frontend sends a
structured message back. The handler parses the selected zone_id, activates
that zone in `zone_sessions`, sets `active_zone_id`, and hands off to
`image_analysis_node` → `supervisor_node`.

**Scenario 2 — Need more info (`clarification_question == "need_more_info"`)**
Supervisor asked user to describe their space (because extraction returned
empty zones). User responded with free text describing their room. The handler
simply clears `clarification_needed` and lets the graph proceed to
`image_analysis_node` → `supervisor_node`, which will read the message and
respond appropriately.

**Scenario 3 — Unknown / fallback**
Any other `clarification_question` value that reaches this handler. Safe
fallback: clear `clarification_needed`, proceed normally.

### What does NOT reach clarification_handler

- `clarification_question == "zone_reactivated"` — set with `clarification_needed=False`,
  routes through normal flow
- `clarification_question == <compliance_note string>` — set with `clarification_needed=False`,
  routes through normal flow

---

## Files to Create

```
recommender/agents/supervisor/nodes/clarification_handler.py
recommender/test/test_clarification_handler.py
```

## Files Referenced (read-only)

```
state.py        — SupervisorState, InteractionState, WorldModel, ZoneSession,
                  ExecutionMetadata, TurnExtraction
merge_node.py   — Pattern reference for building ZoneSession updates
```

---

## Critical Implementation Notes

### Zone selection message format

The design specifies: "Frontend sends `zone_selected:{zone_id}` back as next
message." The exact wire format is determined by the frontend and backend route
layer. The handler must be resilient to format variations.

**Expected format (primary):**
```
zone_selected:living_room_1
```
Message content is a string with prefix `zone_selected:` followed by the zone_id.

**Fallback parsing (in order):**
```python
def _parse_zone_id_from_message(content: str) -> str | None:
    content = content.strip()

    # Format 1: "zone_selected:living_room_1"
    if content.startswith("zone_selected:"):
        zone_id = content.removeprefix("zone_selected:").strip()
        return zone_id if zone_id else None

    # Format 2: JSON {"type": "zone_selected", "zone_id": "living_room_1"}
    try:
        import json
        data = json.loads(content)
        if isinstance(data, dict) and data.get("type") == "zone_selected":
            return data.get("zone_id") or None
    except (json.JSONDecodeError, ValueError):
        pass

    # Format 3: bare zone_id that matches a known zone
    # (handled by caller who checks against zone_sessions)
    return None
```

If parsing fails AND the raw content matches a known zone_id in `zone_sessions`,
use it directly as the zone_id (bare zone_id fallback).

If all parsing fails: log warning, clear `clarification_needed`, proceed as
`need_more_info` — do not crash.

### Zone activation logic

When a valid zone_id is parsed:

```python
# Only activate if zone exists in zone_sessions
# Handles both unstarted and revisited (complete/has_recommendation) zones

session = world_model.zone_sessions[zone_id]
updated_session = ZoneSession(
    zone_id=session.zone_id,
    user_label=session.user_label,
    status="active",
    zone_request=session.zone_request,
    image_index=session.image_index,
    current_recommendation=session.current_recommendation,
    recommendation_history=session.recommendation_history,
    turn_activated=session.turn_activated or interaction.turn_count,
)
```

`turn_activated` is set on first activation only — `or turn_count` ensures it
is set if None (first time) but preserved if already set (revisit).

### Revisit detection

If the activated zone has `status in ("complete", "has_recommendation")`:
- `clarification_question` is set to `"zone_reactivated"` so `supervisor_node`
  opens with acknowledgement of the revisit ("Back to your X...")
- This overrides whatever `clarification_question` was (it was `"zone_selection"`)

If the activated zone has `status == "unstarted"`:
- `clarification_question` is cleared to `None`
- Fresh start, no special supervisor signal needed

### InteractionState sync after activation

After activating a zone, `clarification_handler` must sync the
InteractionState helpers the same way `merge_node` does, because
`_sync_interaction_helpers` is not called (we bypass the full pipeline):

```python
current_zone = updated_session.zone_request
active_zone_ids = [zone_id]
pending_zones = [
    s.zone_request
    for s in all_zone_sessions.values()
    if s.status == "unstarted" and s.zone_request is not None
]
```

### Return format

Same pattern as all other nodes:

```python
return {
    "interaction": updated_interaction,  # full InteractionState overwrite
    "world_model": WorldModel(           # sparse via merge_world_model reducer
        zone_sessions={zone_id: updated_session},
        current_extraction=updated_session.zone_request,
    ),
    "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
}
```

---

## Complete Logic

### Main function

```
Read:
  interaction.clarification_question   → which scenario
  interaction.turn_count               → for turn_activated
  state["messages"][-1].content        → user's response
  world_model.zone_sessions            → to find and activate zone

Branch on clarification_question:

  "zone_selection":
    1. Parse zone_id from message content
    2. If parse fails AND raw content matches known zone_id → use it
    3. If parse fails entirely → fallback to need_more_info handling
    4. If zone_id not in zone_sessions → log warning, fallback
    5. Activate zone (copy session, change status to "active")
    6. Set turn_activated if first activation
    7. Detect revisit → set clarification_question = "zone_reactivated" if so
    8. Build updated InteractionState:
         active_zone_id = zone_id
         clarification_needed = False
         clarification_question = None (or "zone_reactivated" for revisit)
         current_zone = zone_request
         active_zone_ids = [zone_id]
         pending_zones = [unstarted zone_requests]
    9. Return state updates

  "need_more_info":
    1. No zone_sessions changes
    2. current_extraction unchanged
    3. Build updated InteractionState:
         clarification_needed = False
         clarification_question = None
    4. Return state updates with only interaction change

  anything else (unknown / fallback):
    1. Log warning
    2. Treat as need_more_info
    3. Build updated InteractionState:
         clarification_needed = False
         clarification_question = None
    4. Return state updates
```

---

## Edge Cases

### E1 — zone_id not in zone_sessions

Parsed zone_id does not exist in `world_model.zone_sessions`. Can happen if:
- Frontend sends a stale zone_id
- State corruption

Resolution:
```
Log error with zone_id and known zone_ids
Fall back to need_more_info handling (clear clarification_needed, proceed)
Do not crash
```

### E2 — messages list is empty

`state["messages"]` is empty — no message to parse zone selection from.

Resolution:
```
Log warning
Fall back to need_more_info handling
```

### E3 — zone already active

User selects a zone that somehow already has `status == "active"`.

Resolution:
```
Re-activate it anyway (set all fields same as normal activation)
Log info: "Zone {zone_id} was already active — re-activating"
No special handling needed, idempotent
```

### E4 — zone_sessions is None or empty

`world_model.zone_sessions` is None or empty when a zone selection arrives.
State inconsistency.

Resolution:
```
Log error
Fall back to need_more_info handling
```

### E5 — need_more_info with no message content

User sent an empty message in response to need_more_info.

Resolution:
```
Clear clarification_needed = False
Proceed to supervisor
Supervisor will handle the empty message naturally (ask again or continue)
No special handling in clarification_handler
```

---

## Implementation

### `clarification_handler.py`

```python
"""
clarification_handler — FloraMind Supervisor clarification processor.

Processes turns where clarification_needed == True. Primarily handles zone
selection (user clicked a zone card) but also handles need_more_info responses.

Pure Python. No LLM. No external calls. Never crashes.
After this node, graph proceeds to image_analysis_node → supervisor_node.
"""

import json
import logging
from typing import Optional

from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SupervisorState,
    WorldModel,
    ZoneSession,
)

logger = logging.getLogger(__name__)

AGENT_NAME = "clarification_handler"


def _parse_zone_id_from_message(
    content: str,
    known_zone_ids: set[str],
) -> str | None:
    """
    Parse the selected zone_id from a zone selection message.

    Tries three formats in order:
      1. "zone_selected:living_room_1"     (primary format)
      2. {"type": "zone_selected", "zone_id": "living_room_1"}  (JSON)
      3. bare zone_id matching a known zone (fallback)

    Returns zone_id string or None if parsing fails.
    """
    content = content.strip()

    # Format 1 — prefix string
    if content.startswith("zone_selected:"):
        zone_id = content.removeprefix("zone_selected:").strip()
        return zone_id if zone_id else None

    # Format 2 — JSON object
    try:
        data = json.loads(content)
        if isinstance(data, dict) and data.get("type") == "zone_selected":
            zone_id = data.get("zone_id", "").strip()
            return zone_id if zone_id else None
    except (json.JSONDecodeError, ValueError):
        pass

    # Format 3 — bare zone_id
    if content in known_zone_ids:
        return content

    return None


def _activate_zone(
    zone_id: str,
    session: ZoneSession,
    turn_count: int,
) -> ZoneSession:
    """
    Build an activated copy of a ZoneSession.

    Sets status to "active". Sets turn_activated if this is the first
    activation (turn_activated is None). Preserves all other fields.
    """
    return ZoneSession(
        zone_id=session.zone_id,
        user_label=session.user_label,
        status="active",
        zone_request=session.zone_request,
        image_index=session.image_index,
        current_recommendation=session.current_recommendation,
        recommendation_history=session.recommendation_history,
        turn_activated=session.turn_activated if session.turn_activated is not None else turn_count,
    )


def _build_pending_zones(
    zone_sessions: dict,
    activated_zone_id: str,
) -> list[dict]:
    """
    Build the pending_zones list — all unstarted zone_requests excluding
    the zone just activated.
    """
    return [
        s.zone_request
        for zid, s in zone_sessions.items()
        if zid != activated_zone_id
        and s.status == "unstarted"
        and s.zone_request is not None
    ]


def clarification_handler(
    state: SupervisorState,
    config: RunnableConfig,
) -> dict:
    """
    Process a clarification response turn.

    Branches on clarification_question to handle zone selection,
    need_more_info, or unknown clarification types.

    Never crashes — all errors produce safe fallbacks.
    Returns partial state updates for interaction, world_model, and metadata.
    """
    interaction: InteractionState = state["interaction"]
    world_model: WorldModel = state["world_model"]
    messages: list = state["messages"]

    clarification_question = interaction.clarification_question
    turn_count = interaction.turn_count

    # ── CASE 1: Zone selection ────────────────────────────────────────────────

    if clarification_question == "zone_selection":

        # Guard: need messages and zone_sessions
        if not messages:
            logger.warning(
                "clarification_handler: zone_selection but messages list is empty "
                "— falling back to need_more_info"
            )
            return _handle_need_more_info(interaction, world_model)

        zone_sessions = world_model.zone_sessions or {}
        if not zone_sessions:
            logger.error(
                "clarification_handler: zone_selection but zone_sessions is empty "
                "— state inconsistency, falling back to need_more_info"
            )
            return _handle_need_more_info(interaction, world_model)

        # Parse zone_id from message
        message_content: str = messages[-1].content or ""
        known_zone_ids = set(zone_sessions.keys())

        zone_id = _parse_zone_id_from_message(message_content, known_zone_ids)

        if zone_id is None:
            logger.warning(
                "clarification_handler: could not parse zone_id from message '%s' "
                "(known zones: %s) — falling back to need_more_info",
                message_content[:100],
                list(known_zone_ids),
            )
            return _handle_need_more_info(interaction, world_model)

        if zone_id not in zone_sessions:
            logger.error(
                "clarification_handler: parsed zone_id '%s' not in zone_sessions "
                "(known zones: %s) — falling back to need_more_info",
                zone_id,
                list(known_zone_ids),
            )
            return _handle_need_more_info(interaction, world_model)

        # Activate the zone
        session = zone_sessions[zone_id]
        prior_status = session.status

        if prior_status == "active":
            logger.info(
                "clarification_handler: zone '%s' was already active — re-activating",
                zone_id,
            )

        activated_session = _activate_zone(session, zone_id, turn_count)

        # Detect revisit — supervisor needs to acknowledge it
        is_revisit = prior_status in ("complete", "has_recommendation", "dismissed")
        new_clarification_question = "zone_reactivated" if is_revisit else None

        if is_revisit:
            logger.info(
                "clarification_handler: reactivating zone '%s' from status '%s'",
                zone_id,
                prior_status,
            )

        # Build pending zones (excluding the just-activated one)
        pending_zones = _build_pending_zones(zone_sessions, zone_id)

        # Build updated InteractionState
        updated_interaction = interaction.model_copy(update={
            "active_zone_id": zone_id,
            "clarification_needed": False,
            "clarification_question": new_clarification_question,
            "current_zone": activated_session.zone_request,
            "active_zone_ids": [zone_id],
            "pending_zones": pending_zones,
        })

        return {
            "interaction": updated_interaction,
            "world_model": WorldModel(
                zone_sessions={zone_id: activated_session},
                current_extraction=activated_session.zone_request,
            ),
            "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
        }

    # ── CASE 2: Need more info ────────────────────────────────────────────────

    if clarification_question == "need_more_info":
        return _handle_need_more_info(interaction, world_model)

    # ── CASE 3: Unknown / fallback ────────────────────────────────────────────

    logger.warning(
        "clarification_handler: unexpected clarification_question '%s' "
        "— clearing clarification_needed and proceeding",
        clarification_question,
    )
    return _handle_need_more_info(interaction, world_model)


def _handle_need_more_info(
    interaction: InteractionState,
    world_model: WorldModel,
) -> dict:
    """
    Handle need_more_info and fallback cases.

    Clears clarification state. Makes no zone_session changes.
    Supervisor node will read the user's message and respond appropriately.
    """
    updated_interaction = interaction.model_copy(update={
        "clarification_needed": False,
        "clarification_question": None,
    })

    return {
        "interaction": updated_interaction,
        "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
    }
```

---

## Test File: `recommender/test/test_clarification_handler.py`

All tests pure Python. No LangGraph, no LLM, no graph execution.

### Test structure

```
TestParseZoneIdFromMessage:
    test_prefix_format_valid
    test_prefix_format_empty_zone_id_returns_none
    test_json_format_valid
    test_json_format_missing_zone_id_returns_none
    test_bare_zone_id_matches_known
    test_bare_zone_id_unknown_returns_none
    test_empty_content_returns_none
    test_whitespace_only_returns_none

TestActivateZone:
    test_unstarted_zone_gets_turn_activated_set
    test_completed_zone_preserves_turn_activated
    test_status_set_to_active
    test_all_other_fields_preserved

TestBuildPendingZones:
    test_excludes_activated_zone
    test_includes_only_unstarted
    test_excludes_zones_with_no_zone_request
    test_empty_sessions_returns_empty_list

TestClarificationHandlerZoneSelection:
    test_zone_selection_activates_correct_zone
    test_zone_selection_clears_clarification_needed
    test_zone_selection_sets_active_zone_id
    test_zone_selection_sets_current_zone
    test_zone_selection_sets_pending_zones
    test_zone_selection_updates_current_extraction
    test_zone_selection_revisit_sets_zone_reactivated_signal
    test_zone_selection_fresh_zone_clears_question
    test_zone_selection_unknown_zone_id_falls_back
    test_zone_selection_empty_messages_falls_back
    test_zone_selection_empty_zone_sessions_falls_back
    test_zone_selection_bare_zone_id_format
    test_zone_selection_json_format

TestClarificationHandlerNeedMoreInfo:
    test_need_more_info_clears_clarification_needed
    test_need_more_info_clears_clarification_question
    test_need_more_info_makes_no_zone_session_changes
    test_need_more_info_does_not_set_current_extraction

TestClarificationHandlerFallback:
    test_unknown_question_falls_back_gracefully
    test_none_question_falls_back_gracefully
```

### Key fixture pattern

```python
from langchain_core.messages import HumanMessage

def _make_state(
    clarification_question: str | None = "zone_selection",
    message_content: str = "",
    zone_sessions: dict | None = None,
    active_zone_id: str | None = None,
    turn_count: int = 2,
) -> dict:
    from recommender.agents.supervisor.state import (
        InteractionState, WorldModel, ZoneSession, ExecutionMetadata,
        SessionContext, TurnExtraction
    )
    return {
        "messages": [HumanMessage(content=message_content)],
        "session": SessionContext(),
        "interaction": InteractionState(
            clarification_needed=True,
            clarification_question=clarification_question,
            active_zone_id=active_zone_id,
            turn_count=turn_count,
        ),
        "turn_extraction": None,
        "world_model": WorldModel(
            zone_sessions=zone_sessions or {},
        ),
        "metadata": ExecutionMetadata(),
    }

def _make_zone_session(zone_id: str, status: str = "unstarted",
                       zone_request: dict | None = None,
                       turn_activated: int | None = None) -> ZoneSession:
    from recommender.agents.supervisor.state import ZoneSession
    return ZoneSession(
        zone_id=zone_id,
        user_label=zone_id.replace("_", " ").title(),
        status=status,
        zone_request=zone_request or {"zone_id": zone_id},
        turn_activated=turn_activated,
    )
```

---

## Verification

```
Run pytest recommender/test/test_clarification_handler.py -v — all tests pass

Manual trace 1 — zone selection (fresh zone):
    clarification_question = "zone_selection"
    message = "zone_selected:office_1"
    zone_sessions = {
        "living_room_1": {status: "has_recommendation"},
        "office_1":      {status: "unstarted"},
    }
    → active_zone_id = "office_1"
    → clarification_needed = False
    → clarification_question = None
    → zone_sessions["office_1"].status = "active"
    → zone_sessions["living_room_1"] UNCHANGED
    → current_extraction = office_1.zone_request
    → pending_zones = []  (living_room already has_recommendation, not unstarted)

Manual trace 2 — zone selection (revisit):
    clarification_question = "zone_selection"
    message = "zone_selected:living_room_1"
    zone_sessions = {
        "living_room_1": {status: "complete"},
        "office_1":      {status: "has_recommendation"},
    }
    → active_zone_id = "living_room_1"
    → clarification_needed = False
    → clarification_question = "zone_reactivated"  ← revisit signal for supervisor
    → zone_sessions["living_room_1"].status = "active"
    → turn_activated preserved (was already set)

Manual trace 3 — need_more_info:
    clarification_question = "need_more_info"
    message = "It's my home office, north-facing window"
    → clarification_needed = False
    → clarification_question = None
    → zone_sessions UNCHANGED
    → current_extraction UNCHANGED
    → supervisor reads message and handles it

Manual trace 4 — parse fallback (bare zone_id):
    message = "living_room_1"          (bare zone_id, no prefix)
    known_zone_ids = {"living_room_1", "office_1"}
    → _parse_zone_id_from_message returns "living_room_1"  (Format 3 match)
    → zone activated normally

Manual trace 5 — unknown zone_id:
    message = "zone_selected:nonexistent_zone"
    zone_sessions = {"living_room_1": {...}}
    → parse returns "nonexistent_zone"
    → "nonexistent_zone" not in zone_sessions
    → log error, fall back to need_more_info
    → clarification_needed = False, no crash
```

---

## Notes for Claude Code

- The handler is **not async** — unlike `image_analysis` and `classification_node`,
  this is pure Python with no I/O. No `async def` needed.

- **Do not import** from `merge_node.py` — copy the zone activation pattern
  inline. The handler must be self-contained.

- The `_handle_need_more_info` helper is a private function, not a method.
  It takes `interaction` and `world_model` as arguments, not the full state.

- When `_handle_need_more_info` returns, it does NOT include `"world_model"`
  in the return dict. This means the merge_world_model reducer receives no
  world_model update — existing state is fully preserved. This is intentional.

- **Zone sessions for unaffected zones are NOT included** in the return's
  `world_model.zone_sessions`. The `merge_world_model` reducer with `is not None`
  check for zone_sessions will do per-id merge — only the activated zone is
  updated, others are untouched.

- `_activate_zone` signature takes `session: ZoneSession` and `zone_id: str`
  separately even though zone_id is in session.zone_id — this makes it explicit
  and avoids any chance of mismatched ids.