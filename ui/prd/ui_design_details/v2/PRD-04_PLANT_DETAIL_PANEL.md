# PRD-04 — Plant Detail Panel

> **Sequence:** 4 of 8 · **Risk:** Medium · **Scope:** New component + integration
> **Depends on:** PRD-01 (Plant type has all fields), PRD-02 (themes)

## Why

The plant card shows 6 things (name, care, light, water, toxicity, price). The detail panel shows everything a gardener needs before buying — care requirements, safety, placement, appearance, extras. Critically, every field shows whether it's "verified" (ASPCA, Trefle API) or "estimated" (Claude-generated). This is the data honesty layer we discussed.

## What Changes

### New File: `client/src/components/plants/PlantDetailPanel.tsx`

**1. Create a slide-over detail panel** that opens when a user taps any PlantCard.

Structure:
- Triggered by clicking a PlantCard (anywhere on the card)
- Slides in from the right on desktop (as a sheet/drawer), slides up on mobile
- Uses shadcn `Sheet` component (already in the ui folder)
- Receives a `Plant` object and an `onClose` callback

**2. Panel layout** (top to bottom):

```
┌─────────────────────────────────┐
│  ← Back            Moderate Care│  ← hero with plant image
│        [plant image]            │
├─────────────────────────────────┤
│  Monstera Deliciosa             │
│  Monstera deliciosa · Tropical  │
│  [Tropical] [Statement] [Air]   │  ← style tags
│                                 │
│  ┌─ Legend ─────────────────┐   │
│  │ 🟢 Verified  🟡 Estimated│   │
│  └──────────────────────────┘   │
│                                 │
│  CARE REQUIREMENTS              │
│  ┌─────────┐ ┌─────────┐       │
│  │Light  🟢│ │Water  🟢│       │  ← 2-column grid
│  │Bright   │ │Medium   │       │
│  └─────────┘ └─────────┘       │
│  ┌─────────┐ ┌─────────┐       │
│  │Humid  🟡│ │Drought🟡│       │
│  │High     │ │Medium   │       │
│  └─────────┘ └─────────┘       │
│  ... (temp, fertilize, growth)  │
│                                 │
│  SAFETY               🟢 ASPCA │
│  [⚠ Toxic to cats]             │
│  [⚠ Toxic to dogs]             │
│  [✓ Safe for kids]             │
│  [⚠ Irritant sap]             │
│                                 │
│  PLACEMENT                      │
│  Best spots: Floor, shelf       │
│  Clearance: 60cm                │
│  Mess: Medium 🟡                │
│  Pests: Medium 🟡               │
│                                 │
│  APPEARANCE                     │
│  Leaf: Giant  Colors: Deep green│
│  Flowering: Rare indoors 🟢     │
│  Fragrance: None                │
│                                 │
│  EXTRAS                         │
│  Edible: Yes (fruit) 🟢        │
│  Nurseries: Very common 🟡     │
│                                 │
│  ┌─────────────────────────┐    │
│  │     Save Plant    $35-65│    │
│  └─────────────────────────┘    │
└─────────────────────────────────┘
```

**3. Verification badge component** (inline, reusable):

```tsx
function VerifyBadge({ source }: { source: "verified" | "estimated" }) {
  if (source === "verified") {
    return (
      <span className="inline-flex items-center gap-0.5 text-[8px] font-semibold uppercase px-1 py-0.5 rounded bg-green-50 text-green-700 border border-green-100 ml-1">
        <span className="w-1 h-1 rounded-full bg-green-600" />
        Verified
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-0.5 text-[8px] font-semibold uppercase px-1 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-100 ml-1">
      <span className="w-1 h-1 rounded-full bg-amber-500" />
      Est.
    </span>
  );
}
```

**4. Section components** — each section (Care, Safety, Placement, Appearance, Extras) is a simple titled grid. Use a consistent pattern:

```tsx
function DetailSection({ title, badge, children }: { title: string; badge?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="pt-3 mt-3 border-t border-border">
      <div className="flex items-center gap-2 mb-2">
        <h4 className="text-[10px] uppercase tracking-widest font-semibold text-muted-foreground">{title}</h4>
        {badge}
      </div>
      {children}
    </div>
  );
}

function DetailField({ label, value, source, color }: {
  label: string;
  value: string | null;
  source?: "verified" | "estimated";
  color?: "green" | "amber" | "red";
}) {
  if (!value) return null;
  return (
    <div className="p-2 bg-secondary/50 rounded-md">
      <div className="text-[9px] uppercase tracking-wide text-muted-foreground flex items-center gap-1">
        {label}
        {source && <VerifyBadge source={source} />}
      </div>
      <div className={cn("text-xs font-medium mt-0.5", {
        "text-green-600": color === "green",
        "text-amber-600": color === "amber",
        "text-red-500": color === "red",
      })}>
        {value}
      </div>
    </div>
  );
}
```

### File: `client/src/components/plants/PlantCard.tsx`

**5. Make the entire card clickable** to open the detail panel. Wrap the card in a clickable div or pass an `onSelect` callback prop.

Add to PlantCardProps:
```typescript
interface PlantCardProps {
  plant: Plant;
  index: number;
  onSelect?: (plant: Plant) => void;  // NEW
}
```

The card's outer element gets `onClick={() => onSelect?.(plant)}` and `cursor-pointer`.

### File: `client/src/pages/home.tsx`

**6. Add state for the selected plant and render the detail panel:**

```tsx
const [selectedPlant, setSelectedPlant] = useState<Plant | null>(null);

// In the JSX, at the end (before closing div):
{selectedPlant && (
  <PlantDetailPanel
    plant={selectedPlant}
    onClose={() => setSelectedPlant(null)}
  />
)}
```

**7. Pass `onSelect` to all PlantCard instances:**

```tsx
<PlantCard plant={plant} index={idx} onSelect={setSelectedPlant} />
```

This applies to both the desktop plant cards section and the mobile plant cards section.

## Critical Constraints

- Safety section title MUST say "🟢 ASPCA" — toxicity data source is non-negotiable
- Fields with `null` values should not render (graceful omission, not "N/A")
- The panel uses the shadcn Sheet component — `<Sheet>` with `side="right"` on desktop, `side="bottom"` on mobile (use the `useIsMobile` hook already in the codebase)
- Verification badges must use theme-aware colors (bg-green-50 etc. work with both light and dark themes via Tailwind — confirm in dark theme that contrast is sufficient)

## Verification

- [ ] Clicking any plant card opens the detail panel
- [ ] Panel shows all populated fields organized into sections
- [ ] Verified badge (green) shows on Light, Water, Temp, Safety, Flowering, Edible fields
- [ ] Estimated badge (amber) shows on Humidity, Drought, Growth, Fertilize, Mess, Pests fields
- [ ] Safety section explicitly shows "ASPCA" badge
- [ ] Null fields are omitted, not shown as empty
- [ ] Panel scrolls vertically if content exceeds viewport
- [ ] Close button / swipe-down dismisses panel
- [ ] Works on mobile (bottom sheet) and desktop (right sheet)
- [ ] All three themes render the panel correctly
- [ ] `npm run check` passes
