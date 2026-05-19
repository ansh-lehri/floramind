# FloraMind Backend

FastAPI REST and SSE backend. Handles auth, conversations, plant catalog, file uploads, streaming AI events, and rate limiting. Connects to MySQL for persistence, Redis for pub/sub and caching, and delegates AI processing to the LangGraph agent layer.

---

## PYTHONPATH

This folder is the root of the Python import tree. All imports in this codebase are relative to `backend/` — not to the monorepo root.

```bash
# Always run from inside backend/, or set PYTHONPATH explicitly:
PYTHONPATH=/path/to/FloraMind/backend uvicorn app.main:app
```

---

## Structure

```
backend/
├── app/
│   ├── main.py              # FastAPI app — lifespan, middleware, route registration
│   ├── config.py            # Pydantic settings (loaded from .env)
│   ├── api/
│   │   ├── routes/          # Route handlers: auth, conversations, messages,
│   │   │                    #   plants, uploads, websocket, blobs
│   │   ├── deps.py          # Dependency injection (DB session, services, auth)
│   │   └── middleware/      # Request logging, global error handling
│   ├── models/              # SQLAlchemy ORM models
│   │   ├── user.py          # Users (Google OAuth + local auth, tier system)
│   │   ├── conversation.py  # Conversation threads with world model state
│   │   ├── message.py       # Messages with intent classification and status
│   │   ├── plant.py         # Plant catalog entries
│   │   ├── attachment.py    # Message file attachments
│   │   ├── message_event.py # Streaming events per message
│   │   ├── recommendation.py# Plant recommendations linked to messages
│   │   └── file_blob.py     # Binary blobs (when STORAGE_TYPE=mysql)
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # Business logic layer
│   │   ├── auth_service.py
│   │   ├── conversation_service.py
│   │   ├── message_service.py
│   │   ├── plant_service.py
│   │   ├── upload_service.py
│   │   ├── storage.py       # Pluggable storage backends (local/S3/GCS/MySQL)
│   │   ├── rate_limiter.py  # Redis-backed rate limiting
│   │   ├── anonymous_service.py
│   │   ├── agent_event_bridge.py  # Bridges agent events → WebSocket clients
│   │   └── stream_manager.py
│   ├── ai/                  # AI pipeline
│   │   ├── orchestrator.py  # Entry point — routes to mock or LangGraph pipeline
│   │   ├── state.py         # SupervisorState, WorldModel, TurnSignals schemas
│   │   ├── context_assembler.py  # Builds SupervisorState from conversation history
│   │   ├── intent_classifier.py
│   │   ├── image_analysis.py     # Replicate API depth analysis
│   │   ├── mock_responses.py     # Dummy pipeline (AI_MOCK_MODE=true)
│   │   └── langgraph_supervisor.py  # LangGraph supervisor (Sub-Phase 2)
│   └── core/
│       ├── database.py      # Async SQLAlchemy engine + session factory
│       ├── redis.py         # Async Redis client + pub/sub
│       ├── security.py      # JWT, password hashing
│       └── exceptions.py    # Custom exception types
├── alembic/
│   ├── alembic.ini
│   └── versions/            # Migration files (initial schema + AI columns)
├── docker/
│   ├── Dockerfile / Dockerfile.dev
│   ├── docker-compose.yml   # Dev: FastAPI + MySQL + Redis
│   ├── docker-compose.prod.yml
│   ├── nginx.conf
│   └── init.sql
├── scripts/
│   ├── start-dev.sh         # uvicorn --reload
│   ├── start.sh             # Production start
│   ├── run_tests.sh         # Pytest with coverage
│   ├── seed_plants.py       # Seed plant catalog from data pipeline output
│   └── create_admin.py
├── tests/
│   ├── test_api/
│   ├── test_services/
│   └── test_ai/
├── pyproject.toml
├── requirements.txt
└── Makefile
```

---

## Setup

### 1. Install dependencies

```bash
cd backend
make install
# or: pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — minimum required fields listed below
```

### 3. Start infrastructure (MySQL + Redis)

```bash
make docker-up
```

### 4. Run migrations

```bash
make migrate
# or: alembic upgrade head
```

### 5. Seed the plant database

```bash
make seed
# or: python scripts/seed_plants.py
```

---

## Running

```bash
make dev
# or: ./scripts/start-dev.sh
# → uvicorn app.main:app --reload on :8000
```

Health check: `GET http://localhost:8000/health`

---

## Environment Variables

| Variable | Description |
|---|---|
| `APP_ENV` | `development` or `production` |
| `DEBUG` | `true` / `false` |
| `FRONTEND_URL` | Allowed CORS origin (e.g. `http://localhost:5173`) |
| `DATABASE_URL` | `mysql+aiomysql://user:pass@host:3306/db` |
| `REDIS_URL` | `redis://localhost:6379/0` |
| `JWT_SECRET` | Secret for signing JWT tokens |
| `JWT_EXPIRE_MINUTES` | Access token TTL (default `30`) |
| `JWT_REFRESH_EXPIRE_DAYS` | Refresh token TTL (default `7`) |
| `GOOGLE_CLIENT_ID` | Google OAuth app client ID |
| `GOOGLE_CLIENT_SECRET` | Google OAuth app client secret |
| `GOOGLE_REDIRECT_URI` | OAuth callback URL |
| `STORAGE_TYPE` | `local`, `aws`, `gcp`, or `mysql` |
| `LOCAL_STORAGE_PATH` | Path for local file storage (default `./uploads`) |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` / `AWS_BUCKET_NAME` | S3 credentials |
| `GCP_BUCKET_NAME` / `GCP_PROJECT_ID` / `GCP_CREDENTIALS_JSON` | GCS credentials |
| `OPENAI_API_KEY` | OpenAI API key |
| `AI_MOCK_MODE` | `true` = return dummy responses, no LLM calls |
| `REPLICATE_API_TOKEN` | Replicate API token (for depth analysis) |
| `IMAGE_ANALYSIS_ENABLED` | Enable/disable Replicate image analysis |
| `ANON_CHAT_LIMIT` | Max chats for anonymous users |
| `FREE_DAILY_LIMIT` | Max chats/day for free-tier users |
| `MAX_UPLOAD_SIZE_MB` | Upload file size cap |

See `.env.example` for the full list with defaults.

---

## API Routes

All routes are prefixed with `/api/v1`.

| Method | Path | Description |
|---|---|---|
| GET | `/auth/google` | Initiate Google OAuth |
| GET | `/auth/google/callback` | OAuth callback |
| POST | `/auth/refresh` | Refresh JWT tokens |
| POST | `/auth/logout` | Clear auth cookies |
| GET | `/auth/me` | Current user info |
| GET | `/auth/usage` | Daily usage stats |
| GET | `/conversations` | List conversations (paginated) |
| POST | `/conversations` | Create conversation |
| GET | `/conversations/{id}` | Conversation details |
| PATCH | `/conversations/{id}` | Update title etc. |
| DELETE | `/conversations/{id}` | Delete conversation |
| POST | `/conversations/{id}/messages` | Send message + trigger AI |
| GET | `/messages/{id}/events` | Fetch streaming events for a message |
| GET | `/plants` | List/search plant catalog |
| GET | `/plants/{id}` | Plant details |
| POST | `/uploads` | Upload file |
| WS | `/ws/stream/{conversation_id}` | Real-time streaming events |

---

## Database Migrations

```bash
make migrate           # Apply all pending migrations
make migrate-new       # Generate a new migration file
make db-reset          # Drop, recreate, and reseed (dev only)
```

---

## Testing

```bash
make test
# or: ./scripts/run_tests.sh
```

---

## Code Quality

```bash
make lint     # ruff + mypy
make format   # black, isort, ruff --fix
```

---

## Docker

```bash
make docker-up      # Start dev stack (FastAPI + MySQL + Redis)
make docker-down    # Stop containers
```

Production:

```bash
docker compose -f docker/docker-compose.prod.yml up
```
