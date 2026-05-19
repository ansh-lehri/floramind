# FloraMind UI

React + TypeScript frontend with a thin Express server. The client handles the full conversational interface — room photo uploads, real-time streaming agent events, plant recommendations, and placement previews. The Express server acts as a dev proxy and handles session management.

---

## Structure

```
ui/
├── client/              # Vite React app
│   └── src/
│       ├── pages/       # Route-level components (home, auth-callback, etc.)
│       ├── components/  # UI components
│       │   ├── chat/    # Chat interface, clarification buttons, zone cards
│       │   ├── plants/  # Plant cards and recommendation display
│       │   ├── layout/  # Page layout wrappers
│       │   └── ui/      # 59 Radix UI-based primitives (button, dialog, tabs…)
│       ├── hooks/       # Custom hooks (streaming chat, API client, event parser)
│       └── lib/         # API client, query client, mock data, utilities
├── server/              # Express server
│   ├── index.ts         # Entry point — middleware, routes, Vite dev integration
│   └── routes.ts        # API routes (mock SSE endpoints in demo mode)
├── shared/              # Shared types and Drizzle schema (used by both sides)
├── attached_assets/     # Static assets referenced in app
├── script/              # Custom build script (tsx script/build.ts)
├── vite.config.ts       # Vite config — aliases, build output, server options
├── drizzle.config.ts    # Drizzle ORM config
└── tsconfig.json        # TypeScript config
```

---

## Setup

```bash
cd ui
npm install
cp .env.example .env    # or create .env manually (see below)
```

### Environment Variables

Create a `.env` file in `ui/`:

```env
VITE_API_BASE_URL=http://localhost:8000   # FastAPI backend URL
VITE_DEMO_MODE=true                       # true = use mock data, no backend needed
```

Set `VITE_DEMO_MODE=false` when running against a real backend instance.

---

## Running

```bash
# Development — Vite dev server (hot reload, port 5000)
npm run dev:client

# Development — Express server (runs server/ code with tsx)
npm run dev

# Type check
npm run check

# Run tests
npm run test
```

The Vite dev server proxies API calls to the Express server. In demo mode (`VITE_DEMO_MODE=true`) the Express server returns mock SSE responses and no backend connection is required.

---

## Building & Production

```bash
npm run build    # Vite build → dist/public/ + Express bundle → dist/index.cjs
npm start        # Serve production build (NODE_ENV=production)
```

---

## Key Paths

| Alias | Resolves to |
|---|---|
| `@` | `client/src/` |
| `@shared` | `shared/` |
| `@assets` | `attached_assets/` |

---

## Streaming Architecture

Real-time agent events are consumed via WebSocket (`/ws/stream/{conversation_id}`). The `use-streaming-chat` hook manages the WebSocket lifecycle, parses incoming events with `floramind-event-parser`, and updates React state incrementally as the agent works through its pipeline.

---

## Database (optional)

The UI has a Drizzle + PostgreSQL (Neon) setup for persistent user data. This is only needed if running the full auth flow outside of demo mode.

```bash
npm run db:push   # Push Drizzle schema to database
```
