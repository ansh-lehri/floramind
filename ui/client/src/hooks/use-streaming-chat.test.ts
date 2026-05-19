import test from "node:test";
import assert from "node:assert/strict";
import { parseFloramindTokenChunk, FloramindParserState } from "./floramind-event-parser";

test("parseFloramindTokenChunk keeps visible text and extracts event JSON", () => {
  let state: FloramindParserState = {
    visibleText: "",
    isBufferingTag: false,
    tagBuffer: "",
    floramindEvent: null,
  };

  state = parseFloramindTokenChunk(state, "I can see two spaces. ");
  state = parseFloramindTokenChunk(state, "<floramind_event>{\"type\":\"zone_selection\",");
  state = parseFloramindTokenChunk(state, "\"zones\":[{\"zoneId\":\"living_room_1\",\"label\":\"Living Room\",\"icon\":\"🛋\",\"meta\":\"Bright\",\"hasImage\":false}]}</floramind_event>");

  assert.equal(state.visibleText, "I can see two spaces. ");
  assert.equal(state.isBufferingTag, false);
  assert.equal(state.tagBuffer, "");
  assert.equal(state.floramindEvent?.type, "zone_selection");
  assert.equal(state.floramindEvent?.zones?.[0]?.zoneId, "living_room_1");
});

test("parseFloramindTokenChunk handles plain streaming text", () => {
  const state = parseFloramindTokenChunk(
    { visibleText: "Hello ", isBufferingTag: false, tagBuffer: "", floramindEvent: null },
    "world"
  );

  assert.equal(state.visibleText, "Hello world");
  assert.equal(state.floramindEvent, null);
});
