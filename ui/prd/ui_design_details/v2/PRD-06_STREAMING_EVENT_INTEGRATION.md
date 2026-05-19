# PRD-06 — Streaming Event Integration

> **Sequence:** 6 of 8 · **Risk:** High · **Scope:** SSE handler + streaming hook updates
> **Depends on:** PRD-01 (types), PRD-05 (chat element components exist)

## Why

The intelligence layer emits structured events (`zone_selection`, `pending_zone_chips`) embedded inside the supervisor's text response using `<floramind_event>` tags. The frontend streaming layer needs to detect these tags during token streaming, extract the JSON, render the appropriate UI component, and strip the raw JSON from the displayed text.

This is the integration layer that connects the backend's intelligence to the frontend's structured UI.

## How FloramindEvents Work

The supervisor LLM returns text like:

```
I can see two different spaces — which would you like to start with?
<floramind_event>
{"type": "zone_selection", "zones": [
  {"zoneId": "living_room_1", "label": "Living Room", "icon": "🛋", "meta": "Bright light", "hasImage": true},
  {"zoneId": "office_1", "label": "Office", "icon": "💼", "meta": "Low light", "hasImage": false}
]}
</floramind_event>
```

The frontend must:
1. Stream the text tokens normally up to the `<floramind_event>` tag
2. Buffer everything between the opening and closing tags
3. Parse the JSON once the closing tag arrives
4. Set the message type and structured data accordingly
5. Display the clean text (without the event tags) + the structured UI component

## What Changes

### File: `client/src/hooks/use-streaming-chat.ts`

**1. Add a `floramindEvent` field to `StreamingState`:**

```typescript
interface FloramindEvent {
  type: string;
  zones?: ZoneOption[];
  pendingZones?: ZoneOption[];
  clarificationOptions?: ClarificationOption[];
  followUpSuggestions?: string[];
}

interface StreamingState {
  // ... existing fields ...
  floramindEvent: FloramindEvent | null;  // NEW
}
```

**2. Add event tag parsing to token accumulation.**

In the `token` event handler, instead of blindly appending to `tokensRef.current`, add a parser:

```typescript
// State for tag parsing
const tagBufferRef = useRef<string>("");
const isBufferingTagRef = useRef<boolean>(false);

// In the token handler:
es.addEventListener("token", (e: MessageEvent) => {
  try {
    const data = JSON.parse(e.data);
    const content = data.content || "";

    // Check if we're entering a floramind_event tag
    const combined = tokensRef.current + content;

    if (isBufferingTagRef.current) {
      // We're inside a tag — buffer everything
      tagBufferRef.current += content;

      // Check if closing tag has arrived
      if (tagBufferRef.current.includes("</floramind_event>")) {
        // Extract JSON between tags
        const jsonStr = tagBufferRef.current
          .replace(/<\/?floramind_event>/g, "")
          .trim();

        try {
          const event = JSON.parse(jsonStr) as FloramindEvent;
          setState((prev) => ({
            ...prev,
            floramindEvent: event,
          }));
        } catch (parseErr) {
          console.error("Failed to parse floramind_event:", parseErr);
        }

        // Reset buffering state
        isBufferingTagRef.current = false;
        tagBufferRef.current = "";
      }
    } else if (combined.includes("<floramind_event>")) {
      // We just hit the opening tag
      isBufferingTagRef.current = true;

      // Split: keep the text before the tag in tokens, start buffering
      const beforeTag = combined.split("<floramind_event>")[0];
      tokensRef.current = beforeTag;
      tagBufferRef.current = combined.split("<floramind_event>").slice(1).join("");
    } else {
      // Normal token — just append
      tokensRef.current += content;
    }

    // Update phase
    setState((prev) => {
      if (prev.phase !== "streaming") {
        return { ...prev, phase: "streaming" };
      }
      return prev;
    });
  } catch (err) {
    console.error("Failed to parse token event:", err);
  }
});
```

**3. Include `floramindEvent` in the `complete` handler** so it's available when the message is finalized.

**4. Return `floramindEvent` from the hook:**

```typescript
return {
  // ... existing returns ...
  floramindEvent: state.floramindEvent,  // NEW
};
```

### File: `client/src/pages/home.tsx`

**5. Destructure `floramindEvent` from the streaming hook:**

```typescript
const {
  // ... existing ...
  floramindEvent,
} = useStreamingChat();
```

**6. In the SSE streaming completion effect** (the `useEffect` that fires when `streamingPhase === "complete"`), map the `floramindEvent` to the finalized message:

```typescript
// When finalizing the assistant message:
if (floramindEvent) {
  const eventType = floramindEvent.type;

  if (eventType === "zone_selection") {
    updated[lastIdx] = {
      ...updated[lastIdx],
      content: sseFinalContent,
      isStreaming: false,
      type: "zone_selection",
      zones: floramindEvent.zones,
    };
  } else if (eventType === "pending_zone_chips") {
    // Pending chips attach to a recommendation message
    updated[lastIdx] = {
      ...updated[lastIdx],
      content: sseFinalContent,
      isStreaming: false,
      type: sseRecommendations.length > 0 ? "recommendation" : "text",
      recommendations: sseRecommendations.length > 0 ? sseRecommendations : undefined,
      pendingZones: floramindEvent.zones,
    };
  } else if (eventType === "clarification") {
    updated[lastIdx] = {
      ...updated[lastIdx],
      content: sseFinalContent,
      isStreaming: false,
      type: "clarification",
      clarificationOptions: floramindEvent.clarificationOptions,
    };
  } else if (eventType === "follow_up") {
    updated[lastIdx] = {
      ...updated[lastIdx],
      content: sseFinalContent,
      isStreaming: false,
      type: sseRecommendations.length > 0 ? "recommendation" : "text",
      recommendations: sseRecommendations.length > 0 ? sseRecommendations : undefined,
      followUpSuggestions: floramindEvent.followUpSuggestions,
    };
  }
}
```

### File: `server/routes.ts`

**7. Add a demo simulation for zone_selection** so we can test the full flow without the real backend.

Add a new SSE simulation function that can be triggered (e.g., when the user message contains "multiple zones" or "living room and office"):

```typescript
async function simulateZoneSelection(
  sendEvent: (type: string, data: object) => void,
  onComplete: () => void
) {
  await delay(500);
  sendEvent("thinking", { content: "🔍 Analyzing your message..." });
  await delay(3000);

  const response = `I can see two different spaces — which would you like to start with?
<floramind_event>
{"type": "zone_selection", "zones": [
  {"zoneId": "living_room_1", "label": "Living Room", "icon": "🛋", "meta": "Bright light · from message", "hasImage": false},
  {"zoneId": "office_1", "label": "Office", "icon": "💼", "meta": "Low light · from message", "hasImage": false}
]}
</floramind_event>`;

  const words = response.split(" ");
  for (const word of words) {
    sendEvent("token", { content: word + " " });
    await delay(50);
  }

  await delay(300);
  sendEvent("complete", {
    content: "I can see two different spaces — which would you like to start with?",
    recommendations: []
  });
  onComplete();
}
```

## Edge Cases

- **Partial tag across tokens:** The `<floramind_event>` tag will likely arrive split across multiple token events. The buffer approach handles this — once we detect `<floramind_event` starting to appear in the accumulated text, we switch to buffering mode.
- **No closing tag (error):** If streaming completes without a closing tag, discard the buffer and treat accumulated text as normal content.
- **Multiple events in one response:** Not expected in V1. The supervisor emits at most one structured event per response. If this changes in V2, the parser can be extended.

## Verification

- [ ] Normal text messages stream and render as before (no regression)
- [ ] A response containing `<floramind_event>` renders the clean text + structured UI
- [ ] The `<floramind_event>` JSON is never shown to the user as raw text
- [ ] Zone selection cards appear when the event type is `zone_selection`
- [ ] Clicking a zone card sends `zone_selected:{id}` as the next message
- [ ] The demo simulation works end-to-end when triggered
- [ ] Partial token splits across the tag boundary don't break parsing
- [ ] `npm run check` passes
