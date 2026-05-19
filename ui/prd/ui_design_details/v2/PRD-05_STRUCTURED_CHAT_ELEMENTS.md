# PRD-05 — Structured Chat Elements

> **Sequence:** 5 of 8 · **Risk:** Medium · **Scope:** 4 new sub-components inside ChatInterface
> **Depends on:** PRD-01 (message types + ZoneOption/ClarificationOption types)

## Why

The FloraMind conversation flow has four structured UI elements that appear in chat besides plain text and recommendation cards. These are all rendered inside the message loop in ChatInterface, triggered by message `type`:

1. **Zone selection cards** — when multiple zones detected, user must choose one
2. **Pending zone chips** — after delivering recommendation, prompts for next zone
3. **Clarification quick replies** — structured answer options for Flora's questions
4. **Follow-up suggestion pills** — contextual refinement suggestions after recommendations

All four are additive — they render below the message bubble, similar to how the recommendation card already renders below the text bubble.

## What Changes

### New File: `client/src/components/chat/ZoneSelectionCards.tsx`

Renders clickable zone cards when `message.type === "zone_selection"`.

```tsx
interface ZoneSelectionCardsProps {
  zones: ZoneOption[];
  onSelect: (zoneId: string) => void;
}

export function ZoneSelectionCards({ zones, onSelect }: ZoneSelectionCardsProps) {
  return (
    <div className="flex flex-col gap-2 mt-2">
      {zones.map((zone) => (
        <button
          key={zone.zoneId}
          onClick={() => onSelect(zone.zoneId)}
          className="flex items-center justify-between p-3 rounded-xl border border-border bg-card shadow-sm hover:border-primary/40 hover:bg-card/80 transition-all text-left group"
        >
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-secondary flex items-center justify-center text-base">
              {zone.icon}
            </div>
            <div>
              <div className="text-sm font-semibold">{zone.label}</div>
              <div className="text-[10px] text-muted-foreground">{zone.meta}</div>
            </div>
          </div>
          <span className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-primary text-primary-foreground opacity-80 group-hover:opacity-100 transition-opacity">
            Start
          </span>
        </button>
      ))}
    </div>
  );
}
```

**Behavior on click:** calls `onSelect(zoneId)` which the parent (ChatInterface) propagates up to home.tsx as a message send: `zone_selected:{zoneId}`. This matches the backend contract from our conversation flow design.

### New File: `client/src/components/chat/PendingZoneChips.tsx`

Renders tappable zone chips when `message.type === "pending_zone_chips"`.

```tsx
interface PendingZoneChipsProps {
  zones: ZoneOption[];
  onSelect: (zoneId: string) => void;
}

export function PendingZoneChips({ zones, onSelect }: PendingZoneChipsProps) {
  return (
    <div className="flex gap-2 flex-wrap mt-2">
      {zones.map((zone) => (
        <button
          key={zone.zoneId}
          onClick={() => onSelect(zone.zoneId)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-border bg-card text-xs font-medium text-muted-foreground hover:border-primary/40 hover:text-foreground shadow-sm transition-all"
        >
          <span>{zone.icon}</span>
          {zone.label}
        </button>
      ))}
    </div>
  );
}
```

Lighter than zone cards — these are just tappable pills. Same click behavior as zone selection.

### New File: `client/src/components/chat/ClarificationButtons.tsx`

Renders structured answer buttons when `message.type === "clarification"`.

```tsx
interface ClarificationButtonsProps {
  options: ClarificationOption[];
  onSelect: (value: string) => void;
}

export function ClarificationButtons({ options, onSelect }: ClarificationButtonsProps) {
  return (
    <div className="flex flex-col gap-1.5 mt-2">
      {options.map((opt) => (
        <button
          key={opt.id}
          onClick={() => onSelect(opt.value)}
          className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl border border-border bg-card text-xs text-foreground hover:border-primary/40 hover:bg-card/80 shadow-sm transition-all text-left"
        >
          <span className="text-sm">{opt.icon}</span>
          {opt.label}
        </button>
      ))}
    </div>
  );
}
```

**Important distinction from zone cards:** Clarification buttons are optional shortcuts — user can always type a free-text answer instead. Zone cards are mandatory selections. The UI reflects this: zone cards have a prominent "Start" button; clarification buttons are more subtle.

### New File: `client/src/components/chat/FollowUpPills.tsx`

Renders contextual suggestion pills when `message.type === "follow_up"` OR when a recommendation message has `followUpSuggestions`.

```tsx
interface FollowUpPillsProps {
  suggestions: string[];
  onSelect: (suggestion: string) => void;
}

export function FollowUpPills({ suggestions, onSelect }: FollowUpPillsProps) {
  return (
    <div className="flex gap-1.5 flex-wrap mt-2">
      {suggestions.map((suggestion, i) => (
        <button
          key={i}
          onClick={() => onSelect(suggestion)}
          className="px-3 py-1.5 rounded-full border border-border bg-card text-[11px] text-muted-foreground hover:border-primary/40 hover:text-foreground shadow-sm transition-all"
        >
          {suggestion}
        </button>
      ))}
    </div>
  );
}
```

### File: `client/src/components/chat/ChatInterface.tsx`

**5. Import the new components** and render them in the message loop.

Inside the `messages.map()` render, after the existing recommendation card block, add:

```tsx
{/* Zone selection cards */}
{msg.type === "zone_selection" && msg.zones && (
  <ZoneSelectionCards
    zones={msg.zones}
    onSelect={(zoneId) => onSendMessage(`zone_selected:${zoneId}`)}
  />
)}

{/* Pending zone chips */}
{msg.type === "pending_zone_chips" && msg.pendingZones && (
  <PendingZoneChips
    zones={msg.pendingZones}
    onSelect={(zoneId) => onSendMessage(`zone_selected:${zoneId}`)}
  />
)}

{/* Clarification quick replies */}
{msg.type === "clarification" && msg.clarificationOptions && (
  <ClarificationButtons
    options={msg.clarificationOptions}
    onSelect={(value) => onSendMessage(value)}
  />
)}

{/* Follow-up suggestion pills — can appear on recommendation messages too */}
{msg.followUpSuggestions && msg.followUpSuggestions.length > 0 && (
  <FollowUpPills
    suggestions={msg.followUpSuggestions}
    onSelect={(suggestion) => onSendMessage(suggestion)}
  />
)}
```

All `onSelect` handlers route through the existing `onSendMessage` callback — the parent (home.tsx) handles sending to the backend. No new props needed on ChatInterface.

**6. Add follow-up suggestions to mock recommendation responses.**

In `home.tsx`, wherever mock recommendation messages are created (the fallback timeout handlers), add `followUpSuggestions` to the message:

```typescript
followUpSuggestions: [
  "Only pet-safe options",
  "Something more colourful?",
  "Show placement preview",
  "Replace one plant",
]
```

This ensures follow-up pills render in the demo even without the real backend.

## Verification

- [ ] Zone selection cards render when a message has `type: "zone_selection"` with zones array
- [ ] Clicking a zone card sends `zone_selected:{zoneId}` as a chat message
- [ ] Pending zone chips render below recommendation delivery messages
- [ ] Clicking a chip sends `zone_selected:{zoneId}` as a chat message
- [ ] Clarification buttons render for `type: "clarification"` messages
- [ ] Clicking a button sends the option's value as a chat message
- [ ] Follow-up pills render after recommendation messages
- [ ] Clicking a pill sends the suggestion text as a chat message
- [ ] All components look correct in light, dark, and warm themes
- [ ] All components render well on mobile (no overflow, proper wrapping)
- [ ] `npm run check` passes

## How to Test Without Backend

Add a test message to `INITIAL_CHAT_MESSAGES` temporarily:

```typescript
{
  id: "test-zones",
  role: "system",
  content: "I can see two spaces — which would you like to start with?",
  type: "zone_selection",
  zones: [
    { zoneId: "living_room_1", label: "Living Room", icon: "🛋", meta: "Bright light · from message", hasImage: false },
    { zoneId: "office_1", label: "Office", icon: "💼", meta: "Low light · from message", hasImage: false },
  ]
}
```

Remove after verification.
