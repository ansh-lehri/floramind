# PRD-01 — Data Foundation

> **Sequence:** 1 of 8 · **Risk:** Low · **Scope:** Types + mock data only
> **Depends on:** Nothing · **Blocks:** All subsequent PRDs

## Why

Every subsequent UI change depends on the Plant type having safety/toxicity fields and messages having structured event types. This PRD extends the data layer without touching any UI — purely additive type changes and mock data updates. After this, the app compiles and runs identically to before (no visual changes), but all new fields are available.

## What Changes

### File: `client/src/lib/mock-data.ts`

**1. Extend the `Plant` interface:**

```typescript
export interface Plant {
  id: string;
  name: string;
  scientificName: string;
  description: string;
  careLevel: "Easy" | "Medium" | "Hard";
  lightRequirement: "Low" | "Medium" | "High";
  waterRequirement: "Low" | "Medium" | "High";
  price: string;
  image: string;
  position: { x: number; y: number };
  // NEW FIELDS — PRD-01
  toxicToPets: boolean;
  toxicToKids: boolean;
  petSafetySource: "verified" | "estimated";  // "verified" = ASPCA
  beginnerFriendly: boolean;
  humidity: "Low" | "Medium" | "High" | null;
  humiditySource: "verified" | "estimated";
  droughtTolerance: "Low" | "Medium" | "High" | null;
  droughtSource: "verified" | "estimated";
  temperatureRange: string | null;           // e.g. "18–30°C"
  temperatureSource: "verified" | "estimated";
  growthRate: "Slow" | "Medium" | "Fast" | null;
  growthRateSource: "verified" | "estimated";
  fertilizeFrequency: string | null;         // e.g. "Monthly"
  fertilizeSource: "verified" | "estimated";
  lightSource: "verified" | "estimated";
  waterSource: "verified" | "estimated";
  // Detail panel fields
  styleTags: string[];                       // e.g. ["Tropical", "Statement plant"]
  bestSpots: string[];                       // e.g. ["Floor", "Shelf"]
  minClearanceCm: number | null;
  messLevel: "Low" | "Medium" | "High" | null;
  pestRisk: "Low" | "Medium" | "High" | null;
  leafSize: string | null;                   // e.g. "Giant (>15in)"
  colors: string | null;                     // e.g. "Deep green"
  flowering: string | null;                  // e.g. "Rare indoors"
  floweringSource: "verified" | "estimated";
  fragrance: string | null;
  isEdible: boolean | null;
  edibleSource: "verified" | "estimated";
  commonInNurseries: "Rare" | "Common" | "Very common" | null;
  irritantSap: boolean;
  allergenRisk: "Low" | "Medium" | "High" | null;
}
```

**2. Update MOCK_PLANTS array** — add the new fields to all 4 mock plants. Example for Monstera:

```typescript
{
  id: "1",
  name: "Monstera Deliciosa",
  scientificName: "Monstera deliciosa",
  description: "The Swiss Cheese Plant is famous for its natural leaf holes. Perfect for adding a tropical feel to any room.",
  careLevel: "Medium",
  lightRequirement: "Medium",
  waterRequirement: "Medium",
  price: "$45",
  image: monsteraImg,
  position: { x: 20, y: 60 },
  // New fields
  toxicToPets: true,
  toxicToKids: false,
  petSafetySource: "verified",
  beginnerFriendly: true,
  humidity: "High",
  humiditySource: "estimated",
  droughtTolerance: "Medium",
  droughtSource: "estimated",
  temperatureRange: "18–30°C",
  temperatureSource: "verified",
  growthRate: "Fast",
  growthRateSource: "estimated",
  fertilizeFrequency: "Monthly",
  fertilizeSource: "estimated",
  lightSource: "verified",
  waterSource: "verified",
  styleTags: ["Tropical", "Statement plant", "Air purifying"],
  bestSpots: ["Floor", "Shelf"],
  minClearanceCm: 60,
  messLevel: "Medium",
  pestRisk: "Medium",
  leafSize: "Giant (>15in)",
  colors: "Deep green",
  flowering: "Rare indoors",
  floweringSource: "verified",
  fragrance: null,
  isEdible: true,
  edibleSource: "verified",
  commonInNurseries: "Very common",
  irritantSap: true,
  allergenRisk: "Medium",
}
```

Apply similar for Snake Plant (toxicToPets: true, easy care, low everything), Fiddle Leaf Fig (toxicToPets: true, hard care), Peace Lily (toxicToPets: true, toxicToKids: false).

**3. Extend the `Message` interface** — add structured event types:

```typescript
export interface Message {
  id: string;
  role: "system" | "user" | "assistant";
  content: string;
  type?: "text" | "image" | "recommendation" | "zone_selection" | "pending_zone_chips" | "clarification" | "follow_up";
  attachmentUrl?: string;
  recommendations?: Plant[];
  sessionId?: string;
  // NEW — PRD-01
  zones?: ZoneOption[];           // for zone_selection type
  pendingZones?: ZoneOption[];    // for pending_zone_chips type
  clarificationOptions?: ClarificationOption[];  // for clarification type
  followUpSuggestions?: string[]; // for follow_up type
}

export interface ZoneOption {
  zoneId: string;
  label: string;
  icon: string;       // emoji
  meta: string;       // e.g. "Bright light · from message"
  hasImage: boolean;
}

export interface ClarificationOption {
  id: string;
  icon: string;       // emoji
  label: string;
  value: string;      // what gets sent as message
}
```

**4. Update `INITIAL_CHAT_MESSAGES`** — fix the greeting to match our design:

```typescript
export const INITIAL_CHAT_MESSAGES: Message[] = [
  {
    id: "1",
    role: "system",
    content: "Hi! I'm Flora, your plant advisor. Share a photo of your space and I'll find plants that thrive in your light and space.",
    type: "text"
  },
];
```

### File: `server/routes.ts`

**5. Update MOCK_PLANTS in server** to include the new fields (same structure as client mock data). This ensures SSE `complete` events return the full plant shape.

### File: `client/src/pages/home.tsx`

**6. Update the `ExtendedMessage` interface** to include the new fields:

```typescript
interface ExtendedMessage extends Message {
  sessionId?: string;
  isStreaming?: boolean;
}
```

No other changes to home.tsx — the `Message` base type now carries everything.

## Verification

- [ ] `npm run check` passes with zero TypeScript errors
- [ ] App compiles and starts normally
- [ ] Existing UI looks and behaves identically (no visual changes)
- [ ] Chat messages still send, SSE streaming still works
- [ ] `console.log` of a mock plant shows all new fields populated
