import { useState, useCallback, useRef, useEffect } from "react";
import { getSSEUrl } from "@/lib/api-config";
import type { Plant } from "@/lib/mock-data";
import { parseFloramindTokenChunk, FloramindEvent } from "@/hooks/floramind-event-parser";

export type StreamingPhase = "idle" | "thinking" | "streaming" | "complete" | "error";

interface StreamingState {
  phase: StreamingPhase;
  thinkingContent: string;
  accumulatedTokens: string;
  finalContent: string;
  recommendations: Plant[];
  error: string | null;
  messageId: string | null;
  floramindEvent: FloramindEvent | null;
}


const initialState: StreamingState = {
  phase: "idle",
  thinkingContent: "",
  accumulatedTokens: "",
  finalContent: "",
  recommendations: [],
  error: null,
  messageId: null,
  floramindEvent: null,
};

export function useStreamingChat() {
  const [state, setState] = useState<StreamingState>(initialState);

  const eventSourceRef = useRef<EventSource | null>(null);
  const tokensRef = useRef<string>("");
  const updateIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const floramindEventRef = useRef<FloramindEvent | null>(null);

  const tagBufferRef = useRef<string>("");
  const isBufferingTagRef = useRef<boolean>(false);

  const startStreaming = useCallback((conversationId: string, customUrl?: string) => {
    // Reset state
    tokensRef.current = "";
    tagBufferRef.current = "";
    isBufferingTagRef.current = false;
    floramindEventRef.current = null;
    setState(initialState);

    // Close existing connection
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }

    // Clear existing interval
    if (updateIntervalRef.current) {
      clearInterval(updateIntervalRef.current);
      updateIntervalRef.current = null;
    }

    // Batch token updates (100ms) to reduce re-renders
    updateIntervalRef.current = setInterval(() => {
      setState((prev) => {
        if (prev.accumulatedTokens !== tokensRef.current) {
          return { ...prev, accumulatedTokens: tokensRef.current };
        }
        return prev;
      });
    }, 100);

    const url = customUrl || getSSEUrl(conversationId);
    console.log("[SSE] Connecting to:", url);
    const es = new EventSource(url);
    eventSourceRef.current = es;

    es.onopen = () => {
      console.log("[SSE] Connection opened");
    };

    // Handle thinking events
    es.addEventListener("thinking", (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data);
        console.log("[SSE] Thinking event:", data.content);
        setState((prev) => ({
          ...prev,
          phase: "thinking",
          thinkingContent: data.content || "",
          messageId: data.message_id || null,
        }));
      } catch (err) {
        console.error("Failed to parse thinking event:", err);
      }
    });

    // Handle token events
    es.addEventListener("token", (e: MessageEvent) => {
      try {
        const data = JSON.parse(e.data);
        if (data.content) {
          const parsed = parseFloramindTokenChunk(
            {
              visibleText: tokensRef.current,
              tagBuffer: tagBufferRef.current,
              isBufferingTag: isBufferingTagRef.current,
              floramindEvent: floramindEventRef.current,
            },
            data.content
          );
          tokensRef.current = parsed.visibleText;
          tagBufferRef.current = parsed.tagBuffer;
          isBufferingTagRef.current = parsed.isBufferingTag;
          if (parsed.floramindEvent) {
            floramindEventRef.current = parsed.floramindEvent;
            setState((prev) => ({ ...prev, floramindEvent: parsed.floramindEvent }));
          }
        }
        // Update phase to streaming if not already
        setState((prev) => {
          if (prev.phase !== "streaming") {
            console.log("[SSE] Switching to streaming phase");
            return { ...prev, phase: "streaming" };
          }
          return prev;
        });
      } catch (err) {
        console.error("Failed to parse token event:", err);
      }
    });

    // Handle complete events
    es.addEventListener("complete", (e: MessageEvent) => {
      console.log("[SSE] Complete event received");
      // Clear the update interval
      if (updateIntervalRef.current) {
        clearInterval(updateIntervalRef.current);
        updateIntervalRef.current = null;
      }

      try {
        const data = JSON.parse(e.data);
        setState((prev) => ({
          ...prev,
          phase: "complete",
          finalContent: data.content || tokensRef.current,
          accumulatedTokens: data.content || tokensRef.current,
          recommendations: data.recommendations || [],
          floramindEvent: floramindEventRef.current,
        }));
      } catch (err) {
        console.error("Failed to parse complete event:", err);
        // Still mark as complete with accumulated tokens
        setState((prev) => ({
          ...prev,
          phase: "complete",
          finalContent: tokensRef.current,
          accumulatedTokens: tokensRef.current,
          floramindEvent: floramindEventRef.current,
        }));
      }

      es.close();
      eventSourceRef.current = null;
    });

    // Handle error events from server
    es.addEventListener("error", (e: MessageEvent) => {
      // Clear the update interval
      if (updateIntervalRef.current) {
        clearInterval(updateIntervalRef.current);
        updateIntervalRef.current = null;
      }

      let errorMessage = "An error occurred";
      try {
        if (e.data) {
          const data = JSON.parse(e.data);
          errorMessage = data.message || errorMessage;
        }
      } catch {
        // Use default error message
      }

      setState((prev) => ({
        ...prev,
        phase: "error",
        error: errorMessage,
      }));

      es.close();
      eventSourceRef.current = null;
    });

    // Handle connection errors
    es.onerror = () => {
      // EventSource auto-reconnects on CONNECTING state
      // Only handle as error if connection is CLOSED
      if (es.readyState === EventSource.CLOSED) {
        // Clear the update interval
        if (updateIntervalRef.current) {
          clearInterval(updateIntervalRef.current);
          updateIntervalRef.current = null;
        }

        setState((prev) => ({
          ...prev,
          phase: "error",
          error: "Connection lost",
        }));

        eventSourceRef.current = null;
      }
    };
  }, []);

  const stopStreaming = useCallback(() => {
    // Clear the update interval
    if (updateIntervalRef.current) {
      clearInterval(updateIntervalRef.current);
      updateIntervalRef.current = null;
    }

    // Close EventSource
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }

    // Reset to idle
    setState((prev) => ({ ...prev, phase: "idle" }));
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (updateIntervalRef.current) {
        clearInterval(updateIntervalRef.current);
      }
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
      }
    };
  }, []);

  return {
    startStreaming,
    stopStreaming,
    phase: state.phase,
    thinkingContent: state.thinkingContent,
    accumulatedTokens: state.accumulatedTokens,
    finalContent: state.finalContent,
    recommendations: state.recommendations,
    error: state.error,
    messageId: state.messageId,
    floramindEvent: state.floramindEvent,
    isStreaming: state.phase === "thinking" || state.phase === "streaming",
  };
}
