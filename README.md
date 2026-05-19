# FloraMind

FloraMind is a space-aware plant advisor that bridges the gap between plant care apps and interior design tools.

Most plant apps tell you how to care for a plant once you already have it. Most design tools help you arrange furniture, not living things. FloraMind does something neither does — it looks at your actual room and figures out what can grow there, and where.

Upload a photo of a space and FloraMind analyzes the light conditions, identifies viable placement spots, and recommends plants that will genuinely thrive in that specific environment. It then renders those plants directly into your room so you can see how they'd look before you buy anything.

---

## How It Works

FloraMind uses a multi-agent intelligence layer to process your room photos. A computer vision pipeline detects surfaces, free areas, and existing objects to identify realistic placement zones. A plant knowledge base — sourced from POWO/Kew Gardens, Trefle, Perenual, and ASPCA — backs every recommendation with taxonomy, care requirements, and verified toxicity data. The result is surfaced through a conversational interface with real-time streaming, so the experience feels like talking to an expert who can actually see your room.

**What makes it different**

- **Space-first reasoning** — recommendations are grounded in your room's actual light and layout, not generic care guides
- **Placement visualization** — plants are rendered into your photo so you can evaluate fit before committing
- **Safety-aware** — pet and child toxicity data sourced exclusively from ASPCA, never inferred
- **Conversational** — refine preferences, switch rooms, and explore alternatives through natural back-and-forth

---

## Architecture

FloraMind is built on a three-layer architecture: a REST/SSE backend, a multi-agent intelligence layer, and a React frontend that streams results in real time.

```
┌─────────────────────────────────────────────────────────────┐
│                        React Frontend                        │
│         TypeScript · Vite · shadcn/ui · SSE streaming        │
└───────────────────────────┬─────────────────────────────────┘
                            │ HTTP / WebSocket
┌───────────────────────────▼─────────────────────────────────┐
│                       FastAPI Backend                        │
│      REST + SSE · MySQL · Redis · JWT auth · rate limits     │
└───────────────────────────┬─────────────────────────────────┘
                            │ LangGraph supervisor
┌───────────────────────────▼─────────────────────────────────┐
│                  Multi-Agent Intelligence Layer              │
│                                                              │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────┐ │
│  │  Room Analyser  │  │  Plant Search   │  │  Placement  │ │
│  │  (Gemini Flash) │  │  (Claude Haiku) │  │  + Inpaint  │ │
│  └─────────────────┘  └─────────────────┘  └─────────────┘ │
│                                                              │
│  CV Pipeline: YOLO · depth maps · surface masking           │
└─────────────────────────────────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────┐
│                    Plant Knowledge Base                      │
│   POWO/Kew · Trefle · Perenual · ASPCA · Claude enrichment  │
└─────────────────────────────────────────────────────────────┘
```

---

## Repository Structure

This is a monorepo. Each top-level folder is a self-contained package — they share no implicit Python path and are not nested inside each other.

```
FloraMind/
├── ui/                       # React + TypeScript frontend with Express dev proxy
├── backend/                  # FastAPI REST/SSE backend (Python)
├── agents/                   # LangGraph multi-agent recommender (Python)
├── agent_event_handler_pkg/  # Generic event infrastructure for LangGraph agents
├── common_utilities/         # Shared config loader and logger (Python)
├── prompt_mcp/               # MCP server for prompt management
└── floramind_data_pipeline/  # ETL pipeline that builds the plant database
```

> **PYTHONPATH note for Python packages:** Each folder above is the root of its own import tree — not a sub-package of anything above it. When running or testing any Python module, set `PYTHONPATH` to that package's folder, not to the monorepo root.
>
> Example — running something inside `agents/`:
> ```bash
> PYTHONPATH=/path/to/FloraMind/agents python agents/graph.py
> ```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript 5.6, Vite 7, Tailwind CSS 4, Radix UI |
| Node server | Express 4 (dev proxy + API passthrough) |
| Backend | FastAPI 0.109, Python 3.11+, Uvicorn |
| Database | MySQL (async via SQLAlchemy 2 + aiomysql), Alembic migrations |
| Cache / pub-sub | Redis 5 |
| AI agents | LangGraph, LangChain, Gemini 2.0 Flash, Claude Haiku |
| CV pipeline | YOLO, depth map estimation, Replicate API |
| Auth | JWT (access + refresh), Google OAuth (Authlib) |
| Storage | Pluggable: local filesystem / AWS S3 / GCS / MySQL blobs |
| Testing | Pytest (Python), Node test runner (TypeScript) |
| Code quality | Ruff, Black, isort, mypy (Python); tsc (TypeScript) |

---

## Plant Knowledge Base

The plant database covers 200 species built from a multi-source pipeline with strict field ownership rules — numerical botanical data and toxicity fields are never AI-generated without external source verification.

| Source | Data |
|---|---|
| POWO / Kew Gardens | Taxonomy and species classification |
| Trefle + Perenual | Care requirements, growth habits, environment preferences |
| ASPCA | Pet and child toxicity — authoritative source only, never inferred |
| Claude Haiku | FloraMind-specific fields: style tags, placement suitability, aesthetic metadata |

---

## Getting Started

Each package has its own setup instructions. Start here depending on what you want to run:

- **Run the full app locally** → set up [`backend/`](backend/README.md) first, then [`ui/`](ui/README.md)
- **Work on the AI agents** → see [`agents/`](agents/README.md)
- **Rebuild the plant database** → see [`floramind_data_pipeline/`](floramind_data_pipeline/README.md)
- **Event infrastructure** → see [`agent_event_handler_pkg/`](agent_event_handler_pkg/README.md)
- **Shared utilities** → see [`common_utilities/`](common_utilities/README.md)
- **Prompt MCP server** → see [`prompt_mcp/`](prompt_mcp/README.md)
