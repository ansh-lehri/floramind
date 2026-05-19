# PRD-03 — Plant Card Safety Tags + Reco Card Safety

> **Sequence:** 3 of 8 · **Risk:** Low · **Scope:** 2 component updates
> **Depends on:** PRD-01 (Plant type has toxicity fields)

## Why

Our locked design decision: toxicity/safety info must be visible on every plant card BEFORE the user falls in love with the plant. A user with a cat needs to see "⚠ Toxic to pets" at the card level, not buried in a detail panel. The recommendation summary card in chat also needs inline safety indicators per plant.

## What Changes

### File: `client/src/components/plants/PlantCard.tsx`

**1. Add safety tags row** between the light/water tags and the description.

Current order: Care badge → Image → Name → Sci name → Light/Water tags → Description → Price + Save Plant

New order: Care badge → Image → Name → Sci name → Light/Water tags → **Safety tags** → Description → Price + Save Plant

```tsx
{/* Safety tags — NEW */}
<div className="flex gap-1 flex-wrap mb-1.5">
  {plant.toxicToPets && (
    <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-red-50 text-red-700 border border-red-100 rounded-full px-1.5 py-0.5">
      ⚠ Toxic to pets
    </span>
  )}
  {plant.toxicToKids && (
    <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-red-50 text-red-700 border border-red-100 rounded-full px-1.5 py-0.5">
      ⚠ Unsafe for kids
    </span>
  )}
  {!plant.toxicToPets && !plant.toxicToKids && (
    <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-green-50 text-green-700 border border-green-100 rounded-full px-1.5 py-0.5">
      ✓ Pet & child safe
    </span>
  )}
  {!plant.toxicToPets && plant.toxicToKids && (
    <span className="inline-flex items-center gap-0.5 text-[9px] sm:text-[10px] font-semibold bg-green-50 text-green-700 border border-green-100 rounded-full px-1.5 py-0.5">
      ✓ Pet safe
    </span>
  )}
</div>
```

The logic: show the most specific safety badge. If toxic to pets → red warning. If safe → green badge. These are ASPCA-verified (non-negotiable), so no "estimated" ambiguity here.

**2. Slightly reduce card height** to accommodate the new row. Change the card's fixed height from `h-[240px] sm:h-[270px] md:h-[300px]` to `h-[255px] sm:h-[285px] md:h-[315px]` (adding ~15px per breakpoint).

### File: `client/src/components/chat/ChatInterface.tsx`

**3. Add safety indicators to the recommendation summary card in chat.**

Find the recommendation rendering block (around line 250-288) where plants are listed inside the reco card. Currently each plant shows:

```
● Monstera Deliciosa · Medium light · Medium care
```

Change to:

```
● Monstera Deliciosa · Medium light · Medium care ⚠ Pets
```

In the JSX, after the existing `reco-item-info` span, add:

```tsx
{plant.toxicToPets ? (
  <span className="text-[9px] font-semibold text-red-600 ml-1">⚠ Pets</span>
) : (
  <span className="text-[9px] font-semibold text-green-600 ml-1">✓ Safe</span>
)}
```

This is a compact inline indicator — not the full tag, just a tiny safety signal so the chat reco list doesn't get too wide.

## Visual Reference

Plant card (My Space tab):
```
┌──────────────────┐
│  [plant image]   │  ← Care badge top-right
│                  │
│  Monstera        │
│  M. deliciosa    │
│  ☀ Bright 💧 Med │
│  ⚠ Toxic to pets │  ← NEW: red safety tag
│  Thrives in...   │
│  $45  [Save]     │
└──────────────────┘
```

Chat reco card:
```
🌱 Your Plant Matches
🟡 Monstera · Bright · Medium ⚠ Pets   ← NEW: inline indicator
🟢 Spider Plant · Any · Easy ✓ Safe     ← NEW: inline indicator
```

## Verification

- [ ] Every plant card shows a safety tag (red toxic or green safe)
- [ ] Safety tag appears between light/water tags and description
- [ ] Card height accommodates the new row without clipping
- [ ] Chat recommendation summary shows ⚠ or ✓ per plant inline
- [ ] Tags render correctly on mobile (small screens)
- [ ] Theme compatibility: tags look correct in light, dark, and warm themes
- [ ] `npm run check` passes
