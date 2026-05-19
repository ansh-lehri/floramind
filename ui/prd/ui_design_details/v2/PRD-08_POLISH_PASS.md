# PRD-08 — Polish Pass

> **Sequence:** 8 of 8 · **Risk:** Low · **Scope:** Copy, demo quality, minor UI tweaks
> **Depends on:** PRD-01 through PRD-07 (everything is functional)

## Why

After all structural changes are in, this pass ensures copy consistency across every screen, the demo experience feels complete for someone seeing FloraMind for the first time, and small accessibility/UX details are addressed. No new components, no architectural changes — just quality polish.

## What Changes

### 1. Copy Audit — Verify All Strings Match Design Spec

Check every file for these exact replacements. Some were already done in the original codebase; verify none were missed or regressed:

| Location | Must NOT say | Must say |
|---|---|---|
| Navbar brand | PlantGenie | FloraMind |
| home.tsx header | "Your Design Space" | "Your Green Space" |
| home.tsx subtitle | anything about "design session" | "Share a photo of your space — Flora will find the right plants for it." |
| home.tsx empty state CTA | "Start a New Session" | "Find Your Plants" |
| home.tsx plants section header | "Recommended for this View" | "Plants for This Space" |
| home.tsx plants section badge | "X Matches" | "X Plants Found" |
| ChatInterface header | "AI Design Expert" | "Plant Expert" |
| ChatInterface header title | any variation | "Flora Assistant" |
| ChatInterface reco card title | "Recommendation Summary" | "Your Plant Matches" |
| ChatInterface reco card footer | "Currently viewing" | "View all in My Space →" |
| PlantCard CTA button | "Add to Design" | "Save Plant" |
| Initial greeting | "plant design assistant" | "plant advisor" |
| Initial greeting | "find the perfect green companions" | "find plants that thrive in your light and space" |
| Chat input placeholder | generic | "Use filters or tell me your needs" |

### 2. Demo Flow Enhancement

The first-time user experience should demonstrate FloraMind's capabilities convincingly.

**a. Richer mock responses** — Update the fallback text responses in `home.tsx` (the `responses` array in handleSendMessage's fallback timeout):

```typescript
const responses = [
  "For that corner near the window, a Monstera would thrive — it loves bright indirect light. Would you like to see a placement preview?",
  "Based on the light analysis, I'd recommend a Snake Plant for that darker area by the door. Nearly indestructible and great for air quality.",
  "If you have pets, I should mention that the Fiddle Leaf Fig is toxic to cats and dogs. Want me to filter for pet-safe options only?",
  "The Spider Plant would look great trailing from that shelf. It's one of the easiest plants to care for and completely non-toxic.",
];
```

**b. Demo recommendation messages should include follow-up suggestions:**

Every mock recommendation message (both in createNewSession fallback and handleSendMessage fallback) should include:

```typescript
followUpSuggestions: [
  "Only pet-safe plants",
  "Something with flowers?",
  "Replace one plant",
  "Show placement preview",
]
```

**c. Update the "Use Demo Room" flow** — after the demo room is loaded and recommendations are shown, add a timed follow-up message (5 seconds after recommendations appear) that shows pending zone chips:

```typescript
// After demo recommendation is finalized:
setTimeout(() => {
  setMessages(prev => [...prev, {
    id: `followup_${Date.now()}`,
    role: "system",
    content: "These plants are well-suited to your living room conditions. Want me to help with another space?",
    type: "text",
    sessionId: activeSessionId || undefined,
    followUpSuggestions: [
      "Show me pet-safe only",
      "I want low-maintenance plants",
      "Try a different style",
    ],
  }]);
}, 5000);
```

### 3. Accessibility Tweaks

**a. Add `aria-label` to all icon-only buttons:**
- Theme swatches: `aria-label="Switch to {theme} theme"`
- Preference filter button: `aria-label="Plant preferences filter"`
- Attachment button: `aria-label="Attach image"`
- Send button: `aria-label="Send message"`
- Zone card start button: `aria-label="Start with {zone.label}"`

**b. Keyboard navigation** for zone selection cards and clarification buttons:
- Add `role="button"` and `tabIndex={0}` to zone cards
- Handle Enter/Space keydown events

**c. Add focus-visible outlines** to zone cards, chips, and pills:
```css
.focus-visible:outline-2.focus-visible:outline-primary/50.focus-visible:outline-offset-2
```

### 4. Loading States

**a. Skeleton loading** for plant cards during analysis:

When `isAnalyzing` is true and the session has no recommendations yet, show 2-3 skeleton card placeholders in the plant cards area:

```tsx
{isAnalyzing && activeSession?.recommendations.length === 0 && (
  <div className="flex gap-4 px-4 pb-4">
    {[1, 2, 3].map(i => (
      <div key={i} className="w-[140px] min-w-[140px] h-[255px] rounded-xl bg-secondary/50 animate-pulse" />
    ))}
  </div>
)}
```

**b. Smooth transition** from skeleton → real cards when recommendations arrive (already handled by framer-motion's AnimatePresence).

### 5. Mobile Touch Targets

Ensure all interactive elements meet 44x44px minimum touch target on mobile:
- Zone selection card: already large enough (full-width button)
- Pending zone chips: `min-h-[44px]` on mobile
- Clarification buttons: `min-h-[44px]` on mobile
- Follow-up pills: `min-h-[36px]` acceptable since they're secondary actions

### 6. Dark Theme Color Fixes

After PRD-02, audit these specific elements in dark mode:
- Safety tags (red/green backgrounds) — ensure sufficient contrast on dark card backgrounds
- Verification badges — amber on dark may need slight opacity boost
- Chat bubble borders — ensure visible on dark chat area background
- Room photo light badges — backdrop-blur should work on dark backgrounds

For any contrast issues, add dark-mode-specific Tailwind classes:
```tsx
className="bg-red-50 dark:bg-red-500/15 text-red-700 dark:text-red-300"
```

Note: since we use `data-theme` not `.dark` class, these need to be:
```css
[data-theme="dark"] .safety-toxic { ... }
```

Or better: ensure the base colors work across all themes by using the CSS variables from PRD-02.

## Verification

- [ ] Complete copy audit — every string matches the table above
- [ ] Demo flow: upload demo room → see recommendations with safety tags → see follow-up pills
- [ ] No "PlantGenie" or "Design" language anywhere in the UI
- [ ] All buttons have aria-labels
- [ ] Zone cards and buttons are keyboard-navigable
- [ ] Skeleton loading shows during analysis
- [ ] Dark theme: all text readable, all badges have sufficient contrast
- [ ] Warm theme: all elements look cohesive
- [ ] Mobile: all touch targets meet minimum size
- [ ] No console errors or warnings
- [ ] `npm run check` passes
- [ ] Fresh user visiting the app for the first time understands what FloraMind does within 5 seconds
