# FloraMind Backend PRD v2.0 - Implementation Plan

> **Document Version:** 2.0 (Sub-Phase 1 Extension)
> **Last Updated:** 2026-03-02
> **Base Document:** `/Users/ansh/Desktop/floramind/plant_genie_backend/prd/floramind_backend_v1.MD`
> **Extension Spec:** `/Users/ansh/Desktop/floramind/plant_genie_backend/prd/floramind_subphase1_prd.docx`
> **Codebase:** `/Users/ansh/Desktop/floramind/plant_genie_backend/`

---

# Implementation Plan: Sub-Phase 1 Backend Extensions

## Executive Summary

This plan extends the existing FloraMind v1 backend (already implemented) with Sub-Phase 1 requirements. The goal is to build a fully operational backend where every component works end-to-end with real data, while the AI pipeline uses a configurable dummy that emits mock streaming events. This prepares the infrastructure for Sub-Phase 2 (real LangGraph AI).

**Key Deliverable:** A user can log in → create conversation → send message with image → watch streaming response via WebSocket → see recommendations persist → repeat for multi-turn with conversation memory.

---

## Table of Contents
1. [Current State Analysis](#1-current-state-analysis)
2. [New Files to Create](#2-new-files-to-create)
3. [Files to Modify](#3-files-to-modify)
4. [Database Migrations](#4-database-migrations)
5. [Implementation Approach](#5-implementation-approach)
6. [Critical File Details](#6-critical-file-details)
7. [Verification Checklist](#7-verification-checklist)

---

## 1. Current State Analysis

### 1.1 What's Already Implemented (V1)
| Component | Status | Location |
|-----------|--------|----------|
| FastAPI app structure | ✅ Complete | `app/main.py` |
| Database models (users, conversations, messages, plants, etc.) | ✅ Complete | `app/models/` |
| Google OAuth + anonymous auth | ✅ Complete | `app/services/auth_service.py`, `app/api/routes/auth.py` |
| Rate limiting (Redis-backed) | ✅ Complete | `app/services/rate_limiter.py` |
| WebSocket streaming + Redis PubSub | ✅ Complete | `app/api/routes/websocket.py`, `app/services/stream_manager.py` |
| Upload service (basic) | ⚠️ Partial | `app/services/upload_service.py` - local only, no hash |
| AI orchestrator (linear engine) | ⚠️ Replace | `app/ai/orchestrator.py` - old architecture |
| Message service | ⚠️ Bug | `app/services/message_service.py` - _attach_uploads broken |
| Conversation service | ⚠️ Missing methods | `app/services/conversation_service.py` |

### 1.2 What's Missing (Sub-Phase 1 Requirements)
| Component | Status | Required Location |
|-----------|--------|-------------------|
| SupervisorState dataclasses | ❌ Missing | `app/ai/state.py` |
| Context Assembler | ❌ Missing | `app/ai/context_assembler.py` |
| Image Analysis (Replicate + stub) | ❌ Missing | `app/ai/image_analysis.py` |
| Background AI Pipeline | ❌ Missing | `app/ai/pipeline.py` |
| Storage Backend Abstraction | ❌ Missing | `app/services/storage.py` |
| File Blob Model | ❌ Missing | `app/models/file_blob.py` |
| Blob Route | ❌ Missing | `app/api/routes/blobs.py` |
| World Model DB columns | ❌ Missing | Migration needed |
| Config extensions | ❌ Missing | `app/config.py` updates |

---

## 2. New Files to Create

### 2.1 AI Layer Files

#### `app/ai/state.py` - State Schema Definitions
```python
# Typed dataclasses for AI pipeline state
@dataclass
class WorldModel:
    current_recommendation: Optional[dict]  # Latest recommendations shown
    result_history: List[dict]              # Prior recommendations
    room_analysis: Optional[dict]           # Structured room analysis
    plant_candidates: List[dict]            # Plants from last search
    detected_spots: List[dict]              # Placement zones
    entities: dict                          # Named entities extracted
    constraints: dict                       # User constraints accumulated
    uploaded_image_url: Optional[str]
    uploaded_image_hash: Optional[str]

@dataclass
class TurnSignals:
    has_new_image: bool
    image_changed: bool
    has_existing_session: bool
    references_prior_result: bool
    turn_count: int

@dataclass
class SupervisorState:
    messages: List[dict]           # Prior conversation history
    session: dict                  # user_id, tier, preferences
    world_model: WorldModel
    turn_signals: TurnSignals
    current_message: str
    current_attachments: List[dict]
```

#### `app/ai/context_assembler.py` - Context Assembly
**Purpose:** Gathers all data before AI pipeline runs
- Load `world_model` from `conversations.world_model` (null for first turn)
- Load last `CONTEXT_WINDOW_MESSAGES` messages from DB
- Load user preferences from `users` table
- For each upload_id: fetch metadata from Redis, lookup `img_analysis:{file_hash}`
- Compute `TurnSignals` (has_new_image, image_changed, references_prior_result, etc.)
- Return fully populated `SupervisorState`

#### `app/ai/image_analysis.py` - Image Analysis Pipeline
**Purpose:** Convert room photo to structured analysis
- **Stub mode** (`IMAGE_ANALYSIS_ENABLED=False`): Return sensible defaults immediately
- **Real mode** (`IMAGE_ANALYSIS_ENABLED=True`): Call Replicate depth model + scene classifier
- Cache results in Redis: `img_analysis:{sha256_hash}` with `IMAGE_ANALYSIS_CACHE_TTL`
- Write to `attachments.analysis` column after completion
- Uses httpx AsyncClient (not sync replicate client)

**Analysis Result Schema:**
```json
{
  "light_level": "bright_indirect",
  "room_style": "scandinavian_minimal",
  "furniture": ["sofa", "bookshelf"],
  "windows": [{"position": "left", "size": "large"}],
  "dimensions_estimate": "medium_room",
  "depth_map_url": "https://...",
  "analysed_at": "2026-03-02T10:30:00Z",
  "model": "stub"
}
```

#### `app/ai/pipeline.py` - Background Task Entry Point
**Purpose:** Runs the full AI pipeline asynchronously
- Opens independent DB session (HTTP session is closed)
- Creates `StreamingCallback` for event emission
- Marks assistant message as `status=processing`
- Calls context assembler → orchestrator → dummy/real AI
- Persists results: message content, recommendations, world_model
- Emits `complete` event on success, `error` event on failure
- Always closes DB session in `finally` block

### 2.2 Storage Layer

#### `app/services/storage.py` - Storage Backend Abstraction
```python
class StorageBackend(ABC):
    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        """Save file, return URL"""
    async def delete(self, url: str) -> None:
        """Delete file"""
    async def get(self, url: str) -> bytes:
        """Get file bytes (for MySQL backend)"""

class LocalStorageBackend(StorageBackend): ...
class S3StorageBackend(StorageBackend): ...
class MySQLStorageBackend(StorageBackend): ...

def get_storage_backend() -> StorageBackend:
    """Factory based on STORAGE_TYPE config"""
```

#### `app/models/file_blob.py` - MySQL Blob Model
```python
class FileBlob(Base):
    __tablename__ = "file_blobs"
    id = Column(VARCHAR(36), primary_key=True)
    file_hash = Column(VARCHAR(64), unique=True, nullable=False)
    content_type = Column(VARCHAR(100))
    data = Column(LONGBLOB, nullable=False)
    created_at = Column(DateTime, server_default=func.now())
```

#### `app/api/routes/blobs.py` - Blob Serving Route
- `GET /api/v1/blobs/{hash}` - Serve raw file bytes with correct Content-Type
- Only registered when `STORAGE_TYPE=mysql`
- No authentication required (content-addressed)

---

## 3. Files to Modify

### 3.1 Configuration (`app/config.py`)
**Add these new settings:**
```python
# Storage
STORAGE_TYPE: str = "local"  # "local", "s3", "mysql"

# Image Analysis
IMAGE_ANALYSIS_ENABLED: bool = False
REPLICATE_API_TOKEN: str = ""
REPLICATE_DEPTH_MODEL: str = "depth-anything/depth-anything:..."
IMAGE_ANALYSIS_CACHE_TTL: int = 604800  # 7 days

# AI Pipeline
AI_MOCK_MODE: bool = True  # True for Sub-Phase 1
CONTEXT_WINDOW_MESSAGES: int = 10

# CDN
CDN_URL: str = ""
```

### 3.2 Upload Service (`app/services/upload_service.py`)
**Changes Required:**
1. **Add SHA-256 hashing:** Compute hash of raw file bytes before saving
2. **Use storage backend abstraction:** Call `get_storage_backend().save()` instead of direct file writes
3. **Store `file_hash` in Redis metadata:** Add to upload:{upload_id} hash
4. **Trigger image analysis:** After save, check if `img_analysis:{file_hash}` exists in Redis. If not, launch background asyncio task for analysis (don't await)
5. **Return `file_hash` in response**

### 3.3 Message Service (`app/services/message_service.py`)
**Fix `_attach_uploads` method:**
```python
async def _attach_uploads(self, message_id: str, upload_ids: list[str]) -> None:
    for upload_id in upload_ids:
        # Fetch ACTUAL metadata from Redis
        metadata = await self.redis.hgetall(f"upload:{upload_id}")
        if not metadata:
            raise ValidationError(f"Upload {upload_id} expired or invalid")

        # Create attachment with REAL data
        attachment = Attachment(
            message_id=message_id,
            file_type=FileType.IMAGE.value,
            file_url=metadata['url'],
            thumbnail_url=metadata.get('thumbnail_url'),
            mime_type=metadata['mime_type'],
            file_size=int(metadata['file_size']),
            dimensions={"width": int(metadata['width']), "height": int(metadata['height'])},
            file_hash=metadata.get('file_hash'),
        )

        # Populate analysis if available
        analysis = await self.redis.get(f"img_analysis:{metadata['file_hash']}")
        if analysis:
            attachment.analysis = json.loads(analysis)

        self.db.add(attachment)

        # Mark upload as used (remove TTL)
        await upload_service.mark_upload_used(upload_id)
```

### 3.4 Conversation Service (`app/services/conversation_service.py`)
**Add new methods:**
```python
async def get_world_model(self, conversation_id: str) -> Optional[dict]:
    """Load world_model JSON from conversation."""
    result = await self.db.execute(
        select(Conversation.world_model).where(Conversation.id == conversation_id)
    )
    return result.scalar_one_or_none()

async def set_world_model(self, conversation_id: str, world_model: dict) -> None:
    """Write world_model to conversation, touch updated_at."""
    await self.db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(world_model=world_model, updated_at=func.now())
    )

async def set_session_signals(self, conversation_id: str, signals: dict) -> None:
    """Write session_signals for debugging/analytics."""
    await self.db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(session_signals=signals)
    )
```

### 3.5 Conversations Route (`app/api/routes/conversations.py`)
**Complete POST /{id}/messages endpoint:**
```python
@router.post("/{conversation_id}/messages", status_code=202)
async def send_message(
    conversation_id: str,
    request: SendMessageRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    redis: RedisClient = Depends(get_redis),
    user: User = Depends(get_current_user_or_anon),
):
    # ... existing validation, rate limit check, message creation ...

    # Create pending assistant message
    assistant_msg = Message(
        conversation_id=conversation_id,
        role=MessageRole.ASSISTANT,
        status=MessageStatus.PENDING,
        content="",
    )
    db.add(assistant_msg)
    await db.commit()

    # TRIGGER AI PIPELINE IN BACKGROUND
    background_tasks.add_task(
        run_ai_pipeline,
        conversation_id=conversation_id,
        assistant_message_id=assistant_msg.id,
        user_id=user.id,
        user_tier=user.tier,
        message_content=request.content,
        attachment_ids=request.attachment_ids or [],
    )

    return {
        "message_id": assistant_msg.id,
        "status": "processing",
        "stream_url": f"/ws/stream/{conversation_id}"
    }
```

### 3.6 AI Orchestrator (`app/ai/orchestrator.py`)
**Replace with thin adapter:**
```python
async def run_orchestrator(
    state: SupervisorState,
    callback: StreamingCallback,
    db: AsyncSession,
) -> dict:
    """Thin adapter: calls context assembler then AI pipeline."""

    if settings.AI_MOCK_MODE:
        # Sub-Phase 1: Use dummy pipeline
        result = await run_dummy_pipeline(state, callback)
    else:
        # Sub-Phase 2: Real LangGraph (not implemented yet)
        raise NotImplementedError(
            "Real AI pipeline not implemented. Set AI_MOCK_MODE=True for Sub-Phase 1."
        )

    # Persist results
    await persist_result(
        db=db,
        assistant_message_id=state.assistant_message_id,
        conversation_id=state.conversation_id,
        result=result,
    )

    return result
```

### 3.7 Mock Responses (`app/ai/mock_responses.py`)
**Update to accept SupervisorState and return world_model_updates:**
```python
async def run_dummy_pipeline(
    state: SupervisorState,
    callback: StreamingCallback,
) -> dict:
    # Emit events in correct sequence
    await callback.emit_thinking("Understanding your request...")
    await asyncio.sleep(0.5)

    if state.turn_signals.has_new_image:
        await callback.emit_thinking("Analyzing your room image...")
        await asyncio.sleep(0.5)

    await callback.emit_tool_call("search_plants", {"query": "recommendations"})
    await asyncio.sleep(0.3)
    await callback.emit_tool_result("search_plants", {"plants": MOCK_PLANTS})

    # Stream response tokens
    response = "Based on your space, I recommend these beautiful plants..."
    for word in response.split():
        await callback.emit_token(word + " ")
        await asyncio.sleep(random.uniform(0.05, 0.15))

    # Build recommendations
    recommendations = [
        {"plant_id": "...", "common_name": "Snake Plant", ...},
        ...
    ]

    # Return with world_model_updates
    return {
        "content": response,
        "intent": "recommend_place" if state.turn_signals.has_new_image else "recommend",
        "recommendations": recommendations,
        "world_model_updates": {
            "current_recommendation": {"plants": recommendations},
            "entities": {p["common_name"]: True for p in recommendations},
        }
    }
```

---

## 4. Database Migrations

### 4.1 Migration: `alembic/versions/0002_add_ai_columns.py`

**Additive migration - no breaking changes:**

```python
def upgrade():
    # conversations table - add world model columns
    op.add_column('conversations', sa.Column('world_model', JSON, nullable=True))
    op.add_column('conversations', sa.Column('session_signals', JSON, nullable=True))

    # attachments table - add file hash
    op.add_column('attachments', sa.Column('file_hash', sa.VARCHAR(64), nullable=True))
    op.create_index('idx_attachments_file_hash', 'attachments', ['file_hash'])

    # file_blobs table - new table for MySQL storage
    op.create_table(
        'file_blobs',
        sa.Column('id', sa.VARCHAR(36), primary_key=True),
        sa.Column('file_hash', sa.VARCHAR(64), unique=True, nullable=False),
        sa.Column('content_type', sa.VARCHAR(100)),
        sa.Column('data', sa.LargeBinary, nullable=False),  # LONGBLOB in MySQL
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )

def downgrade():
    op.drop_table('file_blobs')
    op.drop_index('idx_attachments_file_hash', 'attachments')
    op.drop_column('attachments', 'file_hash')
    op.drop_column('conversations', 'session_signals')
    op.drop_column('conversations', 'world_model')
```

### 4.2 World Model JSON Schema (conversations.world_model)

```json
{
  "current_recommendation": {
    "plants": [...],
    "rendered_image_url": null
  },
  "result_history": [],
  "room_analysis": {...},
  "plant_candidates": [],
  "detected_spots": [],
  "entities": {"Snake Plant": true, "Pothos": true},
  "constraints": {"pet_safe": true, "care_level": "easy"},
  "uploaded_image_url": "https://...",
  "uploaded_image_hash": "sha256..."
}
```

---

## 5. Implementation Approach

### 5.1 Implementation Order (Dependencies)

```
Phase 1: Foundation
├── 1.1 Update app/config.py with new settings
├── 1.2 Create alembic migration, run it
├── 1.3 Create app/ai/state.py (dataclasses)
└── 1.4 Create app/services/storage.py (storage abstraction)

Phase 2: Upload Flow
├── 2.1 Create app/models/file_blob.py
├── 2.2 Update app/services/upload_service.py (SHA-256, storage backend)
├── 2.3 Create app/api/routes/blobs.py (if STORAGE_TYPE=mysql)
└── 2.4 Fix app/services/message_service.py (_attach_uploads)

Phase 3: Image Analysis
├── 3.1 Create app/ai/image_analysis.py (stub + Replicate)
└── 3.2 Integrate into upload_service.py background trigger

Phase 4: AI Pipeline
├── 4.1 Create app/ai/context_assembler.py
├── 4.2 Update app/ai/mock_responses.py (accept SupervisorState)
├── 4.3 Create app/ai/pipeline.py (background task)
├── 4.4 Replace app/ai/orchestrator.py (thin adapter)
└── 4.5 Add world model methods to conversation_service.py

Phase 5: Integration
├── 5.1 Update app/api/routes/conversations.py (trigger background task)
├── 5.2 Update app/main.py (register blobs route if needed)
└── 5.3 End-to-end testing
```

### 5.2 Key Assumptions

1. **Existing code is stable:** V1 PRD components (auth, WebSocket, rate limiting) work correctly
2. **Mock mode default:** `AI_MOCK_MODE=True` - real LangGraph comes in Sub-Phase 2
3. **Image analysis optional:** `IMAGE_ANALYSIS_ENABLED=False` by default (stub mode)
4. **Local storage default:** `STORAGE_TYPE=local` for development simplicity
5. **Schemas unchanged:** All existing Pydantic schemas remain compatible
6. **Background tasks:** Use FastAPI `BackgroundTasks` (not Celery) for async pipeline

### 5.3 Hard Constraints (Do Not Modify)

| Component | Reason |
|-----------|--------|
| All `app/schemas/` | Frontend depends on response shapes |
| `app/api/routes/auth.py` | Google OAuth flow is working |
| WebSocket URL format | Frontend expects `/ws/stream/{conversation_id}` |
| `StreamManager` interface | Used by multiple components |
| Streaming event types | `thinking`, `tool_call`, `tool_result`, `token`, `complete`, `error` |
| Redis key patterns for sessions | Live data in running system |
| 202 response schema | `{message_id, status, stream_url}` |
| Docker configuration | Infrastructure depends on it |

### 5.4 New Redis Keys

| Pattern | Purpose | TTL |
|---------|---------|-----|
| `img_analysis:{file_hash}` | Cached image analysis JSON | `IMAGE_ANALYSIS_CACHE_TTL` (7 days) |
| `upload:{upload_id}` | Upload metadata (extended with file_hash) | `UPLOAD_EXPIRY_HOURS` |

---

## 6. Critical File Paths

### 6.1 Files to Create
| File | Purpose |
|------|---------|
| `app/ai/state.py` | SupervisorState, WorldModel, TurnSignals dataclasses |
| `app/ai/context_assembler.py` | Gathers context from DB/Redis before AI |
| `app/ai/image_analysis.py` | Replicate integration + stub fallback |
| `app/ai/pipeline.py` | Background task entry point |
| `app/services/storage.py` | Storage backend abstraction (local/S3/MySQL) |
| `app/models/file_blob.py` | SQLAlchemy model for MySQL blob storage |
| `app/api/routes/blobs.py` | Route to serve MySQL blob files |
| `alembic/versions/0002_add_ai_columns.py` | Migration for new columns |

### 6.2 Files to Modify
| File | Changes |
|------|---------|
| `app/config.py` | Add STORAGE_TYPE, IMAGE_ANALYSIS_*, REPLICATE_*, CONTEXT_WINDOW_MESSAGES, AI_MOCK_MODE |
| `app/services/upload_service.py` | SHA-256 hashing, storage backend, image analysis trigger |
| `app/services/message_service.py` | Fix _attach_uploads to use Redis metadata |
| `app/services/conversation_service.py` | Add get/set_world_model, set_session_signals |
| `app/api/routes/conversations.py` | Trigger background AI pipeline |
| `app/ai/orchestrator.py` | Replace with thin adapter |
| `app/ai/mock_responses.py` | Accept SupervisorState, return world_model_updates |
| `app/main.py` | Register blobs route conditionally |

---

## 7. Verification Checklist

### 7.1 Upload Flow
- [ ] Upload image → receive upload_id, URL, thumbnail, expiry
- [ ] Redis contains `upload:{id}` hash with file_hash field
- [ ] Redis contains `img_analysis:{hash}` with stub result (immediate)
- [ ] File accessible at returned URL

### 7.2 Single-Turn Conversation
- [ ] Anonymous user creates conversation, sends message with image
- [ ] Receives HTTP 202 within 200ms
- [ ] WebSocket receives: thinking → tool_call → tool_result → tokens → complete
- [ ] Assistant message in DB has status=completed, non-empty content
- [ ] Recommendation rows linked to assistant message
- [ ] `conversations.world_model` is non-null with current_recommendation
- [ ] Attachment has correct file_url (not placeholder), file_hash, analysis

### 7.3 Multi-Turn Continuity
- [ ] Send second message referencing plant from turn 1
- [ ] Context assembler loads world_model, detects `has_existing_session=True`
- [ ] `turn_signals.references_prior_result=True` for plant name match
- [ ] World model updated after turn 2

### 7.4 Rate Limiting
- [ ] Anonymous 3rd message (past ANON_CHAT_LIMIT=2) returns HTTP 429
- [ ] Free user exceeding FREE_DAILY_LIMIT returns 429 with reset_at

### 7.5 Storage Backends
- [ ] STORAGE_TYPE=local → files at /uploads/...
- [ ] STORAGE_TYPE=mysql → files at /api/v1/blobs/{hash}
- [ ] STORAGE_TYPE=s3 → files at S3 or CDN URLs

### 7.6 Sub-Phase 2 Readiness
- [ ] SupervisorState dataclass fully defined in app/ai/state.py
- [ ] World model JSON uses exact schema from Section 4.2
- [ ] `AI_MOCK_MODE=False` raises NotImplementedError with clear message
- [ ] All new files in specified locations

---

## 8. Out of Scope (Sub-Phase 1)

- LangGraph supervisor (Sub-Phase 2)
- Real intent classification via LLM
- Real plant search with vector similarity
- Image inpainting / visual placement rendering
- Real design engine / spatial analysis
- Celery task queue (use FastAPI BackgroundTasks)
- Email authentication
- Payment / subscription management
- Admin panel

---

**End of Document**

*This PRD v2.0 extends the FloraMind Backend v1.0 with Sub-Phase 1 requirements.*
