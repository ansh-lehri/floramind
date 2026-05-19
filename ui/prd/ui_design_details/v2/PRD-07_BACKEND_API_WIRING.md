# PRD-07 — Backend API Wiring

> **Sequence:** 7 of 8 · **Risk:** Medium · **Scope:** home.tsx message flow + api-config alignment
> **Depends on:** PRD-01 through PRD-06 (all UI components ready)

## Why

The current codebase has a working API layer (`api.ts`) with conversation CRUD, file uploads, and WebSocket streaming — but `home.tsx` bypasses most of it and uses the Express demo SSE server directly. The real backend (FastAPI) serves streaming via the Redis PubSub event bridge at `ws/stream/{conversation_id}` (WebSocket) or a future SSE endpoint.

This PRD aligns the frontend message flow to work with the real backend while keeping the demo fallback intact for local development.

## Current Flow (Demo Mode)

```
User sends message
  → createNewSession() generates demo_${Date.now()} conversation ID
  → startSSEStreaming() connects to Express /api/stream/:id (mock simulation)
  → ensureConversation() calls FastAPI in background (non-blocking, fails silently)
  → Fallback timeout after 20s shows mock data
```

## Target Flow (Production Mode)

```
User sends message
  → ensureConversation() creates real conversation via FastAPI
  → If file attached: uploadsApi.upload(file) → get upload_id
  → conversationsApi.sendMessage(conversationId, content, attachments)
  → Response includes stream_url
  → Connect to stream_url for SSE/WebSocket events
  → Events flow through use-streaming-chat hook as before
  → Fallback timeout still exists but longer (60s for real agent processing)
```

## What Changes

### File: `client/src/lib/api-config.ts`

**1. Add environment variable for mode detection:**

```typescript
export const IS_DEMO_MODE = import.meta.env.VITE_DEMO_MODE === 'true' ||
  !import.meta.env.VITE_API_BASE_URL;
```

**2. Add SSE endpoint for the real backend** (when FastAPI adds SSE support alongside WebSocket):

```typescript
export const getBackendSSEUrl = (conversationId: string): string => {
  return `${API_BASE_URL}/api/v1/stream/${conversationId}/sse`;
};
```

### File: `client/src/pages/home.tsx`

**3. Refactor `createNewSession` to use the real API when available:**

```typescript
const createNewSession = async (imgSrc: string, messageContent: string, file?: File) => {
  const newSessionId = Date.now().toString();
  setError(null);
  responseReceivedRef.current = false;

  // Add user message immediately (optimistic)
  const userMsg: ExtendedMessage = { /* ... same as current ... */ };
  setMessages(prev => [...prev, userMsg]);
  setIsAnalyzing(true);

  // Create session
  const newSession: Session = { /* ... same as current ... */ };
  setSessions(prev => [...prev, newSession]);
  setActiveSessionId(newSessionId);

  // Add streaming placeholder
  setMessages(prev => [...prev, {
    id: `msg_${Date.now()}`,
    role: "system",
    content: "",
    type: "text",
    sessionId: newSessionId,
    isStreaming: true,
  }]);

  if (IS_DEMO_MODE) {
    // Demo: use Express mock SSE (existing behavior)
    const demoConversationId = `demo_${Date.now()}`;
    startSSEStreaming(demoConversationId);
    setFallbackTimeout(newSessionId, 20000);
  } else {
    // Production: use real backend
    try {
      const conversationId = await ensureConversation();

      // Upload image if provided
      let attachments: { upload_id: string }[] | undefined;
      if (file) {
        const uploadResult = await uploadsApi.upload(file);
        attachments = [{ upload_id: uploadResult.id }];

        // Update session with real upload URL
        setSessions(prev => prev.map(s =>
          s.id === newSessionId
            ? { ...s, conversationId, image: uploadResult.url || imgSrc }
            : s
        ));
      }

      // Send message to backend
      const result = await conversationsApi.sendMessage(
        conversationId,
        messageContent,
        attachments
      );

      // Connect to streaming endpoint
      // The backend returns a stream_url in the response
      startSSEStreaming(conversationId);
      setFallbackTimeout(newSessionId, 60000); // 60s for real agent

    } catch (e) {
      console.error("[API] Backend call failed:", e);
      if (isRateLimitError(e)) {
        setIsRateLimited(true);
        setError("Chat limit reached. Sign up for more.");
      } else {
        // Fall back to demo mode
        const demoConversationId = `demo_${Date.now()}`;
        startSSEStreaming(demoConversationId);
        setFallbackTimeout(newSessionId, 20000);
      }
    }
  }
};
```

**4. Extract `setFallbackTimeout` as a helper** (it's currently duplicated in createNewSession and handleSendMessage):

```typescript
const setFallbackTimeout = (sessionId: string, timeoutMs: number) => {
  if (fallbackTimeoutRef.current) {
    clearTimeout(fallbackTimeoutRef.current);
  }
  fallbackTimeoutRef.current = setTimeout(() => {
    if (!responseReceivedRef.current) {
      // Show mock response
      setSessions(prev => prev.map(s =>
        s.id === sessionId ? { ...s, recommendations: MOCK_PLANTS } : s
      ));
      setMessages(prev => {
        const filtered = prev.filter(m => !m.isStreaming);
        return [...filtered, {
          id: (Date.now() + 1).toString(),
          role: "system" as const,
          content: "I've analyzed your space! Here are my top recommendations.",
          type: "recommendation" as const,
          recommendations: MOCK_PLANTS,
          sessionId,
          followUpSuggestions: ["Only pet-safe options", "Something more colourful?", "Show placement preview"],
        }];
      });
      setIsAnalyzing(false);
    }
  }, timeoutMs);
};
```

**5. Apply the same pattern to `handleSendMessage`** (text-only messages).

### File: `client/src/hooks/use-streaming-chat.ts`

**6. Make the SSE URL source configurable:**

Currently hardcoded to `getSSEUrl()` (Express demo). Change to accept the URL as a parameter:

```typescript
const startStreaming = useCallback((conversationId: string, customUrl?: string) => {
  // ...
  const url = customUrl || getSSEUrl(conversationId);
  // ...
});
```

In production mode, home.tsx passes `getBackendSSEUrl(conversationId)`. In demo mode, it passes nothing (default to Express).

### File: `.env`

**7. Add configuration:**

```
VITE_API_BASE_URL=http://localhost:8000
VITE_DEMO_MODE=true
```

Set `VITE_DEMO_MODE=false` when the real backend is running.

## Critical Constraints

- Demo mode MUST remain fully functional — this is what runs when no backend is available
- The `IS_DEMO_MODE` check happens at the call site (home.tsx), not deep in the API layer
- File uploads in production mode must complete BEFORE sending the message (the backend needs the upload_id)
- The fallback timeout in production is 60s (real agent processing takes 40-60s as designed in the supervisor PRD)
- Rate limiting errors must surface to the user, not silently fall back to demo

## Verification

- [ ] With `VITE_DEMO_MODE=true`: app behaves exactly as before (Express SSE mock)
- [ ] With `VITE_DEMO_MODE=false` + real backend running: messages go through FastAPI
- [ ] File uploads send to FastAPI upload endpoint, return upload_id
- [ ] Stream connects to backend SSE/WS URL, events flow through
- [ ] Rate limit errors show user-facing message
- [ ] Backend failure gracefully falls back to demo mode
- [ ] Fallback timeout is 60s in production, 20s in demo
- [ ] `npm run check` passes
