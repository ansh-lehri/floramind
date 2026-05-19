# FloraMind Frontend UI Update — PRD Execution Plan

## Execution Sequence

```
PRD-01  Data Foundation          ← START HERE. No deps. Blocks everything.
  │
  ├──→ PRD-02  Theme System      ← Can run parallel to PRD-03
  │
  ├──→ PRD-03  PlantCard Safety   ← Depends on PRD-01 only
  │
  ├──→ PRD-04  Plant Detail Panel ← Depends on PRD-01 + PRD-02
  │
  ├──→ PRD-05  Structured Chat Elements ← Depends on PRD-01
  │       │
  │       └──→ PRD-06  Streaming Event Integration ← Depends on PRD-05
  │
  ├──→ PRD-07  Backend API Wiring ← Depends on PRD-01 through PRD-06
  │
  └──→ PRD-08  Polish Pass        ← LAST. Depends on everything.
```

## Summary Table

| PRD | Name | Risk | Files Changed | New Files | Est. Lines |
|-----|------|------|---------------|-----------|------------|
| 01 | Data Foundation | Low | mock-data.ts, routes.ts, home.tsx | — | ~200 |
| 02 | Theme System | Low | index.css, Navbar.tsx, main.tsx | — | ~150 |
| 03 | PlantCard Safety | Low | PlantCard.tsx, ChatInterface.tsx | — | ~60 |
| 04 | Plant Detail Panel | Med | PlantCard.tsx, home.tsx | PlantDetailPanel.tsx | ~300 |
| 05 | Structured Chat Elements | Med | ChatInterface.tsx, home.tsx | 4 new components | ~250 |
| 06 | Streaming Event Integration | High | use-streaming-chat.ts, home.tsx, routes.ts | — | ~150 |
| 07 | Backend API Wiring | Med | home.tsx, api-config.ts, use-streaming-chat.ts, .env | — | ~150 |
| 08 | Polish Pass | Low | Multiple files (copy + accessibility) | — | ~100 |

**Total estimated: ~1,360 lines of changes/additions across 8 PRDs.**

## Rules for Implementation Sessions

1. **One PRD per session.** Don't combine. Each has its own verification checklist.
2. **Run `npm run check` after every PRD.** Zero TypeScript errors before moving to next.
3. **Test visually after every PRD.** Load the app, click through, verify on mobile viewport.
4. **PRD-06 is the riskiest.** Token parsing with tag detection has edge cases. Allow extra time.
5. **PRD-07 can be deferred** if the real backend isn't ready yet. The demo mode keeps working.
6. **PRD-08 is the quality gate.** Don't skip it — the copy audit catches regressions from earlier PRDs.

## What's NOT Changing

These are explicitly preserved from the current codebase:

- Express SSE server (server/routes.ts) — demo simulation stays
- WebSocket streaming support (api.ts createStreamConnection) — kept as fallback
- Session management (multi-session, active session tracking)
- Drag-and-drop image upload (react-dropzone)
- Mobile/desktop responsive layout (tab bar, col-span grid)
- Mini room preview strip in mobile chat
- Framer-motion animations on cards and messages
- Shadcn UI component library (all existing ui/ components)
- Auth flow (anonymous session, cookie-based)
- Rate limiting handling
- All existing dependencies in package.json
