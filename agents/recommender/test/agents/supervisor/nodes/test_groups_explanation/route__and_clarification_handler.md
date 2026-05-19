# FloraMind Supervisor — Test Suite Documentation

Explains the purpose and reasoning behind every test group for the two
completed node test suites. Intended as a reference for new contributors
and for code review.

---

## Table of Contents

1. [Philosophy](#philosophy)
2. [route_node — `test_route_node.py`](#route_node)
3. [clarification_handler — `test_clarification_handler.py`](#clarification_handler)

---

## Philosophy

Every test suite in FloraMind follows the same layered strategy:

- **Helpers first** — private functions are tested in isolation before
  the main function is touched. A failure in a helper points immediately
  to the helper, not to the caller.
- **One assertion per test** — each test checks one specific field or
  behaviour. When a test fails, the failure message tells you exactly
  what broke without reading the test body.
- **Immutability always verified** — Python passes dicts by reference.
  Any node that accidentally mutates state it receives will corrupt
  LangGraph's state across turns. Every suite has a dedicated immutability
  group.
- **Defensive perimeter** — the happy path tests could fit in 5 tests.
  Everything else is protecting the system from bad inputs, future
  refactors, and accidental complexity being added.
- **PRD traces as tests** — the manual verification traces written in
  each PRD are turned directly into executable tests. If these pass,
  the implementation matches the specification.

---

## route_node

**File:** `recommender/test/test_route_node.py`
**Total tests:** ~102
**What it tests:** `route_node()`, `route_decision()`, and the two
module-level constants `ROUTE_CLARIFICATION` / `ROUTE_NORMAL`.

---

### Group A — `route_node` Return Value (11 tests)

`route_node` must always return exactly `{}` regardless of any input.

Every conceivable input is tested: normal state, clarification state,
empty state, `None` interaction, `None` config, empty config, mock config,
and 10 repeated calls. The assertion is not just `result == {}` — it also
checks `isinstance(result, dict)` and `len(result) == 0` to rule out
falsy subclasses.

**Why:** LangGraph calls this node first on every turn. If it ever returns
anything other than `{}`, it could accidentally overwrite state fields via
the reducer. This is the most fundamental contract of the node.

---

### Group B — State Immutability (6 tests)

`route_node` must not touch the state object it receives.

Tests check that individual fields are unchanged after the call, no new
keys are added to the state dict, the `interaction` object is the exact
same object in memory (`is` check, not just `==`), and deep field equality
holds across all interaction fields simultaneously.

**Why:** Python passes dicts by reference. If `route_node` accidentally
wrote to `state["interaction"].clarification_needed` or added a key to
the state dict, LangGraph would see corrupted state on the next node in
the same turn.

---

### Group C — Config Handling (6 tests)

`route_node` accepts `RunnableConfig` but never reads it. All config
shapes must produce `{}`.

Tests cover realistic config shapes (`user_id`, `thread_id`, `tier`),
empty config `{}`, missing `configurable` key, and `None` config.

**Why:** LangGraph passes config to every node. `route_node` is documented
to ignore it entirely. These tests prevent a future developer from
accidentally adding config-reading logic that changes the return value.

---

### Group D — Core Routing Logic (10 tests)

The fundamental `True → "clarification"`, `False → "normal"` branch.

Tests cover explicit `True` and `False`, the default `InteractionState()`
which defaults `clarification_needed=False`, and a critical **return type
check** — the result must be a plain `str`, not a list. Also tests the
same routing at different `turn_count` values (1, 5, 10) to confirm turn
number never interferes.

**Why:** This is the entire purpose of `route_decision`. The return type
check is important because LangGraph handles fan-out from the graph edge
definition (`"normal": [node_a, node_b]`), not from this function
returning a list. Returning a list would break the graph.

---

### Group E — `clarification_question` Never Affects Routing (11 tests)

`clarification_question` has four meaningful semantic values in the system
(`zone_selection`, `need_more_info`, `zone_reactivated`, compliance note
strings). A developer might assume these should affect routing. They must
not — only `clarification_needed` matters.

Tests every `clarification_question` value with `clarification_needed=True`
(all → `"clarification"`) and with `clarification_needed=False` (all →
`"normal"`). Includes `None` and `""` as question values.

**Why:** This group documents a design intent as executable tests.
`clarification_handler` decides what to do based on `clarification_question`
— that is its job, not `route_decision`'s. These tests prevent the routing
logic from being polluted with sub-cases.

---

### Group F — Other `InteractionState` Fields Don't Affect Routing (10 tests)

`intent`, `active_zone_id`, `turn_count`, `pending_zones`, `current_zone`,
`query_relation` — none of these change the routing outcome.

Includes a **fully-populated `InteractionState`** test with all fields set,
both with `clarification_needed=True` and `False`. This is the most
realistic scenario a production turn would produce.

**Why:** Guards against drift. Over time, developers add fields to
`InteractionState`. Without these tests, it's tempting to add routing
logic like "if `intent == 'qa'`, route differently." These tests make
that change fail immediately until the design is explicitly re-evaluated.

---

### Group G — Defensive / Malformed State Handling (12 tests)

When state is broken, `route_decision` must not raise. It must log a
warning and return `ROUTE_NORMAL`.

Covers: missing `interaction` key, `None` interaction, plain dict (no
`.clarification_needed` attribute), integer, string, list, a `MagicMock`
with `spec=[]` (no attributes at all), extra unknown keys alongside valid
interaction, and `state=None`.

Also verifies the **log level** — must be `WARNING`, not `ERROR` or
`CRITICAL`, and the warning message must contain `"clarification_needed"`
so engineers know exactly what went wrong.

**Why:** LangGraph guarantees well-formed state in normal operation, but
corrupt state can arrive from checkpointing bugs, test fixtures, or
migration errors. The defensive fallback to `"normal"` is the safe choice
because the downstream LLM nodes will handle any inconsistency.

---

### Group H — Type Coercion and Truthy/Falsy Edge Cases (5 tests)

Pydantic coerces `1 → True` and `0 → False` on model construction. Tests
verify this coercion produces the correct routing outcome.

Also tests the post-reset scenario: a new `InteractionState(clarification_needed=False)`
correctly routes to normal, simulating what `cleanup_node` produces at the
start of a fresh turn.

**Why:** Data can arrive from a database as an integer `0` or `1` rather
than a Python `bool`. Pydantic handles the conversion, but the routing
must still work correctly on the converted value.

---

### Group I — Module-Level Constants (8 tests)

`ROUTE_CLARIFICATION == "clarification"` and `ROUTE_NORMAL == "normal"`
are stable, importable, and exactly match the keys used in `graph.py`'s
`add_conditional_edges`.

Checks exact string values, both are `str` instances, they are distinct
from each other, `route_decision` returns the **same interned string
object** (`is` check, not just `==`), importability from the module
(simulating what `graph.py` actually does), and that the full set of
possible return values from `route_decision` exactly covers the graph
edge key set.

**Why:** These constants are consumed by `graph.py`. If they drift — e.g.
someone renames `"normal"` to `"default"` — the graph breaks silently at
runtime with no import error, just wrong routing. The import test
specifically simulates the `from route_node import ROUTE_CLARIFICATION`
pattern that `graph.py` uses.

---

### Group J — Logging Behaviour (7 tests)

Correct log levels on each path:
- Normal path → `DEBUG` log mentioning `"normal"`
- Clarification path → `DEBUG` log mentioning `"clarification"`
- Defensive path → `WARNING` with `"clarification_needed"` in the message
- No `WARNING` or higher on happy paths
- No `ERROR` logs ever

Uses pytest's `caplog` fixture which captures log records without needing
to mock the logger.

**Why:** In production, monitoring systems alert on `ERROR` and `WARNING`
logs. A `WARNING` on every healthy turn would cause alert fatigue and mask
real issues. A missing `WARNING` on a broken state would silence real bugs.

---

### Group K — Re-entrancy and Repeated Calls (7 tests)

The functions are stateless. Repeated calls on the same input must always
give the same result.

Tests 20 repeated calls with `True`, 20 with `False`, alternating
`True`/`False` calls, two separate state objects called in interleaved
fashion, and the same object reference called 10 times.

**Why:** If there were any module-level mutable state (a counter, a cache,
a flag), repeated calls would drift. LangGraph can call the same node
multiple times in a ReAct loop. The results must be deterministic.

---

### Group L — Integration: Both Functions Together (9 tests)

Simulates exactly what LangGraph does: calls `route_node` then
`route_decision` on the same unmodified state, checks both results, and
verifies state fields are unchanged after both calls.

Scenarios: Turn 1 defaults, zone selection pending (Turn 2), post-
clarification reset (Turn 3, back to normal), pushback scenario (no
clarification needed), defensive path end-to-end (broken state → both
return safely).

**Why:** Unit testing each function in isolation is necessary but not
sufficient. This group validates the **contract between them**: `route_node`
does not modify state, so `route_decision` sees the original state and
routes correctly. Any accidental mutation in `route_node` would be caught
here even if Group B missed it.

---

---

## clarification_handler

**File:** `recommender/test/test_clarification_handler.py`
**Total tests:** ~175
**What it tests:** Three private helpers (`_parse_zone_id_from_message`,
`_activate_zone`, `_build_pending_zones`, `_handle_need_more_info`) and
the main `clarification_handler()` function across all three branches.

---

### Group A — `_parse_zone_id_from_message`: Format 1 (prefix string) (12 tests)

Tests the primary wire format `zone_selected:<zone_id>`.

Covers: basic parsing, leading/trailing whitespace on the full message,
space after the colon, empty zone_id returning `None`, whitespace-only
zone_id returning `None`, complex zone IDs with hyphens and numbers,
and the important design point that **Format 1 does not validate against
known zones** — it returns whatever follows the colon. Validation is
the caller's job.

Also tests that Format 1 does not fall through to other formats once
matched, and that the prefix match is case-sensitive.

**Why:** Format 1 is the primary format the frontend sends. Most zone
selection messages will hit this path. Whitespace edge cases are tested
because frontend message construction is not always clean.

---

### Group B — `_parse_zone_id_from_message`: Format 2 (JSON) (14 tests)

Tests `{"type": "zone_selected", "zone_id": "..."}`.

Covers: valid JSON, extra fields ignored, wrong `type` value, missing
`type`, missing `zone_id`, empty and whitespace `zone_id` returning
`None`, zone_id whitespace trimming, malformed JSON not crashing, JSON
arrays and nulls, integer JSON. Also confirms Format 2 does not validate
against known zones.

**Why:** Some frontend implementations send structured JSON instead of the
prefix string. The parser must handle malformed JSON gracefully — a
`json.JSONDecodeError` must be caught and fall through to Format 3, not
propagate up and crash the node.

---

### Group C — `_parse_zone_id_from_message`: Format 3 (bare zone_id) (9 tests)

Tests the last-resort fallback — raw zone_id string that matches a known
zone exactly.

Covers: exact match, case sensitivity (must be exact), partial match
returns `None`, superset match returns `None`, surrounding whitespace
stripped before matching, empty known zones always returns `None`, and
single-zone known set.

**Why:** Format 3 is a recovery mechanism. Users sometimes type or paste
a zone ID directly rather than clicking the structured UI. The exact-match
requirement prevents false positives — "living_room" must not match
"living_room_1".

---

### Group D — `_parse_zone_id_from_message`: Failures and edge cases (9 tests)

Everything that should return `None` across all three formats failing.

Covers: empty string, whitespace only, newline only, arbitrary prose, very
long content (10,000 chars), multiline content, empty known zones with
Format 3. Also confirms the function **never raises** — iterates over all
failure cases and asserts each returns `None` without an exception.

**Why:** The parser is called from inside `clarification_handler` which
has a "never crash" contract. If the parser raised on any input, it would
break that contract. The no-raise test is a single parameterised sweep
that catches any unhandled exception path.

---

### Group E — `_activate_zone`: Field preservation and `turn_activated` logic (15 tests)

Tests the zone activation helper in complete isolation.

The central rule is `turn_activated` set-once semantics: if `None`
(first activation), set to `turn_count`; if already set (revisit),
preserve it regardless of current `turn_count`. Tests every field copied
across — `zone_id`, `user_label`, `zone_request`, `image_index`,
`current_recommendation`, `recommendation_history`. Also tests that all
prior status values (`unstarted`, `has_recommendation`, `complete`,
`dismissed`, `active`) all produce `status="active"`, and that the
original session object is not mutated.

**Why:** `_activate_zone` is the most data-critical helper. A single
field not being copied would silently lose zone data. The `turn_activated`
rule is particularly subtle — preserving it on revisit is what allows
the supervisor to know how long ago a zone was first started.

---

### Group F — `_build_pending_zones`: Filtering logic (8 tests)

Tests the zone chip builder. Three filters must apply simultaneously:
zone must be `"unstarted"`, must have a non-`None` `zone_request`, and
must not be the activated zone.

Key tests: activated zone excluded by **ID match**, not by status (so
even an `"unstarted"` activated zone is excluded), all non-`"unstarted"`
statuses excluded, zones with `None` zone_request excluded, single-zone
session returns empty list. Also confirms the returned items are the
`zone_request` dicts, not `ZoneSession` objects.

**Why:** `pending_zones` drives the zone chip UI. Wrong content here
means the user sees incorrect or duplicate zone options. The ID-based
exclusion test is important because the activated zone may still have
`"unstarted"` status briefly during the activation sequence.

---

### Group G — `_handle_need_more_info`: Return structure (9 tests)

Tests the private fallback helper directly.

The most important assertion: `"world_model"` is **intentionally absent**
from the return dict. This is not a bug — it means the `merge_world_model`
reducer receives no zone update and all existing zone state is fully
preserved. Tests also confirm other `InteractionState` fields like
`turn_count`, `intent`, `active_zone_id` are carried forward unchanged,
return has exactly two keys (`interaction` and `metadata`), and `None`
`clarification_question` is handled cleanly.

**Why:** The absence of `"world_model"` in the return is a deliberate
design decision documented in the PRD. Without this test, a developer
might add `"world_model": WorldModel()` to make the return "look
complete" — which would wipe all zone sessions via the reducer.

---

### Group H — `clarification_handler` zone_selection happy path (13 tests)

End-to-end tests of the zone_selection success case, one test per output
field.

Verifies in separate tests: `active_zone_id` set, `clarification_needed`
cleared, `clarification_question` cleared for fresh zone, `current_zone`
set to zone_request, `active_zone_ids` list correct, `current_extraction`
set, `pending_zones` correct (excludes activated, excludes non-unstarted),
world_model update only contains the activated zone (sparse update
pattern), `turn_activated` set correctly, return has exactly three keys,
`metadata.tools_called` records the agent name.

**Why:** One assertion per test means a failure points to exactly one
broken field without reading the test body. If all fields were checked in
one test, a single failure would require debugging which of ten assertions
failed.

---

### Group I — zone_selection revisit detection (9 tests)

Focused entirely on the `is_revisit` branch and `"zone_reactivated"` signal.

Tests every status that triggers `"zone_reactivated"` (`complete`,
`has_recommendation`, `dismissed`) and every status that does not
(`unstarted`, `active`). Verifies that on revisit: `turn_activated` from
first activation is preserved, `status` still becomes `"active"`,
`clarification_needed` still clears, `current_recommendation` is
preserved (so supervisor can reference the prior recommendation when
acknowledging the revisit).

**Why:** The `"zone_reactivated"` signal is the supervisor's cue to open
with "Back to your living room..." rather than treating it like a fresh
zone. If the detection is wrong — either false positives or missed
revisits — the supervisor's response will feel broken to the user.

---

### Group J — All three message formats through the full handler (8 tests)

Same as Groups A–C but tested through `clarification_handler` itself,
not just the parser.

Confirms each format activates the correct zone end-to-end, whitespace
handling works at the handler level, and Format 1 takes priority when
a message could technically match Format 3 as well (e.g. message is
`"zone_selected:bedroom_1"` and `"zone_selected:bedroom_1"` happens to
be a known zone_id — Format 1 should still win).

**Why:** Passing parser tests does not guarantee the handler calls the
parser correctly or uses its output correctly. These tests close that gap.

---

### Group K — zone_selection fallback / error paths (10 tests)

Every way zone_selection can fail must produce a safe fallback — same
behaviour as `need_more_info`: `clarification_needed=False`,
`clarification_question=None`, **no `"world_model"` key in return**.

Cases tested: empty messages list, `None` zone_sessions, empty
zone_sessions, unparseable message, empty message content, parsed
zone_id not found in zone_sessions, prefix with empty zone_id, JSON
missing zone_id field. Also confirms metadata is recorded even on fallback
and none of these cases raise.

**Why:** Zone selection parsing can fail for many reasons — stale frontend
state, network issues causing a doubled message, user typing a response
instead of clicking. Every failure path must degrade gracefully. The
shared `_assert_need_more_info_fallback` helper keeps these assertions
consistent across all cases.

---

### Group L — `need_more_info` path (10 tests)

Tests the `"need_more_info"` branch comprehensively.

Key assertions: `"world_model"` absent from return, other `InteractionState`
fields (`turn_count`, `active_zone_id`, `intent`) preserved, empty messages
don't crash, long descriptive messages work fine, return has exactly two
keys. Also tests that zone_sessions are not included in the return even
when zone_sessions exist in state.

**Why:** `need_more_info` is the simplest branch but the most likely to
accumulate accidental changes. The "exactly two keys" test and world_model
absence test guard against someone adding logic that "helpfully" returns
world_model updates on this path.

---

### Group M — Unknown / fallback path (7 tests)

Any unrecognised `clarification_question` value must fall back safely.

Tests: `None`, empty string, arbitrary string, `"zone_reactivated"`,
compliance note string, numeric string. The last two are especially
important — they are real values in the system that normally arrive with
`clarification_needed=False`, so they should never reach this handler.
But if they somehow did (state corruption, migration bug), they must not
crash and must not accidentally activate zones.

A parameterised no-raise sweep confirms no unknown value can cause an
unhandled exception.

**Why:** `clarification_question` is used for multiple semantic purposes
in the system. Any of those values could end up here due to a logic bug
elsewhere. The handler's "never crash" contract must hold for all of them.

---

### Group N — State immutability (5 tests)

Verifies that `clarification_handler` never mutates the state dict it
receives.

Tests check: `interaction` fields unchanged after zone_selection call,
`zone_sessions` entries unchanged after zone_selection call (the activated
zone in the original state must still show its original status),
`interaction` unchanged after need_more_info call, no new keys added to
state dict, messages list length unchanged.

**Why:** Pydantic models are mutable. `model_copy()` is used throughout
to build new objects, but a developer might accidentally write
`session.status = "active"` directly on the received session. This would
corrupt the state across every node in the same turn that reads
`world_model.zone_sessions`.

---

### Group O — Return structure and types (11 tests)

Verifies that return values are the correct **types** across all paths.

Checks: `InteractionState` (not plain dict), `WorldModel` (not plain
dict), `ZoneSession` (not plain dict), `ExecutionMetadata`, `list` for
`active_zone_ids` and `pending_zones`, `dict` for `zone_sessions`.

**Why:** LangGraph reducers receive typed Pydantic objects. Returning a
plain `dict` where a `WorldModel` is expected would cause the
`merge_world_model` reducer to receive a dict argument instead of a
`WorldModel` instance, breaking field access and potentially silently
skipping all merges.

---

### Group P — Logging behaviour (9 tests)

Exact log levels on each path:
- `INFO` for zone already-active re-activation and revisit detection
- `WARNING` for empty messages, parse failures
- `ERROR` for state inconsistency (empty zone_sessions, unknown zone_id)
- Zero `WARNING` or above on clean happy paths (zone_selection success
  and need_more_info)

Uses `caplog` fixture with the exact logger name
`recommender.agents.supervisor.nodes.clarification_handler`.

**Why:** Production monitoring alerts on `ERROR` and `WARNING`. Logging
`ERROR` on every parse failure would cause alert fatigue. Logging nothing
on a state inconsistency would mask real bugs. The distinction between
`WARNING` (parse failed, safe fallback) and `ERROR` (state inconsistency,
something upstream went wrong) is meaningful for on-call engineers.

---

### Group Q — Re-entrancy and repeated calls (3 tests)

Confirms the handler is stateless. Repeated calls on the same input always
produce the same result. Two different state objects called in interleaved
fashion do not bleed into each other.

**Why:** LangGraph can retry nodes. If the handler had accumulated any
module-level state from a prior call, a retry would produce a different
result than the first call, causing inconsistent graph behaviour.

---

### Group R — Integration: PRD traces (6 tests)

Takes the five exact manual traces written in the PRD verification section
and turns them into executable tests. Also adds a realistic multi-zone
simulation.

The five PRD traces cover:
1. Fresh zone selection with one pending zone
2. Revisit of a completed zone
3. `need_more_info` response
4. Bare zone_id fallback format
5. Unknown zone_id graceful fallback

The multi-zone simulation (3 zones, user picks the second one) exercises
`pending_zones`, `active_zone_ids`, `turn_activated`, and sparse
world_model update simultaneously in a single test — the closest thing to
a real production turn.

**Why:** PRD traces encode the author's intent at the moment of design.
Making them executable means the implementation is permanently tested
against that intent. If the PRD says "pending_zones = []" in trace 1,
that assertion will catch any future regression that changes pending zone
filtering logic.

---

*Document last updated: Step 15 of the FloraMind build sequence.*
*Next node to implement: `cleanup_node` (Step 16).*