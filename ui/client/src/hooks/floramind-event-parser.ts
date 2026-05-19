import type { ClarificationOption, ZoneOption } from "@/lib/mock-data";

export interface FloramindEvent {
  type: string;
  zones?: ZoneOption[];
  pendingZones?: ZoneOption[];
  clarificationOptions?: ClarificationOption[];
  followUpSuggestions?: string[];
}

export interface FloramindParserState {
  visibleText: string;
  isBufferingTag: boolean;
  tagBuffer: string;
  floramindEvent: FloramindEvent | null;
}

export function parseFloramindTokenChunk(
  parserState: FloramindParserState,
  chunk: string
): FloramindParserState {
  let visibleText = parserState.visibleText;
  let tagBuffer = parserState.tagBuffer;
  let isBufferingTag = parserState.isBufferingTag;
  let floramindEvent = parserState.floramindEvent;
  let pending = chunk;

  while (pending.length > 0) {
    if (isBufferingTag) {
      const closeIdx = pending.indexOf("</floramind_event>");
      if (closeIdx >= 0) {
        tagBuffer += pending.slice(0, closeIdx);
        try {
          floramindEvent = JSON.parse(tagBuffer.trim()) as FloramindEvent;
        } catch {
          floramindEvent = null;
        }
        pending = pending.slice(closeIdx + "</floramind_event>".length);
        tagBuffer = "";
        isBufferingTag = false;
      } else {
        tagBuffer += pending;
        pending = "";
      }
      continue;
    }

    const openIdx = pending.indexOf("<floramind_event>");
    if (openIdx >= 0) {
      visibleText += pending.slice(0, openIdx);
      pending = pending.slice(openIdx + "<floramind_event>".length);
      isBufferingTag = true;
    } else {
      visibleText += pending;
      pending = "";
    }
  }

  return { visibleText, isBufferingTag, tagBuffer, floramindEvent };
}
