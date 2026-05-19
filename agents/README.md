# FloraMind Agents

LangGraph-based multi-agent recommender. Orchestrates a graph of specialized nodes that extract user preferences, analyze environmental conditions, filter the plant catalog, score candidates, and return ranked recommendations — all as a single coherent workflow.

---

## PYTHONPATH

This folder is the root of the Python import tree. All imports are relative to `agents/` — not to the monorepo root.

```bash
PYTHONPATH=/path/to/FloraMind/agents python graph.py
```

---

## Structure

```
agents/
├── graph.py                      # LangGraph workflow definition and entry point
├── recommender/
│   ├── nodes/                    # Individual processing nodes
│   │   ├── user_requirement_extractor.py   # Parse + structure user query
│   │   ├── location_analyser.py            # Air / water / soil quality analysis
│   │   └── plant_filter_and_recommendation.py
│   ├── subagents/                # Specialized sub-agents called by nodes
│   ├── agents/                   # Full agent definitions
│   ├── data_schemas_enums/       # Pydantic schemas and enums for state typing
│   └── replicate/                # Image processing via Replicate API
├── transformation_layer_dbjson.py  # Converts DB format to agent-ready JSON
├── image_checker.py              # Image validation utilities
├── db_schema.sql                 # Plant database schema reference
└── pyproject.toml
```

---

## Graph Overview

The LangGraph workflow connects these nodes:

```
extract_user_preference
        │
        ├── analyse_water_quality
        ├── analyse_air_quality
        └── analyse_soil_quality
                │
          pre_filter_merge
                │
        location_hil (human-in-the-loop, optional)
                │
        location_filter_merge
                │
        fetch_available_plants
```

Conditional routing at each quality-analysis step decides whether detailed analysis is needed or the node can be skipped. MCP clients are wired in at specific nodes for external tool access. Model selection is handled via the LLM registry — different nodes can use different models.

---

## Setup

```bash
cd agents
pip install -e .
# or: pip install -r requirements.txt
```

---

## Running

```bash
PYTHONPATH=/path/to/FloraMind/agents python graph.py
```

For integration with the backend, the graph is invoked by `backend/app/ai/langgraph_supervisor.py` which translates the backend's `SupervisorState` into the agent's state format via `state_translator.py`.

---

## State

The agent consumes a typed state object assembled by the backend's `context_assembler.py`:

- **User preferences** — extracted from conversation history
- **Room analysis** — light level, style, spatial data from uploaded photo
- **World model** — persistent facts accumulated across conversation turns
- **Turn signals** — whether image changed, turn count, session freshness

Output is a set of ranked plant recommendations with placement notes, styling rationale, and confidence scores.

---

## Dependencies

Key packages (see `pyproject.toml` for full list):

- `langgraph`, `langchain` — agent graph and LLM tooling
- `anthropic` — Claude Haiku for enrichment tasks
- `google-generativeai` — Gemini for room analysis
- `replicate` — depth map and image processing
- MCP client libraries for external tool integration
