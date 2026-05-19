# FloraMind Supervisor Agent — Conversation Flow Design
## Complete Theory, Phases, Reasoning, and Assumptions

> **Document Type:** Flow Design Reference
> **Status:** Final — locked design before implementation
> **Purpose:** Captures all design decisions, reasoning, and assumptions
>              so no context is lost going into implementation

---

## Table of Contents

1. [Core Mental Model](#1-core-mental-model)
2. [Fundamental Assumptions](#2-fundamental-assumptions)
3. [The Workspace Concept](#3-the-workspace-concept)
4. [Conversation Phases](#4-conversation-phases)
5. [Image Flow Design](#5-image-flow-design)
6. [Classification System](#6-classification-system)
7. [Zone Navigation Rules](#7-zone-navigation-rules)
8. [UI and UX Decisions](#8-ui-and-ux-decisions)
9. [Edge Cases and How They Are Handled](#9-edge-cases-and-how-they-are-handled)
10. [What Is Deliberately Out of Scope](#10-what-is-deliberately-out-of-scope)
11. [Decision Log — Why We Rejected Alternatives](#11-decision-log--why-we-rejected-alternatives)

---

## 1. Core Mental Model

A FloraMind conversation is not a linear thread. It is a **workspace** containing
multiple zones, each being worked on independently, with the user navigating
between them.

The chat thread is the communication channel. The workspace is the real state.

Think of it like a designer's desk with multiple project folders:
- One folder is open and being worked on (active zone)
- Others are on the desk waiting (pending zones)
- Some are filed away but retrievable (completed zones)
- The designer can pick up any folder at any time

The AI navigates between these folders. Nothing is ever lost unless the user
explicitly asks to start fresh.

---

## 2. Fundamental Assumptions

These assumptions were arrived at through deliberate design discussion.
Each one has a reason. Do not change them without revisiting the reasoning.

### A2.1 — One active zone at a time

**Assumption:** Only one zone is being actively processed at any moment.

**Why:** Processing multiple zones simultaneously would produce shallow
recommendations for all zones rather than deep, high-quality recommendations
for one. Focused conversations produce better plant recommendations. This is
a product quality decision, not a technical limitation.

### A2.2 — Images belong to active zone post-Turn 1

**Assumption:** Any image uploaded after Turn 1 belongs to the currently
active zone. No LLM linking needed for mid-conversation images.

**Why:** At Turn 1, user uploads images alongside zone descriptions.
The extraction LLM has full context (image + text) to link images to zones.
After Turn 1, the conversation has an active zone. An image uploaded at that
point is unambiguously for that zone — the user is in the middle of working
on it. Requiring the user to specify which zone an image belongs to mid-conversation
would be friction with no benefit.

### A2.3 — Turn 1 multi-image linking is done by extraction LLM

**Assumption:** When multiple images arrive with Turn 1, the extraction LLM
links each image to its zone via `linked_image_index` in `ZoneRequest`.

**Why:** The extraction LLM has simultaneous access to all images and all
zone descriptions. It can reason about which image shows which room. The
`analysis_trace` field forces it to reason step by step before committing
to a link, making this reliable. This is a one-time operation per conversation.

### A2.4 — Max 4 images per conversation

**Assumption:** Backend enforces a maximum of 4 image uploads per conversation.

**Why:** Practical limit to prevent abuse and keep processing manageable.
Users describing more than 4 distinct zones with images in one conversation
is an extreme edge case. This limit is enforced at the backend route level
before the AI pipeline is involved.

### A2.5 — new_context means complete workspace wipe

**Assumption:** When classification detects `new_context`, everything in
the current workspace is cleared — all zone sessions, all images, all
recommendations.

**Why:** `new_context` means the user has fundamentally changed what they
are doing. Not a different zone of the same task — a completely different
task. Partial preservation would be confusing and incorrect. The chat
history remains visible in the UI but the AI starts fresh.

### A2.6 — Zone transition covers revisiting completed zones

**Assumption:** There is no separate `context_switch_back` mechanism.
Revisiting a prior zone uses the same `zone_transition` classification.

**Why:** `context_switch_back` was originally designed to restore prior
extraction state from a history keyed by turn number. With ZoneSession
as the abstraction, every zone's state is always preserved regardless
of turn number. Switching back to living room after working on office
is just a zone transition to living room. No special mechanism needed.
This simplification eliminates an entire class of design complexity.

### A2.7 — System proactively mentions pending zones only at natural breakpoints

**Assumption:** The system mentions pending zones once, after delivering
a recommendation for the current zone. It never interrupts mid-flow.

**Why:** Interrupting a refinement conversation to suggest switching zones
breaks user focus and feels intrusive. Mentioning it after a recommendation
is delivered is a natural breakpoint where the user is deciding what to do
next. One mention, not repeated.

### A2.8 — "Forget all this" means new_context, "forget the office" means zone dismissal

**Assumption:** Global resets are new_context. Removing one zone is zone
dismissal — that zone gets marked as dismissed in its ZoneSession and the
supervisor stops proactively mentioning it.

**Why:** These are semantically different user intents. Conflating them
would either over-wipe or under-wipe state. Classification LLM distinguishes
them by scope of language — "all this", "everything", "start over" implies
global; naming a specific zone implies local.

---

## 3. The Workspace Concept

### What a Workspace Contains

At any point in a conversation, the workspace contains:

```
zone_sessions:
  living_room:
    status: has_recommendation
    zone_request: {full ZoneRequest dict}
    image: {url, hash, analysis} or null
    current_recommendation: {plants, placement, etc.}
    recommendation_history: [prior recommendations]
    turn_activated: 1

  office:
    status: active
    zone_request: {full ZoneRequest dict}
    image: {url, hash, analysis} or null
    current_recommendation: null (not yet produced)
    recommendation_history: []
    turn_activated: 4

  bedroom:
    status: unstarted
    zone_request: {full ZoneRequest dict}
    image: null
    current_recommendation: null
    recommendation_history: []
    turn_activated: null

active_zone_id: "office"
```

### Zone Status Lifecycle

```
unstarted → active → has_recommendation → complete
                ↑                              |
                └──────────────────────────────┘
                         (revisit)

dismissed: special status, zone exists but user asked to skip it
           supervisor does not proactively mention dismissed zones
```

### What Persists vs What Is Ephemeral

```
PERSISTS across turns (in ZoneSession):
  zone_request (description, constraints, preferences)
  image (url, hash, analysis)
  current_recommendation
  recommendation_history
  status

EPHEMERAL (reset each turn by cleanup_node):
  plant_candidates
  placement_slots
  plant_placement
  inpainted_images
  last_tool_error
  turn_extraction
```

---

## 4. Conversation Phases

### Phase 1 — Intake

**What it is:** The first message of the conversation. The system has no
prior context. Everything starts here.

**What can arrive:**
```
A) Text only, single zone
   "plants for my living room, bright light, boho vibe"

B) Text only, multiple zones
   "plants for my living room and office"

C) Text + images
   "plants for my living room" + lr.jpg

D) Text + multiple images + multiple zones
   "living room and office" + lr.jpg + office.jpg

E) Image with minimal text
   "help me" + lr.jpg
```

**What happens:**
- Extraction LLM runs on the full message (text + all images simultaneously)
- Produces `MultiZoneExtractionResult` with one or more `ZoneRequest` objects
- Each `ZoneRequest` may have `linked_image_index` pointing to an image
- `ZoneSession` created for every detected zone
- Images linked to zones per extraction LLM output

**Why extraction LLM runs on everything at once:**
This is the only moment in the conversation where text and multiple images
arrive together. The LLM needs full context to correctly link images to zones.
After this moment, images always arrive one at a time for the active zone.

**Outcome:**
- If one zone detected → skip to Phase 3 (zone active, no selection needed)
- If multiple zones detected → go to Phase 2 (zone selection)

---

### Phase 2 — Zone Selection

**What it is:** The system detected multiple zones and needs the user to
choose which one to work on first.

**Why this phase exists:**
Processing multiple zones simultaneously produces shallow results.
User must pick one focus. Without explicit selection, the system would
have to guess which zone to prioritise, which leads to wrong assumptions.

**How it works — UI level:**
The supervisor emits a structured streaming event of type `zone_selection`.
The frontend renders this as interactive zone cards with select buttons,
similar to how Claude Code presents options. User clicks one zone card.

**Why a structured event and not just text:**
Text-based zone selection ("which zone first?") requires the next user
message to be parsed for a zone name. This introduces ambiguity —
"living room please" vs "I think living room" vs "start with lr".
A structured UI event eliminates this entirely. The selection is
unambiguous. The frontend sends back a clean `zone_selected: "living_room"`
event, not free text.

**What the selection message looks like to the pipeline:**
The frontend sends a structured selection as the next user message.
Classification sees this as `zone_transition` with a clear `target_zone_id`.
No extraction needed for a pure selection message — route_node detects
`clarification_needed == True` and bypasses the extraction+classification
parallel calls entirely.

**Outcome:**
- Selected zone becomes active (status → active)
- Other zones remain in workspace as unstarted
- active_zone_id set to selected zone
- Go to Phase 3

---

### Phase 3 — Working on Active Zone

**What it is:** The main working phase. One zone is active. The system
is building context, producing recommendations, and refining them.

**Sub-states within Phase 3:**

**Sub-state 3A — Building Context**
Active zone has no recommendation yet. System may need more information.
Supervisor may ask clarifying questions. User may upload an image for this
zone if they haven't already.

Transitions out:
- Enough context gathered → supervisor produces recommendation → Sub-state 3B
- Image uploaded → linked to active zone → continue building context

**Sub-state 3B — Has Recommendation**
Active zone has a recommendation. User can now:

```
Continue refining:
  "make it more tropical" → refinement → updated recommendation

Discuss the recommendation:
  "tell me more about the Snake Plant" → continuation → QA response, no state change

Request completely fresh recommendation for this zone:
  "try something completely different" → new_recommendation → fresh rec, context kept

Move to another zone:
  "ok now office" → zone_transition → Phase 4

Start completely fresh:
  "forget all this, I want to do a restaurant" → new_context → Phase 1 reset
```

**Why Sub-state 3B has so many transitions:**
This is the most natural moment for a user to make a decision about
what to do next. The system needs to understand all possible user
intents at this point and route them correctly. Each transition has
a distinct meaning and leads to a different outcome.

---

### Phase 4 — Zone Navigation

**What it is:** The user is transitioning from one zone to another.

**Two types of zone navigation:**

**Type A — Moving to a pending zone (status: unstarted)**
Zone was described in Phase 1 but never worked on. It already has a
`ZoneRequest` from the initial extraction. It may or may not have an image.

What happens:
- Current active zone status → complete
- Target zone status → active
- active_zone_id → target zone
- If target zone has image → use it immediately
- If target zone has no image → supervisor may ask user to upload one (optional)
- Supervisor presents whatever context exists for target zone and begins

**Type B — Revisiting a completed zone (status: complete or has_recommendation)**
Zone was worked on before. It has a full `ZoneRequest`, possibly an image,
and a recommendation.

What happens:
- Current active zone status → complete
- Target zone status → active (reactivated)
- active_zone_id → target zone
- Supervisor presents prior recommendation:
  "Back to your living room. Here's what we had: [recommendation].
   Want to continue refining or try a different direction?"

**Why there is no separate "revisit" mechanism:**
Both types use `zone_transition`. The difference is handled by the merge
node checking the target zone's status in zone_sessions. If status is
`unstarted` → fresh start for that zone. If status is `complete` or
`has_recommendation` → reactivate with existing data. The classification
output is the same (`zone_transition` with `target_zone_id`). The merge
node applies different logic based on what it finds in zone_sessions.

**Why completed zones are never deleted:**
A user may want to come back to a prior zone at any time. There is no
way to predict when. Preserving all zone sessions for the lifetime of
the conversation ensures revisiting is always possible without any
special mechanism.

---

### Phase 5 — Proactive Zone Suggestion

**What it is:** After delivering a recommendation, the supervisor
proactively mentions that other zones are waiting, giving the user
a natural prompt to continue.

**When it triggers:**
Only after a recommendation is delivered in Sub-state 3B. Never during
refinement. Never mid-conversation. Once per zone completion, not repeated.

**How it looks:**
The supervisor's recommendation response ends with a natural mention:
```
"...I'd recommend the Snake Plant for your corner and Pothos for the shelf.

Your office and bedroom are also ready to work on whenever you'd like."
```

The frontend renders the pending zone names as clickable chips below
the message. User can click a chip or just type their next message.

**Why this is good UX:**
Users may forget they have other zones pending, especially in longer
conversations. A gentle reminder at a natural breakpoint helps without
being intrusive. Rendering as chips makes it actionable with one click
rather than requiring the user to type a zone name.

**Why we do not interrupt mid-flow:**
Interrupting a refinement conversation to ask about other zones breaks
user focus. If the user is in the middle of refining their living room
recommendation, they do not want to be asked about the bedroom. The only
right moment to mention it is when the current zone has a complete result.

---

### Phase 6 — Complete Workspace Reset (new_context)

**What it is:** User has fundamentally changed what they are doing.
The entire workspace is cleared and the conversation starts fresh
from the new query.

**What triggers it:**
Classification LLM detects `new_context` based on the user's message
being completely disconnected from the current workspace context.

Typical triggers:
```
"forget all this"
"start over"
"actually I want to do something completely different"
"this is for a restaurant, not my home"
```

**What gets wiped:**
```
All zone_sessions → cleared
All images in zone_sessions → cleared
active_zone_id → None
All pipeline intermediates → cleared
```

**What does NOT get wiped:**
```
Chat message history → stays visible in UI
Session context (user_id, tier, preferences) → preserved
```

**Why the chat history stays:**
The user can scroll up and see what was discussed before. This is
standard chat behaviour. Wiping the chat history would be disorienting.
The AI starting fresh on its working context is invisible to the user —
they just notice the AI responds to their new topic naturally.

**How it feels to the user:**
Exactly like telling a human "forget that, let's talk about X instead."
The human doesn't lose their memory of the prior conversation but they
shift their focus entirely to the new topic. The AI behaves the same way.

---

## 5. Image Flow Design

### The Two Image Rules

These two rules together cover every image scenario with no ambiguity:

**Rule 1 — Turn 1 images are linked by extraction LLM**

When images arrive with the first message, the extraction LLM has
full context of all images and all zone descriptions simultaneously.
It assigns `linked_image_index` on each `ZoneRequest` to indicate
which image belongs to that zone.

This is reliable because:
- LLM sees all images and text at once
- `analysis_trace` forces step-by-step reasoning before linking
- `source_type` field distinguishes `linked_match`, `text_only`, `image_auto`
- If linking is wrong, user will notice in the recommendation and correct it
  (treated as a refinement — "that's my kitchen not my living room")

**Rule 2 — Post-Turn 1 images belong to active zone**

After Turn 1, any uploaded image belongs to whatever zone is currently
active. No LLM linking needed. The active zone is always known.

This is unambiguous because:
- The user is in the middle of working on the active zone
- Uploading an image in this context is clearly for that zone
- No other interpretation is reasonable

### Image Scenarios

**Scenario 1 — Turn 1 single image + single zone**
```
"plants for my living room" + lr.jpg
→ extraction: linked_image_index=0 on living_room ZoneRequest
→ ZoneSession["living_room"].image = lr.jpg data
```

**Scenario 2 — Turn 1 multiple images + multiple zones**
```
"living room and office" + lr.jpg + office.jpg
→ extraction: 
    living_room ZoneRequest → linked_image_index=0
    office ZoneRequest → linked_image_index=1
→ ZoneSession["living_room"].image = lr.jpg data
→ ZoneSession["office"].image = office.jpg data
```

**Scenario 3 — Turn 1 fewer images than zones**
```
"living room, office, bedroom" + lr.jpg
→ extraction:
    living_room → linked_image_index=0
    office → linked_image_index=null (no image)
    bedroom → linked_image_index=null (no image)
→ ZoneSession["living_room"].image = lr.jpg data
→ ZoneSession["office"].image = null
→ ZoneSession["bedroom"].image = null
→ When office or bedroom become active, supervisor may ask for image
```

**Scenario 4 — Image uploaded mid-conversation (active zone has no image)**
```
Active zone = office, no image yet
Turn 5: "here's my office" + office.jpg
→ Rule 2: image belongs to active zone (office)
→ ZoneSession["office"].image = office.jpg data
→ classification: refinement (same zone, now has image)
→ supervisor re-evaluates with image context
```

**Scenario 5 — Better photo mid-conversation**
```
Active zone = living room, has lr_v1.jpg
Turn 4: "here's a better photo" + lr_v2.jpg
→ Rule 2: image belongs to active zone (living room)
→ New hash ≠ ZoneSession["living_room"].image.hash
→ ZoneSession["living_room"].image updated to lr_v2.jpg
→ classification: refinement (same zone, updated image)
→ supervisor re-evaluates with new image
```

**Scenario 6 — Image arrives with zone transition**
```
Active zone = living room
Turn 6: "now office" + office.jpg
→ classification: zone_transition, target=office
→ merge node activates office
→ Rule 2 applies to new active zone: image belongs to office
→ ZoneSession["office"].image = office.jpg data
→ supervisor works on office with image
```

**Scenario 7 — Image arrives during zone selection (no active zone)**
```
Turn 1: "living room and office" + lr.jpg
→ Extraction runs with image → Rule 1 applies
→ This is NOT a mid-conversation upload, this IS Turn 1
→ Standard Turn 1 linking via extraction LLM
```

Note: There is no scenario where an image arrives with truly no zone
context because Turn 1 extraction always runs on the first message
and can always infer a zone from image content if text is absent
(via image_auto source_type).

### What Happens When Zone Has No Image But Placement Is Requested

When a zone becomes active and has no image, but the user's intent
includes placement:

```
Active zone = bedroom (no image)
User intent = placement/recommendation_with_placement

Supervisor options:
  Option A: Ask for image
    "Do you have a photo of your bedroom? An image helps me 
     suggest specific placement spots. You can also describe 
     the space and I'll work with that."

  Option B: Proceed with text-only
    If user description is detailed enough (surfaces, layout, light)
    supervisor can produce text-based placement recommendations
    without image.
```

The supervisor makes this decision based on how much spatial context
exists in the zone_request. If `spatial_geometry` has enough detail,
proceed. If sparse, ask for image. This is a supervisor routing decision,
not a hard rule.

---

## 6. Classification System

### What Classification Node Does

Classification node runs in parallel with extraction node on every turn
(except bypassed turns — see route_node). It answers one question:

**"What is the relationship between this message and the current workspace?"**

### What Classification Node Receives

```
Input to classification LLM:
  - Current message text
  - Last N messages of conversation history
  - active_zone_id (label, not full dict)
  - All zone_session labels and statuses
    e.g. "living_room (has_recommendation), office (active), bedroom (unstarted)"
  - image_hash_changed boolean for active zone
    (True if image in this turn differs from active zone's current image)
```

**Why zone session labels and statuses:**
The LLM needs to know what zones exist to detect zone_transition correctly.
If user says "now office" and office is a known zone in the workspace,
that is zone_transition. If user says "now the rooftop" and no rooftop
zone exists, that is either new_context or a new zone being described.
Without this context, classification cannot make this distinction.

**Why NOT the full ZoneRequest dicts:**
Classification only needs to know zones exist and their status.
Full ZoneRequest dicts are large and would bloat the classification
prompt unnecessarily. Labels and statuses are sufficient.

### query_relation Values — Complete Definitions

**continuation**
User is talking about the active zone. Nothing new. No constraint changes.
No zone switching. Pure conversation, discussion, or QA about current state.

```
Examples:
  "Tell me more about the Snake Plant"
  "Why did you recommend Pothos for the shelf?"
  "What's the care level for these plants?"

State effect: Nothing changes. Supervisor responds conversationally.
```

**refinement**
User is updating something about the active zone's description,
constraints, or preferences. Zone stays the same. Description gets updated.

```
Examples:
  "Actually I have cats so keep it pet safe"
  "Make it more low maintenance"
  "The light is actually brighter than I described"
  "Here's a better photo" + image

State effect: 
  Active ZoneSession.zone_request updated with delta from extraction
  If image present: ZoneSession.image updated
  Supervisor regenerates recommendation with updated context
```

**new_context**
User has completely changed the topic. Not a zone transition. Not a
refinement. A fundamentally different request disconnected from the
current workspace.

```
Examples:
  "Forget all this, I want to do a restaurant"
  "Start over"
  "Actually I'm redesigning a commercial space"

State effect:
  All zone_sessions cleared
  All images cleared
  active_zone_id = None
  New extraction result creates fresh zone_sessions
  Back to Phase 1/2
```

**zone_transition**
User is moving to a different zone. Could be a pending zone, a
completed zone (revisit), or referencing a zone by name.

```
Examples:
  "Ok now office" (pending zone)
  "Go back to the living room" (revisit completed zone)
  "Let's do the bedroom next" (pending zone)
  "What about the office?" with zone context (transition + implicit question)

State effect:
  Current active zone status → complete
  target_zone_id zone → active
  active_zone_id → target_zone_id
  Extraction result for this turn → IGNORED
    (We use existing ZoneSession data for the target zone)
  If target zone is unstarted → supervisor begins fresh for that zone
  If target zone is complete/has_recommendation → supervisor presents
    prior state and asks how to proceed
```

**new_recommendation**
User wants a fresh recommendation for the active zone but wants to
keep all the context (description, constraints, image).

```
Examples:
  "Try something completely different"
  "Show me other options"
  "I don't like these plants, give me alternatives"

State effect:
  ZoneSession.zone_request PRESERVED (all context kept)
  ZoneSession.current_recommendation → rotated to recommendation_history
  ZoneSession.current_recommendation = None
  Supervisor generates fresh recommendation from same context
```

**Why new_recommendation is separate from refinement:**
Refinement updates the zone context and generates a recommendation
that reflects the updated context. new_recommendation keeps the context
exactly as-is and generates a different recommendation from the same
inputs. These are fundamentally different operations and the supervisor
needs to know which one is happening to behave correctly.

### Classification LLM Gets target_zone_id Too

When classification detects `zone_transition`, it also identifies
which zone the user is transitioning to. This is output as `target_zone_id`.

The LLM matches the user's message against known zone session labels.
If "office" is in the workspace zones, "now office" → target_zone_id = "office".
If no match found, supervisor may ask for clarification.

---

## 7. Zone Navigation Rules

### Route Node — The Bypass Mechanism

Before extraction and classification run in parallel, route_node checks
whether to bypass them entirely. Route_node is pure Python, no LLM.

```
Route node decision tree:

if clarification_needed == True:
  → bypass to clarification_handler
  → (user is answering a system question, no extraction needed)

elif all active zone is None AND image present:
  → this cannot happen post-Turn 1 (images always have active zone post-T1)
  → if it somehow happens, go to clarification_handler

else:
  → run extraction_node ║ classification_node in parallel
```

**Why route_node exists:**
When `clarification_needed == True`, the user is responding to a direct
question from the system (e.g., zone selection). Running extraction on
"living room" (a zone selection response) would produce a sparse,
meaningless ZoneRequest. Running classification would produce an ambiguous
result. Both calls would be wasted. Route_node short-circuits this.

### Clarification Handler — Pure Python Zone Selection

When route_node sends to clarification_handler, this node handles
two cases:

**Case 1 — Zone selection response**
`clarification_needed == True`, user selected a zone from the UI card.

```
Reads: selected zone_id from structured frontend event
Sets: active_zone_id = selected zone
Sets: ZoneSession[selected].status = active
Sets: clarification_needed = False
Proceeds to supervisor_node with selected zone's data
```

**Case 2 — Zone transition detected post-Turn 1**
`clarification_needed == False` but `query_relation == zone_transition`
from classification output. Merge node handles this, not clarification_handler.

### Merge Node — Decision Center After Parallel Processing

After extraction and classification complete, merge_node applies
the query_relation logic:

```
zone_transition:
  → ignore extraction result
  → current active zone status = complete
  → target zone status = active
  → active_zone_id = target_zone_id
  → if target has prior data → reactivate with existing ZoneSession data
  → if target is new → create ZoneSession from extraction result for that zone

new_context:
  → clear all zone_sessions
  → clear active_zone_id
  → build new zone_sessions from extraction result
  → if multiple zones → clarification_needed = True

refinement:
  → merge extraction delta into ZoneSession[active_zone_id].zone_request
  → if image present → update ZoneSession[active_zone_id].image

continuation:
  → nothing changes in zone_sessions
  → if image present → update ZoneSession[active_zone_id].image

new_recommendation:
  → ZoneSession[active_zone_id].zone_request UNCHANGED
  → rotate current_recommendation to recommendation_history
  → current_recommendation = None
  → supervisor generates fresh recommendation
```

---

## 8. UI and UX Decisions

### Zone Selection — Structured Event, Not Text Prompt

**Decision:** Zone selection uses a structured streaming event rendered
as interactive cards, not a text message asking "which zone first?"

**Why:** Text-based zone selection requires parsing the user's free-text
response for a zone name, which introduces ambiguity and parsing fragility.
A structured UI event produces an unambiguous `zone_selected` response.
This also looks and feels better — similar to how Claude Code presents
file selections or options.

**Implementation:** Supervisor emits `zone_selection` event type with
list of zone objects. Frontend renders as clickable cards. User clicks.
Frontend sends `zone_selected: {zone_id}` back as next message.
Route_node detects `clarification_needed == True` and bypasses extraction.

### Pending Zone Chips — Contextual, Not Persistent

**Decision:** After delivering a recommendation, pending zone names are
shown as clickable chips below the message. Not as a persistent sidebar.
Not repeated on every message.

**Why:** A persistent sidebar would make the UI feel like a project
management tool, not a conversation. Chips shown contextually at natural
breakpoints feel like a natural conversation hint. Showing them on every
message would be noise.

### Complete Context Reset — No Button

**Decision:** There is no "new conversation" or "reset" button in the chat.
Context reset happens via natural language ("forget all this").

**Why:** A reset button would look out of place in a chat interface and
would invite accidental taps. Users who want to start fresh will say so
naturally. Classification LLM detects this. The AI responds naturally
without making the reset feel like a system operation.

### Image Upload for Zone Without Image — Optional Prompt

**Decision:** When a zone without an image becomes active and intent
includes placement, the supervisor may ask for an image. This is not
mandatory. User can proceed with text-only description.

**Why:** Forcing image upload creates friction. Some users may not have
a photo available. Some may prefer to describe their space in text.
The system should degrade gracefully to text-only recommendations rather
than blocking progress.

---

## 9. Edge Cases and How They Are Handled

### E1 — User describes zones in Turn 1 but uploads image on Turn 3

```
Turn 1: "living room and office" (no images)
Turn 2: zone selection → living room selected
Turn 3: "here's my living room" + lr.jpg

Handling:
  Turn 3 image → Rule 2 → belongs to active zone (living room)
  ZoneSession["living_room"].image = lr.jpg
  classification: refinement
  Supervisor re-evaluates with image
```

### E2 — User says "now office" while office already has a recommendation

```
Current: office has recommendation from earlier
User: "go back to office"

Handling:
  classification: zone_transition, target=office
  ZoneSession["office"].status → active (reactivated)
  Supervisor: "Back to your office. Here's what we had:
    [recommendation]. Want to refine it or try something different?"
  User decides: refinement or new_recommendation
```

### E3 — User uploads 4 images + describes only 2 zones

```
Turn 1: img0 + img1 + img2 + img3 + "living room and office"

Handling:
  Extraction LLM links img0→living_room, img1→office
  img2 and img3 have no corresponding zones
  Extraction: linked_image_index=null for img2, img3
  These images are stored but not linked to any zone
  When user later describes new zones, supervisor may ask if
  these images belong to those zones
  OR images remain unlinked and user uploads fresh images for new zones
```

### E4 — Extraction LLM links image to wrong zone

```
Turn 1: lr.jpg + "living room and office"
Extraction: (incorrectly) links lr.jpg to office

Detection:
  When supervisor produces office recommendation using living room image,
  the recommendation will feel wrong to the user
  User says: "that's my living room not my office"

Handling:
  classification: refinement
  User's correction updates the zone linking
  ZoneSession["office"].image = None
  ZoneSession["living_room"].image = lr.jpg
  Supervisor re-evaluates
```

### E5 — User wants to remove one zone but keep others

```
"Forget the office, just focus on living room and bedroom"

Handling:
  classification: NOT new_context (not wiping everything)
  Treat as zone dismissal
  ZoneSession["office"].status = dismissed
  Supervisor acknowledges: "Got it, skipping the office."
  Pending zone chips no longer show office
  User continues with living room and bedroom
```

### E6 — User mentions a zone name in a non-transition context

```
Active zone = living room
User: "Do plants from the office do well in living rooms?"
(discussing plants, not transitioning to office)

Handling:
  Classification LLM has full context — current active zone, all zones
  "plants from the office" is a question about plants, not a zone switch
  Message tone and structure distinguish this from "now office"
  classification: continuation
  No zone transition triggered
  If ambiguous: supervisor can confirm — "Are you still working on your
    living room, or would you like to switch to the office?"
```

### E7 — User adds brand new zone mid-conversation

```
Active zone = living room
Turn 4: "actually I also have a balcony I forgot to mention"

Handling (V1):
  Extraction produces new ZoneRequest for balcony
  Merge node detects new zone_id not in any existing ZoneSession
  Creates new ZoneSession for balcony with status=unstarted
  Supervisor acknowledges: "Got it, I've noted your balcony.
    Finish with living room first, then we can do the balcony?"
  Balcony appears in pending zone chips after living room completes
  Current active zone (living room) continues uninterrupted
```

---

## 10. What Is Deliberately Out of Scope

These items were considered and deliberately excluded from V1.
Each has a reason.

### Out of Scope 1 — context_switch_back as separate mechanism

**What it was:** A special mechanism to restore prior extraction state
by turn number when user references something from much earlier in conversation.

**Why excluded:** ZoneSession persistence makes this unnecessary.
Every zone's state is always available regardless of turn number.
Zone navigation (zone_transition) covers all revisit scenarios.
The complexity of keying and restoring by turn number was eliminated
by simply never discarding zone state.

### Out of Scope 2 — Multi-zone simultaneous processing

**What it was:** Processing all zones at the same time in one turn.

**Why excluded:** Produces shallow recommendations. One zone at a time
produces focused, high-quality recommendations. This is a product quality
decision. Multi-zone parallel processing is V2 if user data shows demand.

### Out of Scope 3 — Automatic zone ordering by the system

**What it was:** System decides which zone to process first based on
image availability, zone complexity, etc.

**Why excluded:** User must maintain control over priority. The system
suggesting an order can feel presumptuous. User selection via zone cards
is fast and gives user agency.

### Out of Scope 4 — Image-to-zone re-linking after initial extraction

**What it was:** Allowing users to reassign which image belongs to which
zone via a UI interaction.

**Why excluded:** The two image rules (extraction LLM on Turn 1, active
zone post-Turn 1) make this unnecessary in the common case. Mis-linking
is corrected naturally via refinement when user notices wrong recommendations.
An explicit re-linking UI adds complexity for an edge case.

---

## 11. Decision Log — Why We Rejected Alternatives

### D1 — Why not one image per conversation?

**Rejected because:** Without an image for each zone, placement recommendations
are generic rather than specific. "Put a plant in the corner" vs "place this
plant on the empty shelf next to your sofa." Image is what makes placement
useful. Artificially limiting to one image would cripple the product's core
value proposition for multi-zone conversations.

### D2 — Why not require image upload on Turn 1 only?

**Rejected because:** Users naturally discover they want placement
recommendations mid-conversation. Users working on multiple zones cannot
upload all images at the start — they may not have them ready. Forcing
Turn 1 upload creates friction that reduces the product's usefulness.

### D3 — Why not use hash-based image change detection globally?

**Rejected because:** With multiple images across multiple zones, global
hash comparison is ambiguous — which image changed? Whose hash does it
compare against? Per-zone hash comparison (ZoneSession.image.hash)
is unambiguous and correctly scoped.

### D4 — Why not store extraction history keyed by turn number?

**Rejected because:** Turn number is an implementation detail that the
LLM should not reason about. When user says "go back to what we discussed
about the living room," they don't mean "restore turn 3's extraction."
ZoneSession keyed by zone_id is semantically meaningful and matches how
users think about their conversation.

### D5 — Why not a persistent zone sidebar in the UI?

**Rejected because:** Transforms a chat interface into a project management
tool. Changes the mental model of the product. Contextual zone chips after
recommendations achieve the same navigation goal without the UI complexity.

### D6 — Why not allow "forget the office" to trigger new_context?

**Rejected because:** new_context wipes everything. "Forget the office"
is clearly scoped to one zone. Treating it as new_context would wipe the
user's living room and bedroom work which they did not ask to discard.
Zone dismissal is the correct scoped response.

---

*FloraMind Supervisor Agent — Conversation Flow Design*
*Locked before implementation of supervisor nodes and graph*
