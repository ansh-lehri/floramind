# PlantGenie Backend - Complete Architecture & Design Document

## Table of Contents
1. [Product Overview](#1-product-overview)
2. [System Architecture](#2-system-architecture)
3. [Technology Stack](#3-technology-stack)
4. [Database Design](#4-database-design)
5. [API Design](#5-api-design)
6. [Real-Time Streaming](#6-real-time-streaming)
7. [AI Integration](#7-ai-integration)
8. [Authentication & Security](#8-authentication--security)
9. [File Storage](#9-file-storage)
10. [Error Handling](#10-error-handling)
11. [Directory Structure](#11-directory-structure)
12. [Deployment](#12-deployment)

---

## 1. Product Overview

### 1.1 What is PlantGenie?
An AI-powered plant recommendation and aesthetic placement platform.

### 1.2 User Interaction Modes
| Mode | Description |
|------|-------------|
| Chat only | User describes requirements via text |
| Image + Chat | User uploads space photo with text context |

### 1.3 Six Intents

| # | Intent | User Goal | Engines |
|---|--------|-----------|---------|
| 1 | Recommend | "Which plants for my space?" | A |
| 2 | Recommend + Place | "Which plants and where?" | A → C |
| 3 | Validate | "Is this plant okay here?" | B |
| 4 | Placement | "Where to put these plants?" | C |
| 5 | Styling | "Make it aesthetic" | LLM Creative |
| 6 | Q&A | "How do I care for X?" | LLM Knowledge |

### 1.4 Three Engines
- **Engine A (Search)**: Retrieves and ranks plants from database
- **Engine B (Judge)**: Validates plant/placement choices
- **Engine C (Architect)**: Generates placement layouts

---

## 2. System Architecture

### 2.1 High-Level Diagram

```
                    ┌──────────────────────────────────────┐
                    │            React Frontend             │
                    │  - Chat UI    - Image Upload          │
                    │  - Thread View - Real-time Updates    │
                    └──────────────────┬───────────────────┘
                                       │
                    ┌──────────────────▼───────────────────┐
                    │          Load Balancer (nginx)        │
                    │     - SSL termination                 │
                    │     - WebSocket upgrade               │
                    └──────────────────┬───────────────────┘
                                       │
         ┌─────────────────────────────┼─────────────────────────────┐
         │                             │                             │
         ▼                             ▼                             ▼
┌─────────────────┐          ┌─────────────────┐          ┌─────────────────┐
│  FastAPI Pod 1  │          │  FastAPI Pod 2  │          │  FastAPI Pod N  │
│  - REST API     │          │  - REST API     │          │  - REST API     │
│  - WebSocket    │          │  - WebSocket    │          │  - WebSocket    │
└────────┬────────┘          └────────┬────────┘          └────────┬────────┘
         │                             │                             │
         └─────────────────────────────┼─────────────────────────────┘
                                       │
         ┌─────────────────────────────┼─────────────────────────────┐
         │                             │                             │
         ▼                             ▼                             ▼
┌─────────────────┐          ┌─────────────────┐          ┌─────────────────┐
│      MySQL      │          │      Redis      │          │   S3 / MinIO    │
│   (Primary DB)  │          │ (Cache/PubSub)  │          │  (File Store)   │
└─────────────────┘          └─────────────────┘          └─────────────────┘
```

### 2.2 Request Flow

```
User sends message
        │
        ▼
┌───────────────────┐
│ POST /messages    │
│ (REST endpoint)   │
└────────┬──────────┘
         │
         ▼
┌───────────────────┐
│ Create message    │
│ (status: pending) │
└────────┬──────────┘
         │
         ▼
┌───────────────────┐      ┌───────────────────┐
│ Return 202        │      │ Start background  │
│ Accepted          │      │ task OR in-proc   │
└───────────────────┘      └────────┬──────────┘
                                    │
                                    ▼
                           ┌───────────────────┐
                           │ Intent Classifier │
                           └────────┬──────────┘
                                    │
                                    ▼
                           ┌───────────────────┐
                           │  Engine Router    │
                           └────────┬──────────┘
                                    │
              ┌─────────────────────┼─────────────────────┐
              ▼                     ▼                     ▼
        ┌──────────┐          ┌──────────┐          ┌──────────┐
        │ Engine A │          │ Engine B │          │ Engine C │
        └────┬─────┘          └────┬─────┘          └────┬─────┘
              │                     │                     │
              └─────────────────────┼─────────────────────┘
                                    │
                                    ▼
                           ┌───────────────────┐
                           │  LLM Response     │
                           │  Generation       │
                           └────────┬──────────┘
                                    │
                                    ▼
                           ┌───────────────────┐
                           │  Stream Manager   │
                           │  → Redis PubSub   │
                           │  → WebSocket      │
                           └───────────────────┘
```

---

## 3. Technology Stack

| Layer | Technology | Version | Purpose |
|-------|------------|---------|---------|
| Framework | FastAPI | 0.109+ | Async API, WebSocket |
| ASGI Server | Uvicorn | 0.27+ | Production server |
| Database | MySQL | 8.0 | Primary data store |
| ORM | SQLAlchemy | 2.0+ | Async ORM |
| Migrations | Alembic | 1.13+ | Schema migrations |
| Cache | Redis | 7+ | Cache, PubSub |
| Task Queue | Celery | 5.3+ | Background jobs |
| AI | LangGraph | 0.0.40+ | Agent orchestration |
| Auth | Authlib | 1.3+ | OAuth2/SSO (Google) |
| JWT | python-jose | 3.3+ | JWT tokens |
| Validation | Pydantic | 2.5+ | Schema validation |
| Storage | boto3 | 1.34+ | S3 file storage |

### 3.1 Technology Explanations

#### FastAPI (Framework)
**Why:** Python's fastest async web framework with native WebSocket support.
- **Async/await**: Non-blocking I/O for handling many concurrent WebSocket connections
- **Auto OpenAPI docs**: Built-in Swagger/ReDoc documentation
- **Type hints**: Pydantic integration for automatic request validation
- **WebSocket native**: First-class support for real-time streaming
- **Dependency injection**: Clean service layer architecture

#### Uvicorn (ASGI Server)
**Why:** High-performance ASGI server to run FastAPI in production.
- **ASGI protocol**: Async Server Gateway Interface (vs WSGI which is sync)
- **HTTP/2 support**: Multiplexed connections
- **WebSocket handling**: Native protocol support
- **Hot reload**: Development convenience with `--reload`

#### MySQL (Database)
**Why:** User requirement. Reliable RDBMS with ACID compliance.
- **JSON columns**: Flexible schema for metadata without migrations
- **Full-text search**: Native plant catalog search
- **InnoDB**: Row-level locking, foreign keys, transactions
- **Read replicas**: Horizontal read scaling

#### SQLAlchemy 2.0 (ORM)
**Why:** Python's most mature ORM with async support.
- **Async engine**: `asyncio` native with `aiomysql` driver
- **Type annotations**: Better IDE support with 2.0 style
- **Query builder**: Flexible, composable queries
- **Relationship loading**: Eager/lazy loading control

#### Alembic (Migrations)
**Why:** Standard migration tool for SQLAlchemy.
- **Version control**: Track schema changes in git
- **Up/down migrations**: Rollback capability
- **Auto-generation**: Detect model changes automatically

#### Redis (Cache/PubSub)
**Why:** In-memory data store for real-time features.
- **WebSocket PubSub**: Broadcast events across multiple API instances
- **Rate limiting**: Atomic counters with TTL
- **Session cache**: Fast user session lookups
- **Anonymous tokens**: Track guest usage without DB writes

#### Celery (Task Queue)
**Why:** Distributed task queue for background AI processing.
- **Async tasks**: Offload long AI operations
- **Retry logic**: Automatic retry with backoff
- **Monitoring**: Flower dashboard for task visibility
- **Priority queues**: VIP users can get faster processing

#### LangGraph (AI)
**Why:** LangChain's graph-based agent orchestration.
- **State machines**: Model complex AI workflows
- **Branching**: Conditional routing between engines
- **Callbacks**: Native streaming support
- **Checkpointing**: Resume interrupted operations

#### Authlib (OAuth2/SSO)
**Why:** Industry-standard OAuth2 library for Google SSO.
- **OAuth2 client**: Google, GitHub, Apple login
- **OIDC support**: OpenID Connect for identity
- **Token handling**: Automatic refresh, validation

#### python-jose (JWT)
**Why:** JWT token creation and validation.
- **Compact tokens**: Stateless authentication
- **Claims**: User ID, type, expiration embedded
- **Signing**: HS256/RS256 algorithms

#### Pydantic (Validation)
**Why:** Data validation and serialization.
- **Type coercion**: Automatic type conversion
- **Error messages**: Clear validation errors
- **JSON Schema**: Auto-generate OpenAPI schemas

#### boto3 (Storage)
**Why:** AWS SDK for S3-compatible storage.
- **S3 API**: Works with AWS S3, MinIO, DigitalOcean Spaces
- **Presigned URLs**: Temporary download links
- **Multipart uploads**: Large file handling

---

## 4. Database Design

### 4.1 Entity Relationship

```
users ─────────< conversations ─────────< messages ─────────< attachments
                                              │
                                              ├──────────< message_events
                                              │
                                              └──────────< recommendations ───> plants
```

### 4.2 Table: users

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | VARCHAR(36) | PK | UUID |
| email | VARCHAR(255) | UNIQUE, NOT NULL | Login email |
| password_hash | VARCHAR(255) | NOT NULL | Bcrypt hash |
| name | VARCHAR(100) | | Display name |
| avatar_url | VARCHAR(500) | | Profile picture |
| preferences | JSON | | User settings |
| is_active | BOOLEAN | DEFAULT TRUE | Account status |
| created_at | TIMESTAMP | DEFAULT NOW | |
| updated_at | TIMESTAMP | ON UPDATE NOW | |

```sql
CREATE TABLE users (
    id VARCHAR(36) PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    name VARCHAR(100),
    avatar_url VARCHAR(500),
    preferences JSON,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

### 4.3 Table: conversations

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | VARCHAR(36) | PK | UUID |
| user_id | VARCHAR(36) | FK → users | Owner |
| title | VARCHAR(255) | | Auto-generated or user-set |
| summary | TEXT | | AI-generated summary |
| thumbnail_url | VARCHAR(500) | | First image in thread |
| is_archived | BOOLEAN | DEFAULT FALSE | Soft delete |
| created_at | TIMESTAMP | | |
| updated_at | TIMESTAMP | | |

```sql
CREATE TABLE conversations (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL,
    title VARCHAR(255),
    summary TEXT,
    thumbnail_url VARCHAR(500),
    is_archived BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_user (user_id),
    INDEX idx_updated (updated_at DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

### 4.4 Table: messages

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | VARCHAR(36) | PK | UUID |
| conversation_id | VARCHAR(36) | FK | Parent conversation |
| parent_message_id | VARCHAR(36) | FK, NULL | For threading |
| role | ENUM | | user/assistant/system |
| content | TEXT | | Message text |
| content_type | ENUM | | text/mixed/image_only |
| intent | ENUM | NULL | Classified intent |
| intent_confidence | FLOAT | NULL | Classification score |
| status | ENUM | | pending/processing/completed/failed |
| metadata | JSON | | tokens, model, timing |
| created_at | TIMESTAMP | | |

```sql
CREATE TABLE messages (
    id VARCHAR(36) PRIMARY KEY,
    conversation_id VARCHAR(36) NOT NULL,
    parent_message_id VARCHAR(36),
    role ENUM('user', 'assistant', 'system') NOT NULL,
    content TEXT,
    content_type ENUM('text', 'mixed', 'image_only') DEFAULT 'text',
    intent ENUM('recommend', 'recommend_place', 'validate', 'placement', 'styling', 'qa', 'unknown'),
    intent_confidence FLOAT,
    status ENUM('pending', 'processing', 'completed', 'failed') DEFAULT 'completed',
    metadata JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    FOREIGN KEY (parent_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    INDEX idx_conversation (conversation_id),
    INDEX idx_status (status),
    INDEX idx_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

### 4.5 Table: attachments

| Column | Type | Description |
|--------|------|-------------|
| id | VARCHAR(36) | PK |
| message_id | VARCHAR(36) | FK |
| file_type | ENUM | image/document |
| mime_type | VARCHAR(100) | image/jpeg, etc |
| original_filename | VARCHAR(255) | |
| file_url | VARCHAR(500) | S3/storage URL |
| thumbnail_url | VARCHAR(500) | Resized preview |
| file_size | INT | Bytes |
| dimensions | JSON | {width, height} |
| analysis | JSON | AI analysis results |
| created_at | TIMESTAMP | |

```sql
CREATE TABLE attachments (
    id VARCHAR(36) PRIMARY KEY,
    message_id VARCHAR(36) NOT NULL,
    file_type ENUM('image', 'document') NOT NULL,
    mime_type VARCHAR(100),
    original_filename VARCHAR(255),
    file_url VARCHAR(500) NOT NULL,
    thumbnail_url VARCHAR(500),
    file_size INT,
    dimensions JSON,
    analysis JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
    INDEX idx_message (message_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

### 4.6 Table: message_events

Purpose: Store all streaming events for replay/debugging.

| Column | Type | Description |
|--------|------|-------------|
| id | VARCHAR(36) | PK |
| message_id | VARCHAR(36) | FK |
| event_type | ENUM | thinking/tool_call/tool_result/token/error/complete |
| event_data | JSON | Event payload |
| sequence | INT | Order within message |
| created_at | TIMESTAMP(6) | Microsecond precision |

```sql
CREATE TABLE message_events (
    id VARCHAR(36) PRIMARY KEY,
    message_id VARCHAR(36) NOT NULL,
    event_type ENUM('thinking', 'tool_call', 'tool_result', 'token', 'error', 'complete') NOT NULL,
    event_data JSON NOT NULL,
    sequence INT NOT NULL,
    created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6),
    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
    INDEX idx_message_seq (message_id, sequence)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

### 4.7 Table: plants

| Column | Type | Description |
|--------|------|-------------|
| id | VARCHAR(36) | PK |
| common_name | VARCHAR(100) | "Snake Plant" |
| scientific_name | VARCHAR(150) | "Sansevieria" |
| care_level | ENUM | easy/moderate/expert |
| light_needs | ENUM | low/medium/bright_indirect/direct |
| water_needs | ENUM | low/moderate/high |
| humidity | ENUM | low/moderate/high |
| temp_range | JSON | {min, max} |
| toxicity | JSON | {pets, children, details} |
| size_category | ENUM | small/medium/large/xlarge |
| growth_rate | ENUM | slow/moderate/fast |
| image_url | VARCHAR(500) | |
| description | TEXT | |
| care_instructions | TEXT | |
| metadata | JSON | Additional attrs |
| embedding | BLOB | Vector for search |

```sql
CREATE TABLE plants (
    id VARCHAR(36) PRIMARY KEY,
    common_name VARCHAR(100) NOT NULL,
    scientific_name VARCHAR(150),
    care_level ENUM('easy', 'moderate', 'expert') NOT NULL,
    light_needs ENUM('low', 'medium', 'bright_indirect', 'direct') NOT NULL,
    water_needs ENUM('low', 'moderate', 'high') NOT NULL,
    humidity ENUM('low', 'moderate', 'high'),
    temp_range JSON,
    toxicity JSON,
    size_category ENUM('small', 'medium', 'large', 'xlarge'),
    growth_rate ENUM('slow', 'moderate', 'fast'),
    image_url VARCHAR(500),
    description TEXT,
    care_instructions TEXT,
    metadata JSON,
    embedding BLOB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FULLTEXT INDEX idx_search (common_name, scientific_name, description),
    INDEX idx_care (care_level),
    INDEX idx_light (light_needs)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

### 4.8 Table: recommendations

| Column | Type | Description |
|--------|------|-------------|
| id | VARCHAR(36) | PK |
| message_id | VARCHAR(36) | FK |
| plant_id | VARCHAR(36) | FK |
| rank_position | INT | 1, 2, 3... |
| confidence | FLOAT | 0.0-1.0 |
| reasoning | TEXT | Why recommended |
| placement_zone | VARCHAR(100) | near_window, corner |
| placement_details | JSON | {x, y, notes} |

```sql
CREATE TABLE recommendations (
    id VARCHAR(36) PRIMARY KEY,
    message_id VARCHAR(36) NOT NULL,
    plant_id VARCHAR(36) NOT NULL,
    rank_position INT NOT NULL,
    confidence FLOAT,
    reasoning TEXT,
    placement_zone VARCHAR(100),
    placement_details JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
    FOREIGN KEY (plant_id) REFERENCES plants(id),
    INDEX idx_message (message_id),
    UNIQUE KEY unique_msg_plant (message_id, plant_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

---

## 5. API Design

### 5.1 Base URL & Versioning
```
Base: /api/v1
Format: JSON
Auth: Bearer JWT in Authorization header
```

### 5.2 Authentication Endpoints

#### GET /api/v1/auth/google
Initiate Google OAuth login.

**Response (302):** Redirects to Google OAuth consent screen.

---

#### GET /api/v1/auth/google/callback
Handle Google OAuth callback (called by Google).

**Query params:**
- `code`: Authorization code from Google
- `state`: CSRF token

**Response (302):** Redirects to frontend with tokens:
```
{frontend_url}/auth/callback?access_token=eyJ...&refresh_token=eyJ...
```

---

#### POST /api/v1/auth/refresh
Refresh access token.

**Request:**
```json
{
  "refresh_token": "eyJ..."
}
```

**Response (200):**
```json
{
  "access_token": "eyJ...",
  "expires_in": 1800
}
```

---

#### POST /api/v1/auth/logout
Logout user (invalidate refresh token).

**Headers:** `Authorization: Bearer {token}`

**Response (200):**
```json
{
  "message": "Logged out successfully"
}
```

---

#### GET /api/v1/auth/me
Get current user (works for both authenticated and anonymous).

**Headers:** `Authorization: Bearer {token}` (optional)

**Response (200) - Authenticated:**
```json
{
  "id": "usr_abc123",
  "email": "user@example.com",
  "name": "John Doe",
  "avatar_url": "https://lh3.googleusercontent.com/...",
  "tier": "free",
  "auth_provider": "google",
  "usage": {
    "chats_today": 2,
    "daily_limit": 5,
    "remaining": 3,
    "reset_at": "2024-01-16T00:00:00Z"
  },
  "created_at": "2024-01-15T10:00:00Z"
}
```

**Response (200) - Anonymous:**
```json
{
  "is_anonymous": true,
  "usage": {
    "chats_used": 1,
    "limit": 2,
    "remaining": 1
  },
  "signup_prompt": {
    "message": "Sign up to save your chats and get 5 free chats per day!",
    "url": "/signup"
  }
}
```

---

#### GET /api/v1/auth/usage
Get current usage limits and remaining quota.

**Response (200):**
```json
{
  "tier": "free",
  "daily_limit": 5,
  "chats_today": 3,
  "remaining": 2,
  "reset_at": "2024-01-16T00:00:00Z",
  "features": {
    "history_retention": true,
    "image_uploads": true,
    "priority_processing": false
  }
}
```

---

### 5.3 Conversation Endpoints

#### GET /api/v1/conversations
List user's conversations (paginated).

**Query params:**
- `page` (int, default: 1)
- `limit` (int, default: 20, max: 100)
- `archived` (bool, default: false)

**Response (200):**
```json
{
  "items": [
    {
      "id": "conv_xyz789",
      "title": "Living room plants",
      "summary": "Discussed low-light plants for corner...",
      "thumbnail_url": "https://s3.../thumb_123.jpg",
      "message_count": 12,
      "last_message_at": "2024-01-15T14:30:00Z",
      "created_at": "2024-01-15T10:00:00Z"
    }
  ],
  "total": 45,
  "page": 1,
  "pages": 3
}
```

---

#### POST /api/v1/conversations
Create new conversation.

**Request:**
```json
{
  "title": "My new space"  // optional
}
```

**Response (201):**
```json
{
  "id": "conv_new123",
  "title": "My new space",
  "created_at": "2024-01-15T15:00:00Z"
}
```

---

#### GET /api/v1/conversations/{id}
Get conversation with recent messages.

**Response (200):**
```json
{
  "id": "conv_xyz789",
  "title": "Living room plants",
  "summary": "...",
  "thumbnail_url": "...",
  "created_at": "2024-01-15T10:00:00Z",
  "messages": [
    {
      "id": "msg_001",
      "role": "user",
      "content": "What plants work in low light?",
      "attachments": [],
      "created_at": "2024-01-15T10:01:00Z"
    },
    {
      "id": "msg_002",
      "role": "assistant",
      "content": "For low-light spaces, I recommend...",
      "intent": "recommend",
      "recommendations": [...],
      "attachments": [],
      "created_at": "2024-01-15T10:01:05Z"
    }
  ]
}
```

---

#### PATCH /api/v1/conversations/{id}
Update conversation.

**Request:**
```json
{
  "title": "Updated title",
  "is_archived": true
}
```

**Response (200):** Updated conversation object.

---

#### DELETE /api/v1/conversations/{id}
Delete conversation (permanent).

**Response (204):** No content.

---

### 5.4 Message Endpoints

#### POST /api/v1/conversations/{id}/messages
Send a message (triggers AI processing).

**Request:**
```json
{
  "content": "What plants would work in this corner?",
  "attachments": [
    {
      "upload_id": "upl_abc123",
      "type": "image"
    }
  ],
  "preferences": {
    "pet_friendly": true,
    "low_maintenance": true,
    "max_budget": 50
  }
}
```

**Response (202 Accepted):**
```json
{
  "message_id": "msg_new456",
  "status": "processing",
  "stream_url": "wss://api.plantgenie.com/ws/stream/conv_xyz789"
}
```

Note: Actual response delivered via WebSocket.

---

#### GET /api/v1/conversations/{id}/messages
Get paginated messages.

**Query params:**
- `before` (message_id): Get messages before this ID
- `after` (message_id): Get messages after this ID
- `limit` (int, default: 50)

**Response (200):**
```json
{
  "items": [...messages...],
  "has_more": true
}
```

---

#### GET /api/v1/messages/{id}
Get single message with full details.

**Response (200):**
```json
{
  "id": "msg_002",
  "conversation_id": "conv_xyz789",
  "role": "assistant",
  "content": "Based on your space analysis...",
  "content_type": "mixed",
  "intent": "recommend_place",
  "intent_confidence": 0.94,
  "status": "completed",
  "attachments": [
    {
      "id": "att_001",
      "type": "image",
      "url": "https://s3.../room.jpg",
      "thumbnail_url": "https://s3.../room_thumb.jpg",
      "analysis": {
        "lighting": "low",
        "space_type": "living_room",
        "detected_objects": ["sofa", "window", "bookshelf"]
      }
    }
  ],
  "recommendations": [
    {
      "plant_id": "plt_001",
      "common_name": "Snake Plant",
      "scientific_name": "Sansevieria trifasciata",
      "image_url": "https://s3.../snake_plant.jpg",
      "care_level": "easy",
      "confidence": 0.92,
      "reasoning": "Thrives in low light, pet-safe, minimal watering",
      "placement_zone": "corner_left",
      "placement_details": {
        "distance_from_window": "far",
        "notes": "Place on floor or low stand"
      }
    }
  ],
  "metadata": {
    "model": "gpt-4-turbo",
    "tokens_used": 1250,
    "processing_time_ms": 3420,
    "engines_used": ["search_recommend", "placement"]
  },
  "created_at": "2024-01-15T10:01:05Z"
}
```

---

#### GET /api/v1/messages/{id}/events
Get streaming events for message (for replay).

**Response (200):**
```json
{
  "message_id": "msg_002",
  "events": [
    {"type": "thinking", "data": {"stage": "understanding"}, "sequence": 1},
    {"type": "tool_call", "data": {"tool": "analyze_image"}, "sequence": 2},
    {"type": "tool_result", "data": {"result": {...}}, "sequence": 3},
    {"type": "token", "data": {"content": "Based"}, "sequence": 4},
    ...
    {"type": "complete", "data": {...}, "sequence": 156}
  ]
}
```

---

### 5.5 Upload Endpoints

#### POST /api/v1/uploads
Upload a file (image).

**Request:** `multipart/form-data`
- `file`: The image file
- `type`: "image" (optional, auto-detected)

**Response (201):**
```json
{
  "id": "upl_abc123",
  "url": "https://s3.../uploads/abc123.jpg",
  "thumbnail_url": "https://s3.../uploads/abc123_thumb.jpg",
  "mime_type": "image/jpeg",
  "file_size": 245678,
  "dimensions": {"width": 1920, "height": 1080},
  "expires_at": "2024-01-15T16:00:00Z"
}
```

Note: Uploads expire if not attached to a message within 1 hour.

---

#### GET /api/v1/uploads/{id}
Get upload status/metadata.

**Response (200):** Upload object.

---

#### DELETE /api/v1/uploads/{id}
Delete an upload.

**Response (204):** No content.

---

### 5.6 Plant Catalog Endpoints

#### GET /api/v1/plants
Search/filter plants.

**Query params:**
- `q` (string): Search query
- `care_level` (enum): easy/moderate/expert
- `light_needs` (enum): low/medium/bright_indirect/direct
- `pet_safe` (bool): Filter toxic plants
- `size` (enum): small/medium/large/xlarge
- `page`, `limit`: Pagination

**Response (200):**
```json
{
  "items": [
    {
      "id": "plt_001",
      "common_name": "Snake Plant",
      "scientific_name": "Sansevieria trifasciata",
      "image_url": "...",
      "care_level": "easy",
      "light_needs": "low",
      "water_needs": "low",
      "toxicity": {"pets": false, "children": false}
    }
  ],
  "total": 156,
  "page": 1
}
```

---

#### GET /api/v1/plants/{id}
Get plant details.

**Response (200):** Full plant object with care instructions.

---

### 5.7 Error Response Format

All errors follow this structure:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Invalid request data",
    "details": [
      {"field": "email", "message": "Invalid email format"}
    ]
  },
  "request_id": "req_abc123"
}
```

**Error Codes:**
| Code | HTTP Status | Description |
|------|-------------|-------------|
| VALIDATION_ERROR | 400 | Invalid request data |
| UNAUTHORIZED | 401 | Missing/invalid auth |
| FORBIDDEN | 403 | No permission |
| NOT_FOUND | 404 | Resource not found |
| CONFLICT | 409 | Resource conflict |
| RATE_LIMITED | 429 | Too many requests |
| INTERNAL_ERROR | 500 | Server error |

---

## 6. Real-Time Streaming

### 6.1 WebSocket Connection

**Endpoint:** `wss://api.plantgenie.com/ws/stream/{conversation_id}`

**Connection:**
```javascript
const ws = new WebSocket(
  `wss://api.plantgenie.com/ws/stream/${conversationId}?token=${accessToken}`
);
```

**Authentication:**
- Token passed as query param
- Validated on connection
- Connection closed if invalid

### 6.2 Event Types

#### thinking
AI is processing.

```json
{
  "type": "thinking",
  "message_id": "msg_abc123",
  "data": {
    "stage": "analyzing_image",
    "content": "Analyzing your space..."
  },
  "timestamp": "2024-01-15T10:30:00.123Z"
}
```

Stages:
- `understanding`: Parsing user request
- `classifying_intent`: Determining intent
- `analyzing_image`: Processing uploaded image
- `searching_plants`: Querying plant database
- `generating_placement`: Creating layout
- `generating_response`: Writing response

---

#### tool_call
Engine/tool being invoked.

```json
{
  "type": "tool_call",
  "message_id": "msg_abc123",
  "data": {
    "tool": "search_plants",
    "input": {
      "light": "low",
      "pet_safe": true,
      "limit": 10
    }
  },
  "timestamp": "2024-01-15T10:30:01.456Z"
}
```

---

#### tool_result
Tool returned result.

```json
{
  "type": "tool_result",
  "message_id": "msg_abc123",
  "data": {
    "tool": "search_plants",
    "result": {
      "count": 5,
      "preview": ["Snake Plant", "Pothos", "ZZ Plant"]
    }
  },
  "timestamp": "2024-01-15T10:30:02.789Z"
}
```

---

#### token
Streaming text token.

```json
{
  "type": "token",
  "message_id": "msg_abc123",
  "data": {
    "content": "Based on",
    "index": 0
  },
  "timestamp": "2024-01-15T10:30:03.000Z"
}
```

---

#### complete
Processing complete.

```json
{
  "type": "complete",
  "message_id": "msg_abc123",
  "data": {
    "content": "Based on your space analysis, I recommend...",
    "intent": "recommend_place",
    "recommendations": [
      {
        "plant_id": "plt_001",
        "common_name": "Snake Plant",
        "confidence": 0.92,
        "placement_zone": "corner_left"
      }
    ],
    "attachments": [
      {
        "type": "generated_placement",
        "url": "https://s3.../placement_123.png"
      }
    ]
  },
  "timestamp": "2024-01-15T10:30:10.000Z"
}
```

---

#### error
Processing failed.

```json
{
  "type": "error",
  "message_id": "msg_abc123",
  "data": {
    "code": "PROCESSING_TIMEOUT",
    "message": "Request took too long. Please try again.",
    "recoverable": true
  },
  "timestamp": "2024-01-15T10:30:30.000Z"
}
```

---

### 6.3 Client Reconnection

When client reconnects, it can request missed events:

```javascript
// On reconnect
ws.send(JSON.stringify({
  type: "replay",
  last_event_id: "evt_123",
  last_sequence: 45
}));
```

Server replays events from database.

---

### 6.4 Multi-Instance Support (Redis PubSub)

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│ FastAPI #1  │     │ FastAPI #2  │     │ FastAPI #3  │
│ (WebSocket) │     │ (WebSocket) │     │ (AI Worker) │
└──────┬──────┘     └──────┬──────┘     └──────┬──────┘
       │                   │                   │
       └───────────────────┼───────────────────┘
                           │
                    ┌──────▼──────┐
                    │    Redis    │
                    │   PubSub    │
                    │             │
                    │ conv:{id}   │ ← AI worker publishes events
                    └─────────────┘
                           │
       ┌───────────────────┼───────────────────┐
       ▼                   ▼                   ▼
   Client A            Client B            Client C
   (on Pod 1)          (on Pod 2)          (on Pod 1)
```

---

## 7. AI Integration

### 7.1 Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      AI Orchestrator                         │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│   ┌────────────────┐                                        │
│   │ Intent         │ ─── classifies user message            │
│   │ Classifier     │                                        │
│   └───────┬────────┘                                        │
│           │                                                  │
│           ▼                                                  │
│   ┌────────────────┐                                        │
│   │ Engine Router  │ ─── routes to appropriate engine(s)    │
│   └───────┬────────┘                                        │
│           │                                                  │
│     ┌─────┴─────┬─────────────┐                             │
│     ▼           ▼             ▼                             │
│ ┌────────┐ ┌────────┐   ┌────────┐                         │
│ │Engine A│ │Engine B│   │Engine C│                         │
│ │Search  │ │Validate│   │Place   │                         │
│ └────────┘ └────────┘   └────────┘                         │
│     │           │             │                             │
│     └───────────┴─────────────┘                             │
│                 │                                            │
│                 ▼                                            │
│   ┌────────────────────┐                                    │
│   │ Response Generator │ ─── LLM with streaming             │
│   └────────────────────┘                                    │
│                                                              │
│   ┌────────────────────┐                                    │
│   │ Streaming Callback │ ─── emits events to WebSocket      │
│   └────────────────────┘                                    │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

### 7.2 Intent Classifier

**Rule-based patterns (fast path):**

| Pattern | Intent |
|---------|--------|
| "how do i", "how to", "what is" (no image) | qa |
| "is this okay", "will this work", "suitable" | validate |
| "where should i put", "arrange these" | placement |
| "make it look", "aesthetic", "style" | styling |
| image + request | recommend_place |
| text-only plant request | recommend |

**LLM fallback:**
```python
CLASSIFICATION_PROMPT = """
Classify the user message into one of these intents:
- recommend: User wants plant suggestions
- recommend_place: User wants plants AND placement layout
- validate: User asks if a plant/setup is suitable
- placement: User has plants, wants arrangement help
- styling: User wants aesthetic/design advice
- qa: User has a knowledge question

User message: {content}
Has image: {has_image}

Respond with JSON: {"intent": "...", "confidence": 0.0-1.0}
"""
```

### 7.3 Engine Interfaces

```python
class BaseEngine(ABC):
    name: str

    @abstractmethod
    async def process(
        self,
        content: str,
        attachments: List[Attachment],
        context: ConversationContext,
        callback: StreamingCallback
    ) -> EngineResult:
        pass

# Engine A: Search & Recommend
class SearchEngine(BaseEngine):
    name = "search_recommend"

    async def process(self, content, attachments, context, callback):
        # 1. Extract constraints from user message
        constraints = await self.extract_constraints(content)

        # 2. Analyze image if present
        if attachments:
            await callback.emit("tool_call", {"tool": "analyze_image"})
            analysis = await self.analyze_image(attachments[0])
            await callback.emit("tool_result", {"result": analysis})
            constraints.update(analysis.inferred_constraints)

        # 3. Search plant database
        await callback.emit("tool_call", {"tool": "search_plants"})
        plants = await self.search_plants(constraints)
        await callback.emit("tool_result", {"result": f"Found {len(plants)} plants"})

        # 4. Rank by relevance
        ranked = await self.rank_plants(plants, context)

        return EngineResult(plants=ranked, constraints=constraints)

# Engine B: Validator
class ValidatorEngine(BaseEngine):
    name = "validator"

    async def process(self, content, attachments, context, callback):
        # Extract what user is validating
        subject = await self.extract_validation_subject(content, attachments)

        # Run validation checks
        await callback.emit("tool_call", {"tool": "validate_plant_fit"})
        result = await self.validate(subject)
        await callback.emit("tool_result", {"result": result.summary})

        return EngineResult(validation=result)

# Engine C: Placement Architect
class PlacementEngine(BaseEngine):
    name = "placement"

    async def process(self, content, attachments, context, callback):
        # Get space analysis
        space = await self.analyze_space(attachments[0]) if attachments else None

        # Get plants (from context or Engine A output)
        plants = context.get("plants") or await self.extract_plants(content)

        # Generate placement
        await callback.emit("tool_call", {"tool": "generate_placement"})
        placement = await self.generate_placement(space, plants)
        await callback.emit("tool_result", {"result": placement.summary})

        return EngineResult(placement=placement)
```

### 7.4 Streaming Callback Handler

```python
class StreamingCallback:
    def __init__(self, stream_manager, message_id, conversation_id):
        self.stream_manager = stream_manager
        self.message_id = message_id
        self.conversation_id = conversation_id
        self.sequence = 0

    async def emit(self, event_type: str, data: dict):
        self.sequence += 1
        event = {
            "type": event_type,
            "message_id": self.message_id,
            "data": data,
            "sequence": self.sequence,
            "timestamp": datetime.utcnow().isoformat()
        }

        # Broadcast to WebSocket clients via Redis
        await self.stream_manager.broadcast(self.conversation_id, event)

        # Persist for replay
        await self.stream_manager.persist(self.message_id, event)

    async def emit_token(self, token: str):
        await self.emit("token", {"content": token})

    async def emit_thinking(self, stage: str, content: str):
        await self.emit("thinking", {"stage": stage, "content": content})
```

### 7.5 LangGraph Integration

```python
from langgraph.graph import StateGraph
from langchain.callbacks import BaseCallbackHandler

class PlantGenieGraph:
    def __init__(self, engines, llm):
        self.graph = self._build_graph(engines, llm)

    def _build_graph(self, engines, llm):
        workflow = StateGraph(AgentState)

        # Add nodes
        workflow.add_node("classify", self.classify_intent)
        workflow.add_node("engine_a", engines["search"].process)
        workflow.add_node("engine_b", engines["validate"].process)
        workflow.add_node("engine_c", engines["place"].process)
        workflow.add_node("generate", self.generate_response)

        # Add edges based on intent
        workflow.add_conditional_edges(
            "classify",
            self.route_to_engine,
            {
                "recommend": "engine_a",
                "recommend_place": "engine_a",  # then to C
                "validate": "engine_b",
                "placement": "engine_c",
                "styling": "generate",
                "qa": "generate"
            }
        )

        # Chain A → C for recommend_place
        workflow.add_conditional_edges(
            "engine_a",
            lambda s: "engine_c" if s["intent"] == "recommend_place" else "generate"
        )

        workflow.add_edge("engine_b", "generate")
        workflow.add_edge("engine_c", "generate")

        return workflow.compile()

    async def run(self, message, callback):
        config = {"callbacks": [LangGraphStreamingHandler(callback)]}
        result = await self.graph.ainvoke(
            {"message": message},
            config=config
        )
        return result

class LangGraphStreamingHandler(BaseCallbackHandler):
    """Bridges LangGraph callbacks to our streaming system."""

    def __init__(self, callback: StreamingCallback):
        self.callback = callback

    async def on_llm_start(self, *args, **kwargs):
        await self.callback.emit_thinking("generating_response", "Writing response...")

    async def on_llm_new_token(self, token: str, **kwargs):
        await self.callback.emit_token(token)

    async def on_tool_start(self, serialized, input_str, **kwargs):
        await self.callback.emit("tool_call", {
            "tool": serialized.get("name"),
            "input": input_str
        })

    async def on_tool_end(self, output, **kwargs):
        await self.callback.emit("tool_result", {"result": str(output)[:500]})
```

---

## 8. Authentication & Security

### 8.1 User Types & Access Tiers

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         USER ACCESS TIERS                                │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│   ANONYMOUS (Guest)              REGISTERED (Google SSO)                 │
│   ─────────────────              ──────────────────────                  │
│   • 1-2 chats total              • 3-5 chats per day                     │
│   • No history saved             • Full history retention                │
│   • No image uploads             • Image uploads allowed                 │
│   • Cookie-based tracking        • Account-based tracking                │
│   • Prompt to sign up            • Premium upgrade option                │
│                                                                          │
│   ┌─────────────┐                ┌─────────────┐                        │
│   │ anon_token  │ ──── signup ──►│ user_id     │                        │
│   │ (cookie)    │                │ (Google SSO)│                        │
│   └─────────────┘                └─────────────┘                        │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

| Feature | Anonymous | Free (Google) | Premium |
|---------|-----------|---------------|---------|
| Chat limit | Configurable (default: 2 total) | Configurable (default: 5/day) | Unlimited |
| History retention | ❌ No | ✅ Yes | ✅ Yes |
| Image uploads | ✅ Yes | ✅ Yes | ✅ Yes |
| Response priority | Low | Normal | High |

### 8.2 Google SSO (OAuth2) Implementation

**Flow:**
```
┌────────────┐     ┌──────────────┐     ┌────────────┐     ┌────────────┐
│   Client   │     │   Backend    │     │   Google   │     │  Database  │
└─────┬──────┘     └──────┬───────┘     └─────┬──────┘     └─────┬──────┘
      │                   │                   │                   │
      │ 1. Click "Login   │                   │                   │
      │    with Google"   │                   │                   │
      │──────────────────►│                   │                   │
      │                   │                   │                   │
      │ 2. Redirect URL   │                   │                   │
      │◄──────────────────│                   │                   │
      │                   │                   │                   │
      │ 3. Redirect to Google OAuth          │                   │
      │──────────────────────────────────────►│                   │
      │                   │                   │                   │
      │ 4. User consents, Google redirects   │                   │
      │◄──────────────────────────────────────│                   │
      │                   │                   │                   │
      │ 5. Send auth code │                   │                   │
      │──────────────────►│                   │                   │
      │                   │                   │                   │
      │                   │ 6. Exchange code  │                   │
      │                   │   for tokens      │                   │
      │                   │──────────────────►│                   │
      │                   │                   │                   │
      │                   │ 7. Access token + │                   │
      │                   │    user info      │                   │
      │                   │◄──────────────────│                   │
      │                   │                   │                   │
      │                   │ 8. Create/update user                 │
      │                   │──────────────────────────────────────►│
      │                   │                   │                   │
      │ 9. JWT tokens     │                   │                   │
      │◄──────────────────│                   │                   │
      │                   │                   │                   │
```

**Updated users table:**
```sql
CREATE TABLE users (
    id VARCHAR(36) PRIMARY KEY,

    -- OAuth fields
    auth_provider ENUM('google', 'email', 'anonymous') NOT NULL DEFAULT 'email',
    oauth_id VARCHAR(255),           -- Google's unique user ID

    -- Profile (from Google or manual)
    email VARCHAR(255) UNIQUE,
    name VARCHAR(100),
    avatar_url VARCHAR(500),         -- Google profile picture

    -- Local auth (if not OAuth)
    password_hash VARCHAR(255),

    -- Settings
    preferences JSON,
    is_active BOOLEAN DEFAULT TRUE,

    -- Timestamps
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    last_login_at TIMESTAMP,

    INDEX idx_email (email),
    INDEX idx_oauth (auth_provider, oauth_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**API Endpoints for Google SSO:**

```
GET  /api/v1/auth/google              → Get Google OAuth redirect URL
GET  /api/v1/auth/google/callback     → Handle OAuth callback, return JWT
POST /api/v1/auth/logout              → Invalidate session
```

**Implementation:**
```python
from authlib.integrations.starlette_client import OAuth
from starlette.config import Config

# Configure OAuth
oauth = OAuth()
oauth.register(
    name='google',
    client_id=settings.GOOGLE_CLIENT_ID,
    client_secret=settings.GOOGLE_CLIENT_SECRET,
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'}
)

@router.get("/auth/google")
async def google_login(request: Request):
    """Initiate Google OAuth flow."""
    redirect_uri = request.url_for('google_callback')
    return await oauth.google.authorize_redirect(request, redirect_uri)

@router.get("/auth/google/callback")
async def google_callback(request: Request):
    """Handle Google OAuth callback."""
    token = await oauth.google.authorize_access_token(request)
    user_info = token.get('userinfo')

    # Find or create user
    user = await user_service.find_or_create_oauth_user(
        provider='google',
        oauth_id=user_info['sub'],
        email=user_info['email'],
        name=user_info.get('name'),
        avatar_url=user_info.get('picture')
    )

    # Generate JWT tokens
    access_token = auth_service.create_access_token(user.id)
    refresh_token = auth_service.create_refresh_token(user.id)

    # Redirect to frontend with tokens
    frontend_url = f"{settings.FRONTEND_URL}/auth/callback"
    return RedirectResponse(
        f"{frontend_url}?access_token={access_token}&refresh_token={refresh_token}"
    )
```

### 8.3 Anonymous Guest Access

**The Challenge:** No signup = no unique identity. How to track usage?

**Solution:** Cookie-based anonymous session with Redis tracking.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    ANONYMOUS USER FLOW                                   │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  1. First Visit (No Cookie)                                              │
│     ┌─────────┐                  ┌─────────┐                            │
│     │ Browser │ ──── request ───►│ Backend │                            │
│     └─────────┘                  └────┬────┘                            │
│                                       │                                  │
│                              Generate anon_token                         │
│                              (UUID: anon_a1b2c3d4)                       │
│                                       │                                  │
│                              Store in Redis:                             │
│                              anon:a1b2c3d4 = {chats: 0, created: now}   │
│                                       │                                  │
│     ┌─────────┐                  ┌────▼────┐                            │
│     │ Browser │ ◄── Set-Cookie ──│ Backend │                            │
│     │         │    anon_token=   └─────────┘                            │
│     │         │    a1b2c3d4                                             │
│     └─────────┘                                                         │
│                                                                          │
│  2. Subsequent Requests                                                  │
│     ┌─────────┐                  ┌─────────┐                            │
│     │ Browser │ ──── Cookie ────►│ Backend │                            │
│     │         │   anon_token     └────┬────┘                            │
│     └─────────┘                       │                                  │
│                              Check Redis: anon:a1b2c3d4                  │
│                              {chats: 1, created: ...}                    │
│                                       │                                  │
│                              chats < limit? → Allow                      │
│                              chats >= limit? → Block, show signup        │
│                                                                          │
│  3. User Signs Up (Converts to Registered)                              │
│     anon_token is discarded                                              │
│     New user_id created via Google SSO                                   │
│     (Anonymous history NOT migrated - ephemeral by design)              │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

**Redis Schema for Anonymous Users:**
```
Key: anon:{token}
Value (Hash):
  - chats_used: 0
  - created_at: timestamp
  - last_active: timestamp
  - ip_hash: sha256(ip)  # For abuse detection

TTL: 7 days (auto-expire inactive tokens)
```

**Implementation (using config):**
```python
import secrets
import hashlib
from datetime import datetime
from fastapi import Cookie, Response
from app.config import settings

class AnonymousService:
    def __init__(self, redis: Redis):
        self.redis = redis
        # Load from config
        self.chat_limit = settings.rate_limits.ANON_CHAT_LIMIT
        self.token_ttl = settings.rate_limits.ANON_TOKEN_TTL_DAYS * 86400  # days to seconds
        self.max_tokens_per_ip = settings.rate_limits.ANON_MAX_TOKENS_PER_IP

    async def get_or_create_anon_session(
        self,
        anon_token: str | None,
        response: Response,
        client_ip: str
    ) -> tuple[str, dict]:
        """Get existing anon session or create new one."""

        if anon_token:
            # Check if valid
            session = await self.redis.hgetall(f"anon:{anon_token}")
            if session:
                return anon_token, session

        # Abuse prevention: check tokens per IP
        ip_hash = hashlib.sha256(client_ip.encode()).hexdigest()[:16]
        ip_token_count = await self.redis.get(f"anon_ip:{ip_hash}")
        if ip_token_count and int(ip_token_count) >= self.max_tokens_per_ip:
            raise RateLimitError("Too many sessions from this IP")

        # Create new anonymous session
        new_token = secrets.token_urlsafe(16)
        session_data = {
            "chats_used": 0,
            "created_at": datetime.utcnow().isoformat(),
            "ip_hash": ip_hash
        }

        await self.redis.hset(f"anon:{new_token}", mapping=session_data)
        await self.redis.expire(f"anon:{new_token}", self.token_ttl)

        # Track tokens per IP
        await self.redis.incr(f"anon_ip:{ip_hash}")
        await self.redis.expire(f"anon_ip:{ip_hash}", self.token_ttl)

        # Set cookie
        response.set_cookie(
            key="anon_token",
            value=new_token,
            max_age=self.token_ttl,
            httponly=True,
            secure=True,  # HTTPS only
            samesite="lax"
        )

        return new_token, session_data

    async def check_anon_limit(self, anon_token: str) -> tuple[bool, int]:
        """Check if anonymous user has chats remaining."""
        chats_used = await self.redis.hget(f"anon:{anon_token}", "chats_used")
        chats_used = int(chats_used or 0)

        remaining = max(0, self.chat_limit - chats_used)
        allowed = remaining > 0

        return allowed, remaining

    async def increment_anon_usage(self, anon_token: str):
        """Increment chat count for anonymous user."""
        await self.redis.hincrby(f"anon:{anon_token}", "chats_used", 1)
        await self.redis.hset(f"anon:{anon_token}", "last_active",
                             datetime.utcnow().isoformat())
```

**Abuse Prevention:**
- IP hash stored for pattern detection
- Rate limit on new token creation per IP
- Captcha after suspicious behavior
- Device fingerprinting (optional, client-side)

### 8.4 Rate Limit Configuration

All rate limits are configurable via environment variables or a config file. This allows easy adjustment without code changes.

**Configuration File: `app/config.py`**

```python
from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional


class RateLimitSettings(BaseSettings):
    """All rate limit settings - configurable via env vars or .env file."""

    # Anonymous user limits
    ANON_CHAT_LIMIT: int = Field(
        default=2,
        description="Total chats allowed for anonymous users (lifetime, not daily)"
    )
    ANON_TOKEN_TTL_DAYS: int = Field(
        default=7,
        description="Days before anonymous session cookie expires"
    )
    ANON_MAX_TOKENS_PER_IP: int = Field(
        default=5,
        description="Max anonymous tokens per IP (abuse prevention)"
    )

    # Free tier (Google SSO) limits
    FREE_DAILY_LIMIT: int = Field(
        default=5,
        description="Chats per day for free registered users"
    )

    # Premium tier limits
    PREMIUM_DAILY_LIMIT: Optional[int] = Field(
        default=None,
        description="Chats per day for premium users (None = unlimited)"
    )

    # API rate limiting (per minute)
    API_RATE_LIMIT_REQUESTS: int = Field(
        default=100,
        description="Max API requests per minute per user"
    )
    API_RATE_LIMIT_WINDOW: int = Field(
        default=60,
        description="Rate limit window in seconds"
    )

    # Upload limits
    MAX_UPLOAD_SIZE_MB: int = Field(
        default=10,
        description="Maximum file upload size in MB"
    )
    UPLOAD_EXPIRY_HOURS: int = Field(
        default=1,
        description="Hours before unattached uploads expire"
    )

    class Config:
        env_prefix = ""  # No prefix, use exact var names
        env_file = ".env"
        env_file_encoding = "utf-8"


class Settings(BaseSettings):
    """Main application settings."""

    # App
    APP_NAME: str = "PlantGenie"
    APP_ENV: str = "development"
    DEBUG: bool = False
    FRONTEND_URL: str = "http://localhost:5173"

    # Database
    DATABASE_URL: str

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # JWT
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_EXPIRE_DAYS: int = 7

    # Google OAuth
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str

    # Storage
    STORAGE_TYPE: str = "s3"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    AWS_BUCKET_NAME: str = ""
    AWS_REGION: str = "us-east-1"
    CDN_URL: str = ""

    # AI
    OPENAI_API_KEY: str
    LLM_MODEL: str = "gpt-4-turbo"

    # Rate limits (nested config)
    rate_limits: RateLimitSettings = Field(default_factory=RateLimitSettings)

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


# Global settings instance
settings = Settings()
```

**Example `.env` file:**
```bash
# ===== RATE LIMITS (all configurable) =====

# Anonymous users
ANON_CHAT_LIMIT=2                # Total chats (not daily)
ANON_TOKEN_TTL_DAYS=7            # Cookie expiry
ANON_MAX_TOKENS_PER_IP=5         # Abuse prevention

# Free tier (Google SSO users)
FREE_DAILY_LIMIT=5               # Chats per day

# Premium tier
PREMIUM_DAILY_LIMIT=             # Empty = unlimited

# API rate limiting
API_RATE_LIMIT_REQUESTS=100      # Per minute
API_RATE_LIMIT_WINDOW=60         # Window in seconds

# Upload limits
MAX_UPLOAD_SIZE_MB=10
UPLOAD_EXPIRY_HOURS=1
```

**Alternative: YAML Config File (`config/rate_limits.yaml`)**

For more complex deployments, you can use a YAML file:

```yaml
# config/rate_limits.yaml
rate_limits:
  # Anonymous (guest) users
  anonymous:
    chat_limit: 2           # Total lifetime chats
    token_ttl_days: 7       # Session cookie expiry
    max_tokens_per_ip: 5    # Abuse prevention

  # Free tier (Google SSO)
  free:
    daily_limit: 5          # Chats per day
    reset_time: "00:00 UTC" # When daily count resets

  # Premium tier
  premium:
    daily_limit: null       # null = unlimited

  # API rate limiting
  api:
    requests_per_minute: 100
    window_seconds: 60

  # File uploads
  uploads:
    max_size_mb: 10
    expiry_hours: 1
```

**YAML Config Loader:**
```python
import yaml
from pathlib import Path

def load_yaml_config(path: str = "config/rate_limits.yaml") -> dict:
    """Load rate limits from YAML file if it exists."""
    config_path = Path(path)
    if config_path.exists():
        with open(config_path) as f:
            return yaml.safe_load(f)
    return {}
```

### 8.5 Daily Rate Limiting (Implementation)

**Rate Limit Tiers (from config):**
| User Type | Daily Limit | Reset Time |
|-----------|-------------|------------|
| Anonymous | `ANON_CHAT_LIMIT` (default: 2 total) | N/A |
| Free (Google) | `FREE_DAILY_LIMIT` (default: 5/day) | Midnight UTC |
| Premium | `PREMIUM_DAILY_LIMIT` (default: unlimited) | N/A |

**Redis Schema:**
```
Key: ratelimit:daily:{user_id}:{date}
Value: count (integer)
TTL: 48 hours (buffer past midnight)
```

**Implementation (using config):**
```python
from app.config import settings

class DailyRateLimiter:
    def __init__(self, redis: Redis):
        self.redis = redis
        # Load limits from config
        self.limits = {
            "anonymous": settings.rate_limits.ANON_CHAT_LIMIT,
            "free": settings.rate_limits.FREE_DAILY_LIMIT,
            "premium": settings.rate_limits.PREMIUM_DAILY_LIMIT
        }

    async def check_and_increment(
        self,
        user_id: str,
        user_tier: str
    ) -> tuple[bool, int, int]:
        """
        Check if user can make a request, increment if allowed.
        Returns: (allowed, used, limit)
        """
        limit = self.LIMITS.get(user_tier)

        if limit is None:
            return True, 0, -1  # Unlimited

        today = datetime.utcnow().strftime("%Y-%m-%d")
        key = f"ratelimit:daily:{user_id}:{today}"

        # Atomic increment and check
        current = await self.redis.incr(key)

        if current == 1:
            # First request today, set expiry to midnight + buffer
            seconds_until_midnight = self._seconds_until_midnight()
            await self.redis.expire(key, seconds_until_midnight + 3600)

        if current > limit:
            # Decrement (we over-counted)
            await self.redis.decr(key)
            return False, limit, limit

        return True, current, limit

    def _seconds_until_midnight(self) -> int:
        now = datetime.utcnow()
        midnight = (now + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return int((midnight - now).total_seconds())

# Middleware usage
async def rate_limit_middleware(request: Request, call_next):
    user = request.state.user  # Set by auth middleware

    if user:
        limiter = DailyRateLimiter(redis)
        allowed, used, limit = await limiter.check_and_increment(
            user.id, user.tier
        )

        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "DAILY_LIMIT_EXCEEDED",
                        "message": f"Daily limit of {limit} chats reached",
                        "reset_at": "midnight UTC",
                        "upgrade_url": "/pricing"
                    }
                },
                headers={
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(limiter._seconds_until_midnight())
                }
            )

        # Add headers to response
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(limit - used)
        return response

    return await call_next(request)
```

### 8.5 JWT Implementation

```python
from jose import jwt
from datetime import datetime, timedelta

class AuthService:
    def __init__(self, settings):
        self.secret = settings.JWT_SECRET
        self.algorithm = settings.JWT_ALGORITHM
        self.access_expire = timedelta(minutes=30)
        self.refresh_expire = timedelta(days=7)

    def create_access_token(self, user_id: str, tier: str = "free") -> str:
        payload = {
            "sub": user_id,
            "type": "access",
            "tier": tier,
            "exp": datetime.utcnow() + self.access_expire,
            "iat": datetime.utcnow()
        }
        return jwt.encode(payload, self.secret, self.algorithm)

    def create_refresh_token(self, user_id: str) -> str:
        payload = {
            "sub": user_id,
            "type": "refresh",
            "exp": datetime.utcnow() + self.refresh_expire,
            "iat": datetime.utcnow()
        }
        return jwt.encode(payload, self.secret, self.algorithm)

    def verify_token(self, token: str) -> dict:
        return jwt.decode(token, self.secret, algorithms=[self.algorithm])
```

### 8.6 Combined Auth Middleware

```python
async def auth_middleware(request: Request, call_next):
    """
    Handles both authenticated and anonymous users.
    Sets request.state.user or request.state.anon_session.
    """
    # Check for JWT token
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1]
        try:
            payload = auth_service.verify_token(token)
            user = await user_service.get_by_id(payload["sub"])
            request.state.user = user
            request.state.is_anonymous = False
            return await call_next(request)
        except JWTError:
            pass  # Fall through to anonymous

    # Anonymous user
    anon_token = request.cookies.get("anon_token")
    response = Response()

    anon_token, session = await anon_service.get_or_create_anon_session(
        anon_token, response, request.client.host
    )

    request.state.user = None
    request.state.is_anonymous = True
    request.state.anon_token = anon_token
    request.state.anon_session = session

    response = await call_next(request)
    return response
```

### 8.7 Security Headers

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response
```

---

## 9. File Storage

### 9.1 Storage Interface

```python
from abc import ABC, abstractmethod

class StorageBackend(ABC):
    @abstractmethod
    async def upload(self, file: bytes, filename: str, content_type: str) -> str:
        """Upload file, return URL."""
        pass

    @abstractmethod
    async def delete(self, url: str) -> bool:
        """Delete file by URL."""
        pass

    @abstractmethod
    async def get_presigned_url(self, url: str, expires: int) -> str:
        """Get temporary download URL."""
        pass
```

### 9.2 S3 Implementation

```python
import boto3
from botocore.config import Config

class S3Storage(StorageBackend):
    def __init__(self, settings):
        self.s3 = boto3.client(
            's3',
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=settings.AWS_REGION,
            config=Config(signature_version='s3v4')
        )
        self.bucket = settings.AWS_BUCKET_NAME
        self.cdn_url = settings.CDN_URL

    async def upload(self, file: bytes, filename: str, content_type: str) -> str:
        key = f"uploads/{uuid4()}/{filename}"

        await asyncio.to_thread(
            self.s3.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=file,
            ContentType=content_type
        )

        return f"{self.cdn_url}/{key}"

    async def generate_thumbnail(self, image_url: str, size=(200, 200)) -> str:
        # Download, resize with Pillow, upload thumbnail
        ...
```

### 9.3 Upload Service

```python
class UploadService:
    ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}
    MAX_SIZE = 10 * 1024 * 1024  # 10MB

    def __init__(self, storage: StorageBackend):
        self.storage = storage

    async def upload_image(self, file: UploadFile) -> UploadResponse:
        # Validate
        if file.content_type not in self.ALLOWED_TYPES:
            raise ValueError("Invalid file type")

        content = await file.read()
        if len(content) > self.MAX_SIZE:
            raise ValueError("File too large")

        # Get dimensions
        image = Image.open(io.BytesIO(content))
        width, height = image.size

        # Upload original
        url = await self.storage.upload(content, file.filename, file.content_type)

        # Generate thumbnail
        thumbnail_url = await self.storage.generate_thumbnail(url)

        # Create DB record
        upload = Upload(
            id=str(uuid4()),
            url=url,
            thumbnail_url=thumbnail_url,
            mime_type=file.content_type,
            file_size=len(content),
            dimensions={"width": width, "height": height},
            expires_at=datetime.utcnow() + timedelta(hours=1)
        )

        await self.db.save(upload)
        return upload
```

---

## 10. Error Handling

### 10.1 Exception Hierarchy

```python
class PlantGenieError(Exception):
    """Base exception."""
    code: str = "INTERNAL_ERROR"
    status_code: int = 500
    message: str = "An unexpected error occurred"

class ValidationError(PlantGenieError):
    code = "VALIDATION_ERROR"
    status_code = 400

class AuthenticationError(PlantGenieError):
    code = "UNAUTHORIZED"
    status_code = 401

class AuthorizationError(PlantGenieError):
    code = "FORBIDDEN"
    status_code = 403

class NotFoundError(PlantGenieError):
    code = "NOT_FOUND"
    status_code = 404

class ConflictError(PlantGenieError):
    code = "CONFLICT"
    status_code = 409

class RateLimitError(PlantGenieError):
    code = "RATE_LIMITED"
    status_code = 429

class AIProcessingError(PlantGenieError):
    code = "AI_PROCESSING_ERROR"
    status_code = 500
    recoverable: bool = True
```

### 10.2 Global Exception Handler

```python
@app.exception_handler(PlantGenieError)
async def plantgenie_exception_handler(request: Request, exc: PlantGenieError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": getattr(exc, "details", None)
            },
            "request_id": request.state.request_id
        }
    )

@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception", exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred"
            },
            "request_id": request.state.request_id
        }
    )
```

---

## 11. Directory Structure

```
plant_genie_backend/
├── app/
│   ├── __init__.py
│   ├── main.py                      # FastAPI app
│   ├── config.py                    # Settings
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── deps.py                  # Dependencies
│   │   ├── routes/
│   │   │   ├── __init__.py
│   │   │   ├── auth.py
│   │   │   ├── conversations.py
│   │   │   ├── messages.py
│   │   │   ├── uploads.py
│   │   │   ├── plants.py
│   │   │   └── websocket.py
│   │   └── middleware/
│   │       ├── __init__.py
│   │       ├── auth.py
│   │       ├── logging.py
│   │       └── rate_limit.py
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── database.py              # SQLAlchemy async
│   │   ├── redis.py                 # Redis client
│   │   ├── security.py              # JWT, hashing
│   │   └── exceptions.py            # Custom exceptions
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py                  # Base model
│   │   ├── user.py
│   │   ├── conversation.py
│   │   ├── message.py
│   │   ├── attachment.py
│   │   ├── plant.py
│   │   └── recommendation.py
│   │
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── auth.py
│   │   ├── conversation.py
│   │   ├── message.py
│   │   ├── upload.py
│   │   ├── plant.py
│   │   ├── streaming.py
│   │   └── common.py
│   │
│   ├── services/
│   │   ├── __init__.py
│   │   ├── auth_service.py
│   │   ├── conversation_service.py
│   │   ├── message_service.py
│   │   ├── upload_service.py
│   │   ├── plant_service.py
│   │   └── stream_manager.py
│   │
│   ├── ai/
│   │   ├── __init__.py
│   │   ├── orchestrator.py
│   │   ├── intent_classifier.py
│   │   ├── engine_router.py
│   │   ├── callbacks.py
│   │   ├── engines/
│   │   │   ├── __init__.py
│   │   │   ├── base.py
│   │   │   ├── search_engine.py
│   │   │   ├── validator_engine.py
│   │   │   └── placement_engine.py
│   │   └── llm/
│   │       ├── __init__.py
│   │       ├── client.py
│   │       └── prompts.py
│   │
│   └── utils/
│       ├── __init__.py
│       ├── storage.py
│       └── image.py
│
├── alembic/
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│
├── tests/
│   ├── conftest.py
│   ├── test_api/
│   ├── test_services/
│   └── test_ai/
│
├── scripts/
│   ├── seed_plants.py
│   └── create_admin.py
│
├── docker/
│   ├── Dockerfile
│   ├── Dockerfile.dev
│   └── docker-compose.yml
│
├── .env.example
├── alembic.ini
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## 12. Deployment

### 12.1 Docker Compose (Development)

```yaml
version: '3.8'

services:
  api:
    build:
      context: .
      dockerfile: docker/Dockerfile.dev
    ports:
      - "8000:8000"
    volumes:
      - ./app:/app/app
    environment:
      - DATABASE_URL=mysql+aiomysql://root:password@db:3306/plantgenie
      - REDIS_URL=redis://redis:6379/0
      - JWT_SECRET=${JWT_SECRET}
      - OPENAI_API_KEY=${OPENAI_API_KEY}
    depends_on:
      - db
      - redis
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

  db:
    image: mysql:8.0
    ports:
      - "3306:3306"
    environment:
      - MYSQL_ROOT_PASSWORD=password
      - MYSQL_DATABASE=plantgenie
    volumes:
      - mysql_data:/var/lib/mysql

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"

  adminer:
    image: adminer
    ports:
      - "8080:8080"

volumes:
  mysql_data:
```

### 12.2 Environment Variables

```bash
# =============================================================================
# APPLICATION
# =============================================================================
APP_NAME=PlantGenie
APP_ENV=development          # development | staging | production
DEBUG=true
FRONTEND_URL=http://localhost:5173

# =============================================================================
# DATABASE
# =============================================================================
DATABASE_URL=mysql+aiomysql://user:pass@localhost:3306/plantgenie

# =============================================================================
# REDIS
# =============================================================================
REDIS_URL=redis://localhost:6379/0

# =============================================================================
# JWT AUTHENTICATION
# =============================================================================
JWT_SECRET=your-super-secret-key-change-in-production
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=30
JWT_REFRESH_EXPIRE_DAYS=7

# =============================================================================
# GOOGLE OAUTH (SSO)
# =============================================================================
GOOGLE_CLIENT_ID=your-google-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-google-client-secret

# =============================================================================
# FILE STORAGE (S3)
# =============================================================================
STORAGE_TYPE=s3              # s3 | local
AWS_ACCESS_KEY_ID=xxx
AWS_SECRET_ACCESS_KEY=xxx
AWS_BUCKET_NAME=plantgenie-uploads
AWS_REGION=us-east-1
CDN_URL=https://cdn.plantgenie.com

# =============================================================================
# AI / LLM
# =============================================================================
OPENAI_API_KEY=sk-xxx
LLM_MODEL=gpt-4-turbo

# =============================================================================
# RATE LIMITS (All Configurable)
# =============================================================================

# Anonymous Users
ANON_CHAT_LIMIT=2            # Total chats allowed (lifetime, not daily)
ANON_TOKEN_TTL_DAYS=7        # Days before session cookie expires
ANON_MAX_TOKENS_PER_IP=5     # Max anonymous sessions per IP (abuse prevention)

# Free Tier (Google SSO)
FREE_DAILY_LIMIT=5           # Chats per day for free users

# Premium Tier
PREMIUM_DAILY_LIMIT=         # Leave empty for unlimited, or set a number

# API Rate Limiting
API_RATE_LIMIT_REQUESTS=100  # Max requests per window
API_RATE_LIMIT_WINDOW=60     # Window in seconds (60 = per minute)

# Upload Limits
MAX_UPLOAD_SIZE_MB=10        # Maximum file upload size
UPLOAD_EXPIRY_HOURS=1        # Hours before orphaned uploads are deleted
```

### 12.3 Production Dockerfile

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app/ ./app/
COPY alembic/ ./alembic/
COPY alembic.ini .

# Create non-root user
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

---

## Summary

This document covers the complete backend architecture for PlantGenie:

1. **Database**: 7 MySQL tables with proper relationships and indexes
2. **API**: RESTful endpoints for auth, conversations, messages, uploads, plants
3. **Streaming**: WebSocket with Redis PubSub for real-time AI responses
4. **AI**: Intent classification → Engine routing → LangGraph orchestration
5. **Security**: JWT auth, Google SSO, configurable rate limiting, security headers
6. **Storage**: S3-compatible file storage with thumbnails
7. **Error Handling**: Consistent error responses with codes
8. **Configuration**: All rate limits configurable via environment variables or YAML

### Rate Limit Configuration Quick Reference

| Setting | Default | Description |
|---------|---------|-------------|
| `ANON_CHAT_LIMIT` | 2 | Total chats for anonymous users |
| `ANON_TOKEN_TTL_DAYS` | 7 | Anonymous session cookie expiry |
| `ANON_MAX_TOKENS_PER_IP` | 5 | Max anonymous sessions per IP |
| `FREE_DAILY_LIMIT` | 5 | Daily chats for free (Google SSO) users |
| `PREMIUM_DAILY_LIMIT` | unlimited | Daily chats for premium users |
| `API_RATE_LIMIT_REQUESTS` | 100 | API requests per minute |
| `MAX_UPLOAD_SIZE_MB` | 10 | Maximum upload file size |

Review this document and let me know your questions or changes.
