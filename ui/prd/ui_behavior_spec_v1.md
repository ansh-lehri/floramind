# FloraMind UI Behavior Spec (Current Runtime)

## Purpose
This document defines the current UI behavior produced by the running `PlantGenie` app. It is intended as a baseline before layout or interaction updates.

Scope includes:
- Responsive layout behavior across mobile and desktop.
- User-visible state transitions for room upload, chat streaming, and recommendations.
- Synchronization rules between chat messages and the "My Space" recommendation panel.

Out of scope:
- Backend architecture details.
- API payload contract redesign.
- Visual redesign proposals.

---

## Product Surfaces

### 1) Global Shell
- Sticky top navigation (`Navbar`) with brand, links, and auth CTA.
- Mobile nav behavior differs from desktop:
  - Desktop (`md+`): inline nav links + sign-in button.
  - Mobile (`< md`): sign-in + hamburger toggle with dropdown links.

### 2) Main Experience (`/`)
- Primary two-surface experience:
  - **My Space / Visualizer panel** (image + recommendation cards).
  - **Flora Assistant chat panel** (message history + controls).
- Layout mode is responsive:
  - Desktop/tablet-wide: side-by-side split.
  - Mobile: tab-based switching between "My Space" and "Chat".

---

## Responsive Layout Rules

## Breakpoint Behavior

### Mobile (`< md`)
- A top tab bar appears beneath navbar:
  - Tab 1: `My Space`
  - Tab 2: `Chat`
- Only one primary surface is visible at a time.
- If assistant activity occurs while user is on `My Space`, a red notification dot appears on `Chat`.
- When `Chat` tab is active and an active session exists:
  - A mini room-preview strip appears above chat.
  - Tapping the strip switches back to `My Space`.
- Recommendation cards in `My Space` are shown only when:
  - Active session exists, and
  - Recommendations are available, and
  - User is on `My Space` tab.

### Desktop (`md+`)
- `My Space` panel is always visible in left column.
- Chat panel is always visible in right column.
- Recommendation cards are always rendered in left panel when available.
- No mobile tab bar or notification dot behavior.

---

## Primary User Flow

## Flow Overview
1. User uploads a room photo (chat attachment or dropzone), or chooses demo room.
2. Session becomes active, room image appears in main panel, user message is added in chat.
3. Assistant enters analyzing/streaming state:
   - Inline scanning overlay on room image.
   - Streaming indicator bubble in chat.
4. Assistant response finalizes:
   - Placeholder message becomes final assistant message.
   - Message may convert to recommendation type.
5. Recommendations appear in:
   - Chat recommendation summary card.
   - Main panel recommendation card rail.

---

## State Model (UI-Centric)

## Session State
- `NoActiveSession`
  - Empty state UI in My Space.
  - Prompt to upload photo or use demo room.
- `ActiveSession_NoRecommendations`
  - Room image visible.
  - Optional analyzing/streaming overlays.
- `ActiveSession_WithRecommendations`
  - Room image + recommendation rail in main panel.
  - Related recommendation summary in chat.

## Assistant Stream State
- `Idle`
  - No streaming indicators shown.
- `Thinking`
  - Chat bubble shows thinking text + bouncing dots.
  - Room overlay shows scan line icon + status text.
- `Streaming`
  - Chat bubble streams token text with cursor.
  - Room overlay remains active.
- `Complete`
  - Placeholder message is replaced with final content.
  - If recommendations exist (or fallback applies), message type becomes recommendation.
- `Error/Fallback`
  - Error banner may appear.
  - Fallback recommendation/text message can be injected after timeout or stream error.

---

## Component Behavior Spec

## Navbar
- Sticky and translucent with border.
- Brand always visible.
- Desktop:
  - `Gallery`, `Care Guide`, `About`, `Sign In`.
- Mobile:
  - `Sign In` pill + hamburger.
  - Dropdown opens/closes with menu state.

## My Space Panel

### Empty State
- Centered upload affordance icon.
- Headline + helper text.
- `Use Demo Room` action available.
- Supports drag-over visual state when file is dragged onto dropzone.

### Active Image View
- Active room image is rendered in a contained frame.
- `Close View` button clears active session selection (returns to non-active state).
- During analysis:
  - Soft darkened overlay + blur.
  - Scanning status pill with icon and dynamic text.
- Not analyzing:
  - Light-condition chips are shown on image (demo annotation behavior).

### Recommendation Rail
- Appears when active session has recommendations.
- Header includes title + match count badge.
- Horizontally scrollable card row (`snap-x`) with fixed card widths per breakpoint.
- Mobile rail appears only in My Space mode; desktop rail always present.

## Plant Card
- Visual hierarchy:
  - Plant image + care-level badge.
  - Name + scientific name.
  - Light and water chips.
  - Short description (clamped text).
  - Price + CTA (`Save Plant`).
- Motion:
  - Entrance animation staggered by index.
  - Hover image scale and elevated shadow.

## Chat Interface

### Chat Header
- `Flora Assistant` title and role subtitle.

### Message Types
- **System text bubble**
  - Left aligned, bordered white card style.
- **User text bubble**
  - Right aligned, filled primary color.
- **Image attachment message**
  - Clickable thumbnail tied to a session.
  - Active session image has highlighted border and "Active" chip.
  - Inactive image shows hover affordance to jump to that analysis.
- **Recommendation summary message**
  - Shows top thumbnails, overflow count, full list of names, and compact metadata.
  - Clicking summary switches active session.
  - Active summary has stronger visual emphasis and status dot.

### Streaming Indicator Message
- Rendered while analyzing or stream is active.
- Three display modes:
  - `thinking`: text + animated dots.
  - `streaming`: token text + blinking cursor.
  - fallback analyzing state: default "Analyzing room dynamics..." + dots.

### Composer Area
- Optional tip row (hidden on very small widths).
- Optional pending image preview with remove affordance.
- Controls:
  - Preferences/filter popover with grouped checkbox options.
  - File attach button.
  - Text input.
  - Send button.
- Message send gate:
  - Send disabled if no text, no pending image, and no selected preferences.
  - `Enter` triggers send.

---

## Cross-Surface Synchronization Rules

## Session Linking
- Chat image messages and recommendation summaries carry session identity.
- Clicking either should activate corresponding room session in My Space panel.

## Recommendation Consistency
- On stream completion, recommendation payload is written to:
  - Last assistant recommendation message.
  - Active session recommendation list.
- If no recommendations are returned, fallback recommendations may be used.
- Main panel and chat summary should represent the same active session data source.

## Mobile Notification Rule
- If analyzing/streaming occurs while user is not on `Chat` tab, show `hasNewMessage` dot on chat tab.
- Opening `Chat` clears the dot.

---

## Error and Fallback UX

## Error Banner
- A dismissible top banner appears for surfaced errors.
- Banner includes icon, message text, and close action.

## Timeout / Stream Failure Fallback
- If no response resolves within timeout window, placeholder streaming message is replaced by fallback assistant content.
- Fallback can be:
  - Recommendation response with mock plants.
  - Text response from predefined set (text-only follow-up scenario).

---

## Content and Copy Behavior

Current key copy strings include:
- Hero: `Your Green Space`
- Hero support copy: `Share a photo of your space — Flora will find the right plants for it.`
- Empty state: `Find Your Plants`
- Recommendation section title: `Plants for This Space`
- Chat recommendation label: `Your Plant Matches`

Copy should remain behavior-consistent with state transitions:
- Upload/attach -> analyze language.
- Completion -> recommendation summary language.
- Active session -> "View all in My Space"/active indicators.

---

## Interaction and Motion Baseline

Current animation patterns:
- Message entrance (`opacity + y`).
- Streaming indicators (pulse/bounce).
- Recommendation panel slide-in (`y` + `opacity`).
- Active state pulses (status dots/chips).

Baseline principle:
- Motion communicates analysis state and active context, not decorative-only movement.

---

## Accessibility and Usability Notes (Current)

- Buttons and tab toggles are explicit clickable targets with icon + label in primary areas.
- Color is used for emphasis and status, but many states also include textual labels (`Active`, section headers).
- Chat and recommendation interactions are discoverable through visual affordances (`View in My Space`, arrows, hover overlays).

Known gaps worth preserving in backlog:
- Mobile keyboard overlap behavior for chat composer is not explicitly documented.
- Reduced motion preferences are not explicitly handled in animation declarations.
- Navbar links are placeholder anchors and may not map to routes yet.

---

## Breakpoint Validation Matrix

Validate at minimum:
- `390x844` (small phone)
- `430x932` (large phone)
- `820x1180` (tablet portrait)
- `1024x1366` (tablet/desktop crossover)

For each size, verify:
- Correct shell/nav mode.
- Correct surface visibility (tabs vs split).
- Session activation and recommendation synchronization.
- Streaming indicator visibility in both chat and room panel.
- Horizontal recommendation card usability.

---

## Future Change Guardrails

Before any layout change:
- Preserve session-linked behavior between chat artifacts and My Space panel.
- Preserve analysis-to-completion state transitions and fallback handling visibility.
- Preserve mobile clarity: users must always have a clear path between chat and room context.
- If visual hierarchy changes, keep recommendation info discoverable in both surfaces.

This spec should be updated whenever behavior changes, not just styling.
