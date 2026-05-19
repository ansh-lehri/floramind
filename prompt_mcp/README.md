# FloraMind Prompt MCP

MCP (Model Context Protocol) server that exposes FloraMind's system and user prompt templates as callable tools. Agents and backend services connect to this server instead of embedding raw prompt strings in their code — prompts are versioned, centrally managed, and swappable without touching agent logic.

---

## PYTHONPATH

This folder is the root of the Python import tree. All imports are relative to `prompt_mcp/` — not to the monorepo root.

```bash
PYTHONPATH=/path/to/FloraMind/prompt_mcp python server.py
```

---

## Structure

```
prompt_mcp/
├── server.py          # MCP server entry point — registers prompts and starts transport
├── app.py             # FastMCP app instance (prompts_server)
├── prompts/
│   └── dev/           # Versioned prompt modules
│       ├── user_preference_extractor/v1.py
│       ├── image_analysis/v1.py
│       ├── pot_plant_recommendation/v1.py
│       └── conversation_classification/v1.py
└── req_prompt_mcp.txt # Dependencies
```

---

## Available Prompts

| Prompt | Functions |
|---|---|
| `user_preference_extractor` | `get_user_preference_extractor_sys_prompt()` |
| `image_analysis` | `get_image_analysis_sys_prompt()` |
| `pot_plant_recommendation` | `get_pot_plant_recommendation_sys_prompt()`, `get_pot_plant_recommendation_user_prompt()` |
| `conversation_classification` | `get_conversation_classification_sys_prompt()`, `get_conversation_classification_user_prompt()` |

---

## Setup

```bash
cd prompt_mcp
pip install -r req_prompt_mcp.txt
```

---

## Running

```bash
PYTHONPATH=/path/to/FloraMind/prompt_mcp python server.py
# → starts MCP server on streamable-http transport, port 9001
```

---

## Adding a New Prompt

1. Create a versioned module under `prompts/dev/<prompt_name>/v1.py`
2. Implement the prompt getter function(s) — return a string
3. Import and register them in `server.py`

Versioning (`v1`, `v2`, …) lets prompt iterations coexist while agents pin to a specific version.
