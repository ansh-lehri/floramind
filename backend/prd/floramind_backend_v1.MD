# FloraMind Backend PRD v1.0

> **Document Version:** 1.0
> **Last Updated:** 2026-02-24
> **Status:** Active

---

# Product Requirements Document: FloraMind Backend

## Table of Contents
1. [Executive Summary](#1-executive-summary)
2. [Product Overview](#2-product-overview)
3. [System Architecture](#3-system-architecture)
4. [API Specification](#4-api-specification)
5. [Data Models](#5-data-models)
6. [Authentication & Authorization](#6-authentication--authorization)
7. [AI/ML Pipeline](#7-aiml-pipeline)
8. [Real-Time Communication](#8-real-time-communication)
9. [Rate Limiting & Quotas](#9-rate-limiting--quotas)
10. [File Management](#10-file-management)
11. [External Integrations](#11-external-integrations)
12. [Configuration & Environment](#12-configuration--environment)
13. [Error Handling](#13-error-handling)
14. [Performance & Scalability](#14-performance--scalability)
15. [Security Requirements](#15-security-requirements)
16. [Deployment](#16-deployment)
17. [Testing Strategy](#17-testing-strategy)
18. [Future Roadmap](#18-future-roadmap)

---

## 1. Executive Summary

### 1.1 Purpose
FloraMind Backend is a production-grade, async Python backend service powering an AI-driven plant recommendation and placement platform. It enables users to upload room photos, receive personalized plant recommendations, validate plant choices, and get aesthetic placement suggestions.

### 1.2 Key Value Propositions
- **Zero-friction onboarding** - Anonymous users can try the service without signup
- **AI-powered recommendations** - Intelligent plant matching based on room analysis
- **Real-time streaming** - Live AI processing feedback via WebSocket
- **Scalable architecture** - Stateless design with Redis-backed state

### 1.3 Technology Stack
| Layer | Technology |
|-------|------------|
| Framework | FastAPI 0.109+ (ASGI) |
| Runtime | Python 3.11+, Uvicorn |
| Database | MySQL 8.0 (SQLAlchemy async) |
| Cache/Queue | Redis 5.0+ |
| AI/LLM | OpenAI GPT-4 Turbo, LangChain, LangGraph |
| Storage | Local/S3-compatible |
| Auth | Google OAuth2, JWT |
| Migrations | Alembic |

---

## 2. Product Overview

### 2.1 Target Users

| User Type | Description | Capabilities |
|-----------|-------------|--------------|
| **Anonymous** | First-time visitors without account | 2 total chats, no history, uploads allowed |
| **Free (Google SSO)** | Users authenticated via Google | 5 chats/day, full history, uploads |
| **Premium** | Paid subscribers | Unlimited chats, priority processing |

### 2.2 Core Features

#### 2.2.1 Conversational Plant Advisor
- Multi-turn chat interface with persistent conversation history
- Context-aware responses using conversation history
- Support for text and image inputs

#### 2.2.2 Smart Plant Recommendations
- AI analyzes room photos for lighting, space, and aesthetics
- Searches curated plant database with filters
- Returns ranked recommendations with confidence scores

#### 2.2.3 Plant Validation
- Users can ask "Is [plant X] good for my conditions?"
- AI validates against light, humidity, pet safety, etc.
- Returns suitability assessment with reasoning

#### 2.2.4 Placement Suggestions
- Analyzes room layout from uploaded photos
- Identifies optimal placement zones
- Provides coordinates for plant positioning

### 2.3 User Journey

```
┌─────────────────────────────────────────────────────────────┐
│                    USER JOURNEY FLOW                        │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐              │
│  │ Landing  │───▶│  Upload  │───▶│   Chat   │              │
│  │  Page    │    │   Room   │    │ Interface│              │
│  └──────────┘    └──────────┘    └────┬─────┘              │
│       │                               │                     │
│       │ (Anonymous)                   ▼                     │
│       │              ┌─────────────────────────────┐       │
│       │              │    AI Processing            │       │
│       │              │  ┌─────────────────────┐   │       │
│       │              │  │ Intent Classifier   │   │       │
│       │              │  └──────────┬──────────┘   │       │
│       │              │             ▼              │       │
│       │              │  ┌─────────────────────┐   │       │
│       │              │  │   Engine Router     │   │       │
│       │              │  │ A: Search           │   │       │
│       │              │  │ B: Validate         │   │       │
│       │              │  │ C: Placement        │   │       │
│       │              │  └──────────┬──────────┘   │       │
│       │              │             ▼              │       │
│       │              │  ┌─────────────────────┐   │       │
│       │              │  │ LLM Response Gen    │   │       │
│       │              │  └─────────────────────┘   │       │
│       │              └─────────────────────────────┘       │
│       │                               │                     │
│       │                               ▼                     │
│       │              ┌─────────────────────────────┐       │
│       │              │   Recommendations Card     │       │
│       │              │   + Placement Overlay      │       │
│       │              └─────────────────────────────┘       │
│       │                               │                     │
│       ▼                               ▼                     │
│  ┌──────────┐              ┌──────────────────┐            │
│  │  Limit   │              │  Continue Chat   │            │
│  │ Reached  │              │  (more Q&A)      │            │
│  └────┬─────┘              └──────────────────┘            │
│       │                                                     │
│       ▼                                                     │
│  ┌──────────┐                                              │
│  │  Sign Up │ ◀── Prompted after hitting limit             │
│  │  (OAuth) │                                              │
│  └──────────┘                                              │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

---

## 3. System Architecture

### 3.1 Directory Structure

```
plant_genie_backend/
├── app/                           # Main application
│   ├── __init__.py
│   ├── main.py                    # FastAPI entry point
│   ├── config.py                  # Pydantic settings
│   │
│   ├── api/                       # API layer
│   │   ├── deps.py                # Dependency injection
│   │   ├── routes/
│   │   │   ├── auth.py            # Google OAuth, JWT
│   │   │   ├── conversations.py   # Chat threads CRUD
│   │   │   ├── messages.py        # Message operations
│   │   │   ├── plants.py          # Plant catalog
│   │   │   ├── uploads.py         # File uploads
│   │   │   ├── websocket.py       # Real-time streaming
│   │   │   └── health.py          # Health checks
│   │   └── middleware/
│   │       ├── error_handler.py
│   │       └── logging.py
│   │
│   ├── core/                      # Core infrastructure
│   │   ├── database.py            # SQLAlchemy async
│   │   ├── security.py            # JWT, hashing
│   │   ├── redis.py               # Redis client
│   │   └── exceptions.py          # Custom exceptions
│   │
│   ├── models/                    # Database models (SQLAlchemy)
│   │   ├── base.py                # BaseModel with UUID
│   │   ├── user.py
│   │   ├── plant.py
│   │   ├── conversation.py
│   │   ├── message.py
│   │   ├── attachment.py
│   │   ├── recommendation.py
│   │   └── message_event.py
│   │
│   ├── schemas/                   # Pydantic models
│   │   ├── auth.py
│   │   ├── conversation.py
│   │   ├── message.py
│   │   ├── plant.py
│   │   ├── upload.py
│   │   ├── streaming.py
│   │   └── common.py
│   │
│   ├── services/                  # Business logic
│   │   ├── auth_service.py
│   │   ├── user_service.py
│   │   ├── conversation_service.py
│   │   ├── message_service.py
│   │   ├── plant_service.py
│   │   ├── upload_service.py
│   │   ├── stream_manager.py
│   │   ├── rate_limiter.py
│   │   └── anonymous_service.py
│   │
│   └── ai/                        # AI orchestration
│       ├── orchestrator.py        # Main pipeline
│       ├── intent_classifier.py
│       ├── callbacks.py           # Streaming callbacks
│       ├── mock_responses.py
│       ├── engines/
│       │   ├── base.py
│       │   ├── search_engine.py   # Engine A
│       │   ├── validator_engine.py # Engine B
│       │   └── placement_engine.py # Engine C
│       └── llm/
│           ├── client.py
│           └── prompts.py
│
├── alembic/                       # Database migrations
├── docker/                        # Docker configs
├── tests/                         # Test suite
├── scripts/                       # Utility scripts
├── pyproject.toml
├── requirements.txt
└── .env.example
```

### 3.2 Component Diagram

```
┌────────────────────────────────────────────────────────────────────────┐
│                          CLIENT APPLICATIONS                           │
│                    (React Web App, Mobile Apps)                        │
└───────────────────────────────┬────────────────────────────────────────┘
                                │
                    ┌───────────▼───────────┐
                    │    Load Balancer      │
                    │    (nginx/ALB)        │
                    └───────────┬───────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        │                       │                       │
        ▼                       ▼                       ▼
┌───────────────┐       ┌───────────────┐       ┌───────────────┐
│   FastAPI     │       │   FastAPI     │       │   FastAPI     │
│   Instance 1  │       │   Instance 2  │       │   Instance N  │
│               │       │               │       │               │
│ ┌───────────┐ │       │ ┌───────────┐ │       │ ┌───────────┐ │
│ │REST API   │ │       │ │REST API   │ │       │ │REST API   │ │
│ └───────────┘ │       │ └───────────┘ │       │ └───────────┘ │
│ ┌───────────┐ │       │ ┌───────────┐ │       │ ┌───────────┐ │
│ │WebSocket  │ │       │ │WebSocket  │ │       │ │WebSocket  │ │
│ └───────────┘ │       │ └───────────┘ │       │ └───────────┘ │
└───────┬───────┘       └───────┬───────┘       └───────┬───────┘
        │                       │                       │
        └───────────────────────┼───────────────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        │                       │                       │
        ▼                       ▼                       ▼
┌───────────────┐       ┌───────────────┐       ┌───────────────┐
│    MySQL      │       │    Redis      │       │  S3/Storage   │
│   Primary     │       │   Cluster     │       │               │
│               │       │               │       │ ┌───────────┐ │
│ ┌───────────┐ │       │ ┌───────────┐ │       │ │  Uploads  │ │
│ │  Users    │ │       │ │  Sessions │ │       │ └───────────┘ │
│ │  Plants   │ │       │ │  Rate     │ │       │ ┌───────────┐ │
│ │  Convos   │ │       │ │  Limits   │ │       │ │ Thumbnails│ │
│ │  Messages │ │       │ │  PubSub   │ │       │ └───────────┘ │
│ └───────────┘ │       │ └───────────┘ │       │               │
└───────────────┘       └───────────────┘       └───────────────┘
        │
        ▼
┌───────────────────────────────────────────────────────────────┐
│                      EXTERNAL SERVICES                        │
├───────────────┬───────────────┬───────────────────────────────┤
│  OpenAI API   │  Google OAuth │  Image Analysis (optional)    │
│  GPT-4 Turbo  │  Authlib      │  Vision API                   │
└───────────────┴───────────────┴───────────────────────────────┘
```

### 3.3 Request Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        REQUEST PROCESSING FLOW                          │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  HTTP Request                                                           │
│       │                                                                 │
│       ▼                                                                 │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                     MIDDLEWARE STACK                            │   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐             │   │
│  │  │    CORS     │─▶│  Logging    │─▶│  Security   │             │   │
│  │  │  Middleware │  │  Middleware │  │  Headers    │             │   │
│  │  └─────────────┘  └─────────────┘  └─────────────┘             │   │
│  └────────────────────────────┬────────────────────────────────────┘   │
│                               │                                         │
│                               ▼                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    DEPENDENCY INJECTION                         │   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐             │   │
│  │  │   DB        │  │   Redis     │  │   Auth      │             │   │
│  │  │   Session   │  │   Client    │  │   Deps      │             │   │
│  │  └─────────────┘  └─────────────┘  └─────────────┘             │   │
│  └────────────────────────────┬────────────────────────────────────┘   │
│                               │                                         │
│                               ▼                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                      ROUTE HANDLER                              │   │
│  │  ┌─────────────────────────────────────────────────────────┐   │   │
│  │  │              SERVICE LAYER (Business Logic)             │   │   │
│  │  │  ┌───────────┐  ┌───────────┐  ┌───────────┐           │   │   │
│  │  │  │  Auth     │  │  Message  │  │  Plant    │           │   │   │
│  │  │  │  Service  │  │  Service  │  │  Service  │           │   │   │
│  │  │  └───────────┘  └───────────┘  └───────────┘           │   │   │
│  │  └──────────────────────────┬──────────────────────────────┘   │   │
│  │                             │                                   │   │
│  │                             ▼                                   │   │
│  │  ┌─────────────────────────────────────────────────────────┐   │   │
│  │  │              DATA ACCESS LAYER (Models)                 │   │   │
│  │  │  ┌───────────┐  ┌───────────┐  ┌───────────┐           │   │   │
│  │  │  │  MySQL    │  │  Redis    │  │  S3       │           │   │   │
│  │  │  │  Queries  │  │  Cache    │  │  Storage  │           │   │   │
│  │  │  └───────────┘  └───────────┘  └───────────┘           │   │   │
│  │  └─────────────────────────────────────────────────────────┘   │   │
│  └────────────────────────────┬────────────────────────────────────┘   │
│                               │                                         │
│                               ▼                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    RESPONSE SERIALIZATION                       │   │
│  │              (Pydantic Schema → JSON)                           │   │
│  └────────────────────────────┬────────────────────────────────────┘   │
│                               │                                         │
│                               ▼                                         │
│                        HTTP Response                                    │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 4. API Specification

### 4.1 Base URL
```
Production: https://api.floramind.app/api/v1
Development: http://localhost:8000/api/v1
```

### 4.2 Authentication Endpoints

#### `GET /auth/google`
Initiate Google OAuth2 flow.

**Response:** 302 Redirect to Google consent screen

---

#### `GET /auth/google/callback`
Handle OAuth callback from Google.

**Query Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| code | string | Yes | Authorization code from Google |
| state | string | Yes | CSRF state token |

**Response:** 302 Redirect to frontend with tokens
```
Location: {FRONTEND_URL}?access_token=...&refresh_token=...
```

---

#### `POST /auth/refresh`
Refresh expired access token.

**Request Body:**
```json
{
  "refresh_token": "string"
}
```

**Response:** `200 OK`
```json
{
  "access_token": "string",
  "token_type": "Bearer",
  "expires_in": 1800
}
```

---

#### `POST /auth/logout`
Invalidate current session.

**Headers:** `Authorization: Bearer {access_token}`

**Response:** `204 No Content`

---

#### `GET /auth/me`
Get current user info (works for anonymous too).

**Headers:** `Authorization: Bearer {access_token}` (optional)

**Response:** `200 OK`
```json
{
  "id": "uuid",
  "email": "user@example.com",
  "name": "John Doe",
  "avatar_url": "https://...",
  "tier": "free",
  "auth_provider": "google",
  "is_anonymous": false
}
```

---

#### `GET /auth/usage`
Check current rate limit status.

**Headers:** `Authorization: Bearer {access_token}` (optional)

**Response:** `200 OK`
```json
{
  "tier": "free",
  "limit": 5,
  "used": 2,
  "remaining": 3,
  "resets_at": "2026-02-25T00:00:00Z"
}
```

---

### 4.3 Conversation Endpoints

#### `GET /conversations`
List user's conversations.

**Headers:** `Authorization: Bearer {access_token}`

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| page | int | 1 | Page number |
| per_page | int | 20 | Items per page (max 100) |
| archived | bool | false | Include archived |

**Response:** `200 OK`
```json
{
  "items": [
    {
      "id": "uuid",
      "title": "Living Room Plants",
      "summary": "Recommended Monstera and Snake Plant...",
      "thumbnail_url": "https://...",
      "message_count": 5,
      "last_message_at": "2026-02-24T10:30:00Z",
      "is_archived": false,
      "created_at": "2026-02-24T10:00:00Z"
    }
  ],
  "total": 15,
  "page": 1,
  "per_page": 20,
  "pages": 1
}
```

---

#### `POST /conversations`
Create new conversation.

**Headers:** `Authorization: Bearer {access_token}` (optional for anonymous)

**Request Body:**
```json
{
  "title": "My Living Room"
}
```

**Response:** `201 Created`
```json
{
  "id": "uuid",
  "title": "My Living Room",
  "created_at": "2026-02-24T10:00:00Z"
}
```

---

#### `GET /conversations/{id}`
Get conversation with recent messages.

**Headers:** `Authorization: Bearer {access_token}`

**Response:** `200 OK`
```json
{
  "id": "uuid",
  "title": "Living Room Plants",
  "messages": [
    {
      "id": "uuid",
      "role": "user",
      "content": "What plants would look good here?",
      "attachments": [
        {
          "id": "uuid",
          "file_type": "image",
          "file_url": "https://...",
          "thumbnail_url": "https://..."
        }
      ],
      "created_at": "2026-02-24T10:00:00Z"
    },
    {
      "id": "uuid",
      "role": "assistant",
      "content": "Based on your space, I recommend...",
      "recommendations": [
        {
          "plant_id": "uuid",
          "plant_name": "Monstera Deliciosa",
          "confidence": 0.95,
          "reasoning": "Great for bright indirect light",
          "placement_zone": "near_window",
          "position": { "x": 20, "y": 60 }
        }
      ],
      "created_at": "2026-02-24T10:00:30Z"
    }
  ],
  "created_at": "2026-02-24T10:00:00Z",
  "updated_at": "2026-02-24T10:00:30Z"
}
```

---

#### `PATCH /conversations/{id}`
Update conversation.

**Headers:** `Authorization: Bearer {access_token}`

**Request Body:**
```json
{
  "title": "New Title",
  "is_archived": true
}
```

**Response:** `200 OK`

---

#### `DELETE /conversations/{id}`
Delete conversation permanently.

**Headers:** `Authorization: Bearer {access_token}`

**Response:** `204 No Content`

---

#### `GET /conversations/{id}/messages`
Get messages with cursor pagination.

**Headers:** `Authorization: Bearer {access_token}`

**Query Parameters:**
| Name | Type | Default | Description |
|------|------|---------|-------------|
| cursor | string | null | Pagination cursor |
| limit | int | 20 | Messages per page |
| order | string | "desc" | Sort order |

**Response:** `200 OK`
```json
{
  "items": [...],
  "next_cursor": "eyJpZCI6Ij...",
  "has_more": true
}
```

---

#### `POST /conversations/{id}/messages`
Send message and trigger AI processing.

**Headers:** `Authorization: Bearer {access_token}` (optional)

**Request Body:**
```json
{
  "content": "What plants would thrive in this corner?",
  "attachment_ids": ["uuid1", "uuid2"]
}
```

**Response:** `202 Accepted`
```json
{
  "message_id": "uuid",
  "status": "processing",
  "stream_url": "wss://api.floramind.app/ws/stream/{conversation_id}"
}
```

**Rate Limit Headers:**
```
X-RateLimit-Limit: 5
X-RateLimit-Remaining: 4
X-RateLimit-Reset: 1708905600
```

---

### 4.4 Message Endpoints

#### `GET /messages/{id}`
Get message with full details.

**Headers:** `Authorization: Bearer {access_token}`

**Response:** `200 OK`
```json
{
  "id": "uuid",
  "conversation_id": "uuid",
  "role": "assistant",
  "content": "I recommend these plants...",
  "content_type": "mixed",
  "intent": "recommend_place",
  "intent_confidence": 0.92,
  "status": "completed",
  "attachments": [...],
  "recommendations": [...],
  "metadata": {
    "tokens_used": 450,
    "processing_time_ms": 3200,
    "engines_used": ["search", "placement"]
  },
  "created_at": "2026-02-24T10:00:30Z"
}
```

---

#### `GET /messages/{id}/events`
Get streaming events for message (for replay).

**Headers:** `Authorization: Bearer {access_token}`

**Response:** `200 OK`
```json
{
  "events": [
    {
      "type": "thinking",
      "data": { "content": "Analyzing room layout..." },
      "sequence": 1,
      "timestamp": "2026-02-24T10:00:01.123456Z"
    },
    {
      "type": "token",
      "data": { "content": "I " },
      "sequence": 2,
      "timestamp": "2026-02-24T10:00:02.234567Z"
    }
  ]
}
```

---

### 4.5 Plant Endpoints

#### `GET /plants`
Search and filter plants.

**Query Parameters:**
| Name | Type | Description |
|------|------|-------------|
| q | string | Search query (name, description) |
| care_level | enum | easy, medium, hard |
| light_needs | enum | low, medium, bright, direct |
| pet_safe | bool | Filter by pet safety |
| size | enum | small, medium, large |
| page | int | Page number |
| per_page | int | Items per page |

**Response:** `200 OK`
```json
{
  "items": [
    {
      "id": "uuid",
      "common_name": "Monstera Deliciosa",
      "scientific_name": "Monstera deliciosa",
      "care_level": "medium",
      "light_needs": "bright",
      "water_needs": "medium",
      "humidity": "high",
      "pet_safe": false,
      "size": "large",
      "image_url": "https://...",
      "description": "A popular tropical plant..."
    }
  ],
  "total": 150,
  "page": 1,
  "per_page": 20
}
```

---

#### `GET /plants/{id}`
Get plant details.

**Response:** `200 OK`
```json
{
  "id": "uuid",
  "common_name": "Monstera Deliciosa",
  "scientific_name": "Monstera deliciosa",
  "care_level": "medium",
  "light_needs": "bright",
  "water_needs": "medium",
  "humidity": "high",
  "temperature_min": 65,
  "temperature_max": 85,
  "pet_safe": false,
  "child_safe": true,
  "size": "large",
  "growth_rate": "fast",
  "description": "The Swiss Cheese Plant...",
  "care_instructions": "Water when top inch of soil...",
  "image_url": "https://...",
  "created_at": "2026-01-01T00:00:00Z"
}
```

---

### 4.6 Upload Endpoints

#### `POST /uploads`
Upload image file.

**Headers:**
- `Authorization: Bearer {access_token}` (optional)
- `Content-Type: multipart/form-data`

**Request Body:** Form data with `file` field

**Constraints:**
- Max size: 10MB (configurable)
- Allowed types: image/jpeg, image/png, image/webp, image/heic
- Expires after 1 hour if not attached to message

**Response:** `201 Created`
```json
{
  "id": "uuid",
  "file_url": "https://...",
  "thumbnail_url": "https://...",
  "file_type": "image",
  "mime_type": "image/jpeg",
  "dimensions": {
    "width": 1920,
    "height": 1080
  },
  "expires_at": "2026-02-24T11:00:00Z"
}
```

---

#### `GET /uploads/{id}`
Get upload metadata.

**Response:** `200 OK`

---

#### `DELETE /uploads/{id}`
Delete upload.

**Response:** `204 No Content`

---

### 4.7 Health Endpoints

#### `GET /health`
Basic health check.

**Response:** `200 OK`
```json
{
  "status": "healthy",
  "timestamp": "2026-02-24T10:00:00Z"
}
```

---

#### `GET /health/ready`
Readiness check (DB + Redis).

**Response:** `200 OK`
```json
{
  "status": "ready",
  "checks": {
    "database": "ok",
    "redis": "ok",
    "storage": "ok"
  }
}
```

---

## 5. Data Models

### 5.1 Entity Relationship Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                     ENTITY RELATIONSHIP DIAGRAM                         │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────┐           ┌──────────────────┐                       │
│  │    USERS     │           │   CONVERSATIONS  │                       │
│  ├──────────────┤           ├──────────────────┤                       │
│  │ id (PK)      │──────────<│ user_id (FK)     │                       │
│  │ email        │     1:N   │ id (PK)          │                       │
│  │ name         │           │ title            │                       │
│  │ avatar_url   │           │ summary          │                       │
│  │ tier         │           │ thumbnail_url    │                       │
│  │ auth_provider│           │ is_archived      │                       │
│  │ oauth_id     │           │ created_at       │                       │
│  │ created_at   │           │ updated_at       │                       │
│  └──────────────┘           └────────┬─────────┘                       │
│                                      │                                  │
│                                      │ 1:N                              │
│                                      ▼                                  │
│                             ┌──────────────────┐                       │
│                             │    MESSAGES      │                       │
│                             ├──────────────────┤                       │
│                             │ id (PK)          │                       │
│                             │ conversation_id  │                       │
│                             │ parent_msg_id    │──┐ (self-ref)         │
│                             │ role             │  │                    │
│                             │ content          │  │                    │
│                             │ content_type     │◀─┘                    │
│                             │ intent           │                       │
│                             │ intent_confidence│                       │
│                             │ status           │                       │
│                             │ metadata (JSON)  │                       │
│                             │ created_at       │                       │
│                             └────────┬─────────┘                       │
│                                      │                                  │
│                    ┌─────────────────┼─────────────────┐               │
│                    │                 │                 │               │
│                    ▼ 1:N             ▼ 1:N             ▼ 1:N           │
│           ┌──────────────┐   ┌──────────────┐   ┌──────────────┐      │
│           │ ATTACHMENTS  │   │RECOMMENDATIONS│   │MESSAGE_EVENTS│      │
│           ├──────────────┤   ├──────────────┤   ├──────────────┤      │
│           │ id (PK)      │   │ id (PK)      │   │ id (PK)      │      │
│           │ message_id   │   │ message_id   │   │ message_id   │      │
│           │ file_type    │   │ plant_id (FK)│──▶│ event_type   │      │
│           │ mime_type    │   │ rank_position│   │ event_data   │      │
│           │ file_url     │   │ confidence   │   │ sequence     │      │
│           │ thumbnail_url│   │ reasoning    │   │ created_at   │      │
│           │ dimensions   │   │ placement    │   └──────────────┘      │
│           │ analysis     │   │ placement_det│                          │
│           └──────────────┘   └──────────────┘                          │
│                                      │                                  │
│                                      │                                  │
│                                      ▼                                  │
│                             ┌──────────────────┐                       │
│                             │     PLANTS       │                       │
│                             ├──────────────────┤                       │
│                             │ id (PK)          │                       │
│                             │ common_name      │                       │
│                             │ scientific_name  │                       │
│                             │ care_level       │                       │
│                             │ light_needs      │                       │
│                             │ water_needs      │                       │
│                             │ humidity         │                       │
│                             │ pet_safe         │                       │
│                             │ child_safe       │                       │
│                             │ size             │                       │
│                             │ growth_rate      │                       │
│                             │ temp_min/max     │                       │
│                             │ description      │                       │
│                             │ care_instructions│                       │
│                             │ image_url        │                       │
│                             │ embedding (BLOB) │                       │
│                             └──────────────────┘                       │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 5.2 Table Definitions

#### Users Table
```sql
CREATE TABLE users (
    id CHAR(36) PRIMARY KEY,
    email VARCHAR(255) UNIQUE,
    name VARCHAR(255),
    avatar_url TEXT,
    tier ENUM('anonymous', 'free', 'premium') DEFAULT 'free',
    auth_provider ENUM('google', 'email') DEFAULT 'google',
    oauth_id VARCHAR(255),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    last_login_at TIMESTAMP,

    INDEX idx_email (email),
    INDEX idx_oauth (auth_provider, oauth_id)
);
```

#### Conversations Table
```sql
CREATE TABLE conversations (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL,
    title VARCHAR(255),
    summary TEXT,
    thumbnail_url TEXT,
    is_archived BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_user_updated (user_id, updated_at DESC)
);
```

#### Messages Table
```sql
CREATE TABLE messages (
    id CHAR(36) PRIMARY KEY,
    conversation_id CHAR(36) NOT NULL,
    parent_message_id CHAR(36),
    role ENUM('user', 'assistant', 'system') NOT NULL,
    content TEXT,
    content_type ENUM('text', 'mixed', 'image_only') DEFAULT 'text',
    intent VARCHAR(50),
    intent_confidence DECIMAL(5,4),
    status ENUM('pending', 'processing', 'completed', 'failed') DEFAULT 'pending',
    metadata JSON,
    created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6),

    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    FOREIGN KEY (parent_message_id) REFERENCES messages(id) ON DELETE SET NULL,
    INDEX idx_conversation_created (conversation_id, created_at DESC)
);
```

#### Attachments Table
```sql
CREATE TABLE attachments (
    id CHAR(36) PRIMARY KEY,
    message_id CHAR(36) NOT NULL,
    file_type ENUM('image', 'document') DEFAULT 'image',
    mime_type VARCHAR(100) NOT NULL,
    file_url TEXT NOT NULL,
    thumbnail_url TEXT,
    dimensions JSON,
    analysis JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
    INDEX idx_message (message_id)
);
```

#### Plants Table
```sql
CREATE TABLE plants (
    id CHAR(36) PRIMARY KEY,
    common_name VARCHAR(255) NOT NULL,
    scientific_name VARCHAR(255),
    care_level ENUM('easy', 'medium', 'hard') NOT NULL,
    light_needs ENUM('low', 'medium', 'bright', 'direct') NOT NULL,
    water_needs ENUM('low', 'medium', 'high') NOT NULL,
    humidity ENUM('low', 'medium', 'high') DEFAULT 'medium',
    temperature_min INT,
    temperature_max INT,
    pet_safe BOOLEAN DEFAULT FALSE,
    child_safe BOOLEAN DEFAULT TRUE,
    size ENUM('small', 'medium', 'large') NOT NULL,
    growth_rate ENUM('slow', 'moderate', 'fast') DEFAULT 'moderate',
    description TEXT,
    care_instructions TEXT,
    image_url TEXT,
    embedding BLOB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FULLTEXT INDEX idx_search (common_name, scientific_name, description),
    INDEX idx_care (care_level),
    INDEX idx_light (light_needs),
    INDEX idx_pet_safe (pet_safe)
);
```

#### Recommendations Table
```sql
CREATE TABLE recommendations (
    id CHAR(36) PRIMARY KEY,
    message_id CHAR(36) NOT NULL,
    plant_id CHAR(36) NOT NULL,
    rank_position INT NOT NULL,
    confidence DECIMAL(5,4),
    reasoning TEXT,
    placement_zone VARCHAR(50),
    placement_details JSON,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
    FOREIGN KEY (plant_id) REFERENCES plants(id) ON DELETE CASCADE,
    UNIQUE KEY uk_message_plant (message_id, plant_id),
    INDEX idx_message_rank (message_id, rank_position)
);
```

#### Message Events Table
```sql
CREATE TABLE message_events (
    id CHAR(36) PRIMARY KEY,
    message_id CHAR(36) NOT NULL,
    event_type VARCHAR(50) NOT NULL,
    event_data JSON NOT NULL,
    sequence INT NOT NULL,
    created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6),

    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE,
    INDEX idx_message_sequence (message_id, sequence)
);
```

---

## 6. Authentication & Authorization

### 6.1 Authentication Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    AUTHENTICATION FLOW DIAGRAM                          │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌─────────┐                                        ┌─────────────┐    │
│  │ Browser │                                        │ Google OAuth│    │
│  └────┬────┘                                        └──────┬──────┘    │
│       │                                                    │           │
│       │ 1. Click "Login with Google"                       │           │
│       │────────────────────────────────────────────────────▶           │
│       │                                                    │           │
│       │ 2. Redirect to /api/v1/auth/google                │           │
│       │───────────┐                                        │           │
│       │           │                                        │           │
│       │           ▼                                        │           │
│       │    ┌──────────────┐                               │           │
│       │    │   Backend    │                               │           │
│       │    │   FastAPI    │                               │           │
│       │    └──────┬───────┘                               │           │
│       │           │                                        │           │
│       │           │ 3. Generate state, redirect to Google  │           │
│       │◀──────────┼────────────────────────────────────────┘           │
│       │           │                                        │           │
│       │ 4. User consents on Google page                   │           │
│       │────────────────────────────────────────────────────▶           │
│       │                                                    │           │
│       │ 5. Google redirects with auth code                │           │
│       │◀───────────────────────────────────────────────────┘           │
│       │                                                    │           │
│       │ 6. Code sent to /api/v1/auth/google/callback      │           │
│       │───────────┐                                        │           │
│       │           │                                        │           │
│       │           ▼                                        │           │
│       │    ┌──────────────┐   7. Exchange code     ┌──────────────┐  │
│       │    │   Backend    │─────────────────────────▶│    Google   │  │
│       │    │              │◀─────────────────────────│   Userinfo  │  │
│       │    │              │   8. User info + token   │     API     │  │
│       │    └──────┬───────┘                         └──────────────┘  │
│       │           │                                                    │
│       │           │ 9. Find/create user in DB                         │
│       │           │ 10. Generate JWT pair                             │
│       │           │                                                    │
│       │ 11. Redirect to frontend with tokens                          │
│       │◀──────────┘                                                    │
│       │                                                                │
│       │ {frontend_url}?access_token=...&refresh_token=...             │
│       │                                                                │
└───────┴────────────────────────────────────────────────────────────────┘
```

### 6.2 JWT Token Structure

**Access Token Claims:**
```json
{
  "sub": "user-uuid-here",
  "type": "access",
  "tier": "free",
  "iat": 1708905600,
  "exp": 1708907400
}
```

**Refresh Token Claims:**
```json
{
  "sub": "user-uuid-here",
  "type": "refresh",
  "iat": 1708905600,
  "exp": 1709510400
}
```

### 6.3 Token Lifetimes

| Token Type | Lifetime | Use Case |
|------------|----------|----------|
| Access Token | 30 minutes | API authentication |
| Refresh Token | 7 days | Obtain new access tokens |
| Anonymous Token | 7 days | Guest session tracking |

### 6.4 Anonymous User Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    ANONYMOUS USER FLOW                                  │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌─────────┐                           ┌─────────────┐                 │
│  │ Browser │                           │   Backend   │                 │
│  └────┬────┘                           └──────┬──────┘                 │
│       │                                       │                         │
│       │ 1. First visit (no cookie)            │                         │
│       │──────────────────────────────────────▶│                         │
│       │                                       │                         │
│       │                                       │ 2. Generate anon token  │
│       │                                       │    Store in Redis:      │
│       │                                       │    anon:{token} →       │
│       │                                       │    {chats:0, ip_hash}   │
│       │                                       │                         │
│       │ 3. Set HttpOnly cookie               │                         │
│       │◀──────────────────────────────────────│                         │
│       │    anon_token={token}                │                         │
│       │    Secure; HttpOnly; SameSite=Strict │                         │
│       │    Max-Age=604800 (7 days)           │                         │
│       │                                       │                         │
│       │ 4. Subsequent requests with cookie    │                         │
│       │──────────────────────────────────────▶│                         │
│       │                                       │                         │
│       │                                       │ 5. Validate token       │
│       │                                       │    Check Redis exists   │
│       │                                       │    Check IP hash match  │
│       │                                       │                         │
│       │ 6. Process request                   │                         │
│       │◀──────────────────────────────────────│                         │
│       │                                       │                         │
│       │ 7. After 2 chats, limit reached      │                         │
│       │──────────────────────────────────────▶│                         │
│       │                                       │                         │
│       │ 8. Return 429 with upgrade prompt    │                         │
│       │◀──────────────────────────────────────│                         │
│       │                                       │                         │
└───────┴───────────────────────────────────────┴─────────────────────────┘
```

### 6.5 User Tiers & Permissions

| Permission | Anonymous | Free (Google) | Premium |
|------------|-----------|---------------|---------|
| View plant catalog | ✅ | ✅ | ✅ |
| Upload images | ✅ | ✅ | ✅ |
| Send messages | ✅ (2 total) | ✅ (5/day) | ✅ (unlimited) |
| Conversation history | ❌ | ✅ | ✅ |
| Priority processing | ❌ | ❌ | ✅ |
| Export recommendations | ❌ | ❌ | ✅ |

---

## 7. AI/ML Pipeline

### 7.1 Orchestration Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                      AI ORCHESTRATION PIPELINE                          │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│                         ┌───────────────────┐                          │
│                         │   User Message    │                          │
│                         │ + Attachments     │                          │
│                         └─────────┬─────────┘                          │
│                                   │                                     │
│                                   ▼                                     │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    INTENT CLASSIFIER                            │   │
│  │  ┌─────────────────────────────────────────────────────────┐   │   │
│  │  │  Rule-Based Patterns (fast):                            │   │   │
│  │  │  • "how do i", "how to" → QA                            │   │   │
│  │  │  • "is this okay", "will this work" → Validate          │   │   │
│  │  │  • "where to put", "best spot" → Placement              │   │   │
│  │  │  • "make it look", "style" → Styling                    │   │   │
│  │  │  • Image + request → RecommendPlace                     │   │   │
│  │  │  • Text-only plant question → Recommend                 │   │   │
│  │  └─────────────────────────────────────────────────────────┘   │   │
│  │  ┌─────────────────────────────────────────────────────────┐   │   │
│  │  │  LLM Fallback (accurate):                               │   │   │
│  │  │  • Multi-class classification prompt                    │   │   │
│  │  │  • 7 intent categories                                  │   │   │
│  │  │  • Returns intent + confidence                          │   │   │
│  │  └─────────────────────────────────────────────────────────┘   │   │
│  └────────────────────────────┬────────────────────────────────────┘   │
│                               │                                         │
│                               ▼                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                      ENGINE ROUTER                              │   │
│  │                                                                 │   │
│  │  Intent          │ Engine Flow                                  │   │
│  │  ─────────────────────────────────────────────────             │   │
│  │  Recommend       │ Engine A (Search)                            │   │
│  │  RecommendPlace  │ Engine A (Search) → Engine C (Placement)     │   │
│  │  Validate        │ Engine B (Validator)                         │   │
│  │  Placement       │ Engine C (Placement)                         │   │
│  │  QA / Styling    │ Direct LLM (no engine)                       │   │
│  │                                                                 │   │
│  └─────┬───────────────────────┬───────────────────────┬───────────┘   │
│        │                       │                       │               │
│        ▼                       ▼                       ▼               │
│  ┌───────────┐          ┌───────────┐          ┌───────────┐          │
│  │ ENGINE A  │          │ ENGINE B  │          │ ENGINE C  │          │
│  │  Search   │          │ Validator │          │ Placement │          │
│  ├───────────┤          ├───────────┤          ├───────────┤          │
│  │• Extract  │          │• Extract  │          │• Analyze  │          │
│  │  filters  │          │  subject  │          │  room     │          │
│  │• Analyze  │          │• Run      │          │• Identify │          │
│  │  image    │          │  checks   │          │  zones    │          │
│  │• Search   │          │• Return   │          │• Calculate│          │
│  │  DB       │          │  verdict  │          │  coords   │          │
│  │• Rank     │          │           │          │           │          │
│  │  results  │          │           │          │           │          │
│  └─────┬─────┘          └─────┬─────┘          └─────┬─────┘          │
│        │                      │                      │                 │
│        └──────────────────────┼──────────────────────┘                 │
│                               │                                         │
│                               ▼                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                  LLM RESPONSE GENERATOR                         │   │
│  │  ┌─────────────────────────────────────────────────────────┐   │   │
│  │  │  Input: Engine outputs + conversation history           │   │   │
│  │  │  Output: Natural language response (streamed)           │   │   │
│  │  │  Model: GPT-4 Turbo (configurable)                      │   │   │
│  │  └─────────────────────────────────────────────────────────┘   │   │
│  └────────────────────────────┬────────────────────────────────────┘   │
│                               │                                         │
│                               ▼                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    STREAM MANAGER                               │   │
│  │  ┌─────────────────────────────────────────────────────────┐   │   │
│  │  │  • Emit events: thinking, token, tool_call, complete    │   │   │
│  │  │  • Broadcast via Redis PubSub                           │   │   │
│  │  │  • Persist events to message_events table               │   │   │
│  │  │  • Deliver to WebSocket clients                         │   │   │
│  │  └─────────────────────────────────────────────────────────┘   │   │
│  └─────────────────────────────────────────────────────────────────┘   │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 7.2 Intent Categories

| Intent | Description | Triggers |
|--------|-------------|----------|
| `recommend` | General plant recommendation | "suggest plants", "what plants" |
| `recommend_place` | Recommend + placement overlay | Image + "recommend" |
| `validate` | Check plant suitability | "is this okay", "will it survive" |
| `placement` | Where to position plants | "where to put", "best spot" |
| `qa` | General plant care questions | "how do I", "how often" |
| `styling` | Aesthetic advice | "make it look", "style tips" |
| `other` | Fallback/unclear | None matched |

### 7.3 Engine A: Search Engine

**Purpose:** Find and rank plants matching user criteria

**Input:**
```json
{
  "query": "low maintenance plants for dark corner",
  "image_analysis": {
    "light_level": "low",
    "space_type": "corner",
    "objects": ["bookshelf", "desk"]
  },
  "filters": {
    "care_level": "easy",
    "light_needs": "low",
    "pet_safe": true
  }
}
```

**Output:**
```json
{
  "plants": [
    {
      "id": "uuid",
      "name": "Snake Plant",
      "score": 0.95,
      "match_reasons": ["low light tolerant", "easy care"]
    }
  ],
  "total_matches": 15
}
```

### 7.4 Engine B: Validator Engine

**Purpose:** Validate plant choices against conditions

**Input:**
```json
{
  "plant": "Fiddle Leaf Fig",
  "conditions": {
    "light": "low",
    "humidity": "low",
    "has_pets": true
  }
}
```

**Output:**
```json
{
  "suitable": false,
  "confidence": 0.88,
  "issues": [
    "Requires bright indirect light",
    "Toxic to cats and dogs"
  ],
  "alternatives": ["Snake Plant", "Spider Plant"],
  "recommendations": [
    "Move to brighter location",
    "Keep out of pet reach"
  ]
}
```

### 7.5 Engine C: Placement Engine

**Purpose:** Generate optimal placement positions

**Input:**
```json
{
  "image_url": "https://...",
  "plants": [
    { "id": "uuid", "name": "Monstera", "light_needs": "bright" }
  ],
  "room_analysis": {
    "windows": [{ "x": 80, "y": 50, "size": "large" }],
    "furniture": [{ "type": "couch", "bounds": {...} }]
  }
}
```

**Output:**
```json
{
  "zones": [
    {
      "id": "zone_1",
      "name": "Near Window",
      "light_level": "bright",
      "bounds": { "x1": 70, "y1": 40, "x2": 90, "y2": 70 }
    }
  ],
  "placements": [
    {
      "plant_id": "uuid",
      "zone_id": "zone_1",
      "position": { "x": 80, "y": 55 },
      "confidence": 0.92
    }
  ]
}
```

### 7.6 Mock Mode

For development without OpenAI costs:

```python
# .env
AI_MOCK_MODE=true
```

When enabled:
- Intent classifier returns static responses
- Engines return predefined plant data
- LLM response generator returns templated text
- Full streaming simulation with delays

---

## 8. Real-Time Communication

### 8.1 WebSocket Protocol

**Connection URL:**
```
wss://api.floramind.app/ws/stream/{conversation_id}?token={access_token}
```

**Authentication:**
- Token passed via query parameter
- Validated on connection
- Anonymous tokens supported

### 8.2 Event Types

```
┌────────────────────────────────────────────────────────────────────────┐
│                    SSE/WEBSOCKET EVENT TYPES                           │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  Event Type    │ Purpose                │ Payload Example              │
│  ─────────────────────────────────────────────────────────────────────│
│                │                        │                              │
│  thinking      │ Agent processing phase │ {                            │
│                │                        │   "phase": "analyzing",      │
│                │                        │   "content": "Analyzing..."  │
│                │                        │ }                            │
│                │                        │                              │
│  tool_call     │ Engine invocation      │ {                            │
│                │                        │   "tool": "search_engine",   │
│                │                        │   "input": { ... }           │
│                │                        │ }                            │
│                │                        │                              │
│  tool_result   │ Engine response        │ {                            │
│                │                        │   "tool": "search_engine",   │
│                │                        │   "output": { ... }          │
│                │                        │ }                            │
│                │                        │                              │
│  token         │ Text streaming         │ {                            │
│                │                        │   "content": "I "            │
│                │                        │ }                            │
│                │                        │                              │
│  complete      │ Final response         │ {                            │
│                │                        │   "content": "Full text...", │
│                │                        │   "recommendations": [...],  │
│                │                        │   "metadata": { ... }        │
│                │                        │ }                            │
│                │                        │                              │
│  error         │ Processing failure     │ {                            │
│                │                        │   "code": "AI_ERROR",        │
│                │                        │   "message": "..."           │
│                │                        │ }                            │
│                │                        │                              │
└────────────────────────────────────────────────────────────────────────┘
```

### 8.3 Event Format (SSE)

```
event: thinking
id: msg_abc123_1
data: {"message_id":"msg_abc123","phase":"analyzing","content":"Analyzing room...","timestamp":"2026-02-24T10:00:01.123Z"}

event: token
id: msg_abc123_2
data: {"message_id":"msg_abc123","content":"I ","timestamp":"2026-02-24T10:00:02.234Z"}

: keep-alive

event: complete
id: msg_abc123_50
data: {"message_id":"msg_abc123","content":"I recommend...","recommendations":[...],"timestamp":"2026-02-24T10:00:30.567Z"}
```

### 8.4 Redis PubSub Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    REDIS PUBSUB BROADCAST                               │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────┐                                                          │
│  │ Client A │◀──WebSocket──┐                                           │
│  └──────────┘              │                                           │
│                            │                                           │
│  ┌──────────┐        ┌─────┴─────┐        ┌─────────────┐             │
│  │ Client B │◀──WS───│ Instance 1│◀──SUB──│             │             │
│  └──────────┘        └───────────┘        │             │             │
│                                           │    Redis    │             │
│  ┌──────────┐        ┌───────────┐        │   PubSub    │             │
│  │ Client C │◀──WS───│ Instance 2│◀──SUB──│             │             │
│  └──────────┘        └───────────┘        │  Channel:   │             │
│                                           │  stream:{id}│             │
│  ┌──────────┐        ┌───────────┐        │             │             │
│  │ Client D │◀──WS───│ Instance 3│◀──SUB──│             │             │
│  └──────────┘        │           │────PUB─▶│             │             │
│                      │ (AI runs  │        └─────────────┘             │
│                      │  here)    │                                     │
│                      └───────────┘                                     │
│                                                                         │
│  Flow:                                                                 │
│  1. AI processing runs on Instance 3                                   │
│  2. Events published to Redis channel stream:{conversation_id}         │
│  3. All instances subscribed to channel                                │
│  4. Events delivered to connected clients on any instance              │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 9. Rate Limiting & Quotas

### 9.1 Tier Limits

| Tier | Daily Limit | Reset Time | Notes |
|------|-------------|------------|-------|
| Anonymous | 2 total | Never | Lifetime limit |
| Free (Google) | 5/day | Midnight UTC | Resets daily |
| Premium | Unlimited | N/A | No restrictions |

### 9.2 Implementation

```python
# Redis key structure
rate_limit:user:{user_id}:{date} = {count}
rate_limit:anon:{token} = {count}

# TTL
- User daily: 24 hours (auto-delete at midnight)
- Anonymous: 7 days (matches session TTL)

# Atomic increment
INCR rate_limit:user:{user_id}:2026-02-24
EXPIRE rate_limit:user:{user_id}:2026-02-24 86400
```

### 9.3 Response Headers

```
X-RateLimit-Limit: 5
X-RateLimit-Remaining: 3
X-RateLimit-Reset: 1708905600
```

### 9.4 Rate Limit Error

**Status:** `429 Too Many Requests`

```json
{
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Daily chat limit reached. Upgrade to premium for unlimited access.",
    "limit": 5,
    "reset_at": "2026-02-25T00:00:00Z"
  }
}
```

---

## 10. File Management

### 10.1 Upload Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         FILE UPLOAD FLOW                                │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌─────────┐        ┌───────────┐        ┌───────────┐                │
│  │ Client  │        │  Backend  │        │  Storage  │                │
│  └────┬────┘        └─────┬─────┘        └─────┬─────┘                │
│       │                   │                    │                       │
│       │ 1. POST /uploads  │                    │                       │
│       │   (multipart)     │                    │                       │
│       │──────────────────▶│                    │                       │
│       │                   │                    │                       │
│       │                   │ 2. Validate:       │                       │
│       │                   │   - File type      │                       │
│       │                   │   - File size      │                       │
│       │                   │   - MIME type      │                       │
│       │                   │                    │                       │
│       │                   │ 3. Extract dims    │                       │
│       │                   │   (Pillow)         │                       │
│       │                   │                    │                       │
│       │                   │ 4. Generate        │                       │
│       │                   │   thumbnail        │                       │
│       │                   │                    │                       │
│       │                   │ 5. Save files      │                       │
│       │                   │───────────────────▶│                       │
│       │                   │                    │                       │
│       │                   │ 6. Store metadata  │                       │
│       │                   │   in uploads table │                       │
│       │                   │   (expires_at set) │                       │
│       │                   │                    │                       │
│       │ 7. Return upload  │                    │                       │
│       │    metadata       │                    │                       │
│       │◀──────────────────│                    │                       │
│       │                   │                    │                       │
│       │ 8. Send message   │                    │                       │
│       │   with upload ID  │                    │                       │
│       │──────────────────▶│                    │                       │
│       │                   │                    │                       │
│       │                   │ 9. Link upload to  │                       │
│       │                   │   message          │                       │
│       │                   │   (clear expires)  │                       │
│       │                   │                    │                       │
└───────┴───────────────────┴────────────────────┴───────────────────────┘
```

### 10.2 File Constraints

| Constraint | Value | Configurable |
|------------|-------|--------------|
| Max file size | 10 MB | `MAX_UPLOAD_SIZE_MB` |
| Allowed types | JPEG, PNG, WebP, HEIC | Hardcoded |
| Thumbnail size | 200x200 px | Hardcoded |
| Expiry (unattached) | 1 hour | `UPLOAD_EXPIRY_HOURS` |

### 10.3 Storage Backends

**Local (Development):**
```
uploads/
├── {uuid}.jpg           # Original
├── {uuid}_thumb.jpg     # Thumbnail
└── ...
```

**S3-Compatible (Production):**
```
s3://bucket-name/uploads/
├── {uuid}.jpg
├── {uuid}_thumb.jpg
└── ...
```

---

## 11. External Integrations

### 11.1 OpenAI

**Endpoints Used:**
- `POST /v1/chat/completions` - LLM responses
- `POST /v1/embeddings` - Plant similarity search

**Configuration:**
```python
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4-turbo  # or gpt-4o, gpt-3.5-turbo
EMBEDDING_MODEL=text-embedding-3-small
```

### 11.2 Google OAuth

**Endpoints:**
- Authorization: `https://accounts.google.com/o/oauth2/v2/auth`
- Token: `https://oauth2.googleapis.com/token`
- Userinfo: `https://www.googleapis.com/oauth2/v2/userinfo`

**Scopes:**
- `openid`
- `email`
- `profile`

### 11.3 Amazon S3

**Operations:**
- `PutObject` - Upload files
- `GetObject` - Download files
- `DeleteObject` - Remove files
- `GeneratePresignedUrl` - Temporary URLs

---

## 12. Configuration & Environment

### 12.1 Environment Variables

```bash
# ==================== APPLICATION ====================
APP_NAME=floramind-backend
APP_ENV=development|staging|production
DEBUG=true|false
LOG_LEVEL=DEBUG|INFO|WARNING|ERROR

# ==================== SERVER ====================
HOST=0.0.0.0
PORT=8000
WORKERS=4
CORS_ORIGINS=["http://localhost:5173","https://floramind.app"]

# ==================== DATABASE ====================
DATABASE_URL=mysql+aiomysql://user:pass@host:3306/floramind
DB_POOL_SIZE=10
DB_MAX_OVERFLOW=20
DB_POOL_TIMEOUT=30

# ==================== REDIS ====================
REDIS_URL=redis://localhost:6379/0
REDIS_MAX_CONNECTIONS=50

# ==================== AUTHENTICATION ====================
JWT_SECRET=your-256-bit-secret-key
JWT_ACCESS_EXPIRY=1800        # 30 minutes
JWT_REFRESH_EXPIRY=604800     # 7 days
GOOGLE_CLIENT_ID=xxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=xxx

# ==================== AI / LLM ====================
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4-turbo
EMBEDDING_MODEL=text-embedding-3-small
AI_MOCK_MODE=false
AI_TIMEOUT=60                  # seconds

# ==================== STORAGE ====================
STORAGE_TYPE=local|s3
UPLOAD_DIR=./uploads
MAX_UPLOAD_SIZE_MB=10
UPLOAD_EXPIRY_HOURS=1
# S3 (if STORAGE_TYPE=s3)
S3_BUCKET=floramind-uploads
S3_REGION=us-east-1
AWS_ACCESS_KEY_ID=xxx
AWS_SECRET_ACCESS_KEY=xxx

# ==================== RATE LIMITS ====================
ANON_CHAT_LIMIT=2
FREE_DAILY_LIMIT=5
PREMIUM_DAILY_LIMIT=              # empty = unlimited

# ==================== ANONYMOUS SESSIONS ====================
ANON_TOKEN_TTL=604800             # 7 days
ANON_MAX_TOKENS_PER_IP=10

# ==================== FRONTEND ====================
FRONTEND_URL=http://localhost:5173
```

### 12.2 Configuration Loading

```python
# app/config.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "floramind-backend"
    debug: bool = False
    database_url: str
    redis_url: str
    jwt_secret: str
    # ... all other settings with defaults

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

settings = Settings()
```

---

## 13. Error Handling

### 13.1 Error Response Format

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable message",
    "details": {
      "field": "additional context"
    }
  }
}
```

### 13.2 Error Codes

| Code | HTTP Status | Description |
|------|-------------|-------------|
| `VALIDATION_ERROR` | 400 | Invalid request data |
| `AUTHENTICATION_REQUIRED` | 401 | Missing/invalid auth |
| `TOKEN_EXPIRED` | 401 | JWT expired |
| `FORBIDDEN` | 403 | Insufficient permissions |
| `NOT_FOUND` | 404 | Resource not found |
| `CONFLICT` | 409 | Resource conflict |
| `RATE_LIMIT_EXCEEDED` | 429 | Quota exhausted |
| `AI_PROCESSING_ERROR` | 500 | AI engine failure |
| `INTERNAL_ERROR` | 500 | Unexpected error |

### 13.3 Exception Hierarchy

```python
class PlantGenieError(Exception):
    """Base exception for all app errors"""
    status_code: int = 500
    code: str = "INTERNAL_ERROR"

class ValidationError(PlantGenieError):
    status_code = 400
    code = "VALIDATION_ERROR"

class AuthenticationError(PlantGenieError):
    status_code = 401
    code = "AUTHENTICATION_REQUIRED"

class AuthorizationError(PlantGenieError):
    status_code = 403
    code = "FORBIDDEN"

class NotFoundError(PlantGenieError):
    status_code = 404
    code = "NOT_FOUND"

class ConflictError(PlantGenieError):
    status_code = 409
    code = "CONFLICT"

class RateLimitError(PlantGenieError):
    status_code = 429
    code = "RATE_LIMIT_EXCEEDED"

class AIProcessingError(PlantGenieError):
    status_code = 500
    code = "AI_PROCESSING_ERROR"
```

---

## 14. Performance & Scalability

### 14.1 Design Principles

- **Async-first:** All I/O operations use async/await
- **Connection pooling:** DB and Redis connections reused
- **Stateless instances:** No local state, Redis for sessions
- **Horizontal scaling:** Add more FastAPI instances behind LB

### 14.2 Connection Pools

| Resource | Pool Size | Max Overflow | Timeout |
|----------|-----------|--------------|---------|
| MySQL | 10 | 20 | 30s |
| Redis | 50 | - | 10s |

### 14.3 Caching Strategy

| Data | Cache Location | TTL | Invalidation |
|------|----------------|-----|--------------|
| User session | Redis | 7 days | On logout |
| Rate limits | Redis | 24 hours | Auto-expire |
| Plant catalog | In-memory | 1 hour | On update |

### 14.4 Performance Targets

| Metric | Target |
|--------|--------|
| API latency (p50) | < 100ms |
| API latency (p99) | < 500ms |
| AI response time | < 30s |
| Concurrent WebSockets | 10,000+ |
| Requests/second | 1,000+ |

---

## 15. Security Requirements

### 15.1 Authentication Security

- JWT signed with HS256 (256-bit secret)
- Tokens stored in httpOnly cookies (browser)
- Access tokens short-lived (30 min)
- Refresh token rotation on use

### 15.2 Input Validation

- Pydantic schemas for all inputs
- File type validation (magic bytes)
- SQL injection prevention (SQLAlchemy ORM)
- XSS prevention (no HTML rendering)

### 15.3 Security Headers

```python
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
X-XSS-Protection: 1; mode=block
Strict-Transport-Security: max-age=31536000; includeSubDomains
Content-Security-Policy: default-src 'self'
```

### 15.4 Abuse Prevention

| Protection | Implementation |
|------------|----------------|
| Rate limiting | Redis counters per user/IP |
| IP tracking | Hash stored (not plain IP) |
| Anonymous abuse | Max tokens per IP |
| Upload scanning | File type validation |

---

## 16. Deployment

### 16.1 Docker Configuration

```dockerfile
# Dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY app/ app/
COPY alembic/ alembic/
COPY alembic.ini .

# Create non-root user
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

# Health check
HEALTHCHECK --interval=30s --timeout=10s \
  CMD curl -f http://localhost:8000/api/v1/health || exit 1

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### 16.2 Docker Compose (Development)

```yaml
version: '3.8'

services:
  api:
    build: .
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=mysql+aiomysql://root:password@db:3306/floramind
      - REDIS_URL=redis://redis:6379/0
    depends_on:
      - db
      - redis
    volumes:
      - ./uploads:/app/uploads

  db:
    image: mysql:8.0
    environment:
      MYSQL_ROOT_PASSWORD: password
      MYSQL_DATABASE: floramind
    volumes:
      - mysql_data:/var/lib/mysql

  redis:
    image: redis:7-alpine
    volumes:
      - redis_data:/data

volumes:
  mysql_data:
  redis_data:
```

### 16.3 Production Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    PRODUCTION DEPLOYMENT                                │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│                         ┌───────────────┐                              │
│                         │  CloudFlare   │                              │
│                         │     CDN       │                              │
│                         └───────┬───────┘                              │
│                                 │                                       │
│                         ┌───────▼───────┐                              │
│                         │     ALB       │                              │
│                         │ (AWS/GCP LB)  │                              │
│                         └───────┬───────┘                              │
│                                 │                                       │
│              ┌──────────────────┼──────────────────┐                   │
│              │                  │                  │                   │
│       ┌──────▼──────┐    ┌──────▼──────┐    ┌──────▼──────┐          │
│       │  FastAPI    │    │  FastAPI    │    │  FastAPI    │          │
│       │  Pod 1      │    │  Pod 2      │    │  Pod N      │          │
│       │  (ECS/K8s)  │    │  (ECS/K8s)  │    │  (ECS/K8s)  │          │
│       └──────┬──────┘    └──────┬──────┘    └──────┬──────┘          │
│              │                  │                  │                   │
│              └──────────────────┼──────────────────┘                   │
│                                 │                                       │
│        ┌────────────────────────┼────────────────────────┐             │
│        │                        │                        │             │
│ ┌──────▼──────┐          ┌──────▼──────┐         ┌──────▼──────┐     │
│ │   Aurora    │          │ ElastiCache │         │     S3      │     │
│ │  MySQL 8.0  │          │   Redis     │         │   Storage   │     │
│ │  Multi-AZ   │          │   Cluster   │         │             │     │
│ └─────────────┘          └─────────────┘         └─────────────┘     │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 17. Testing Strategy

### 17.1 Test Types

| Type | Coverage Target | Framework |
|------|-----------------|-----------|
| Unit | 80%+ | pytest |
| Integration | Key flows | pytest + httpx |
| E2E | Critical paths | Playwright |
| Load | Performance | Locust |

### 17.2 Test Structure

```
tests/
├── unit/
│   ├── test_services/
│   │   ├── test_auth_service.py
│   │   ├── test_message_service.py
│   │   └── ...
│   ├── test_ai/
│   │   ├── test_intent_classifier.py
│   │   ├── test_search_engine.py
│   │   └── ...
│   └── test_utils/
├── integration/
│   ├── test_auth_flow.py
│   ├── test_conversation_flow.py
│   ├── test_streaming.py
│   └── ...
├── e2e/
│   └── test_user_journey.py
├── conftest.py
└── fixtures/
    ├── users.py
    ├── plants.py
    └── ...
```

### 17.3 CI/CD Pipeline

```yaml
# .github/workflows/ci.yml
name: CI

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    services:
      mysql:
        image: mysql:8.0
      redis:
        image: redis:7
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - run: pip install -r requirements.txt
      - run: pytest --cov=app tests/
      - run: ruff check app/
      - run: mypy app/
```

---

## 18. Future Roadmap

### Phase 2: Enhanced AI
- Vision API integration for better image analysis
- Custom fine-tuned plant recommendation model
- Multi-language support

### Phase 3: Social Features
- Share recommendations
- User reviews and ratings
- Plant care reminders

### Phase 4: E-commerce
- Partner nursery integration
- Direct plant purchasing
- Delivery tracking

### Phase 5: Premium Features
- 3D room visualization
- AR plant placement
- Professional consultation booking

---

## Appendix A: API Quick Reference

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| GET | /auth/google | No | Start OAuth |
| GET | /auth/google/callback | No | OAuth callback |
| POST | /auth/refresh | No | Refresh token |
| POST | /auth/logout | Yes | Logout |
| GET | /auth/me | Optional | Current user |
| GET | /auth/usage | Optional | Rate limit status |
| GET | /conversations | Yes | List conversations |
| POST | /conversations | Optional | Create conversation |
| GET | /conversations/{id} | Yes | Get conversation |
| PATCH | /conversations/{id} | Yes | Update conversation |
| DELETE | /conversations/{id} | Yes | Delete conversation |
| GET | /conversations/{id}/messages | Yes | List messages |
| POST | /conversations/{id}/messages | Optional | Send message |
| GET | /messages/{id} | Yes | Get message |
| GET | /messages/{id}/events | Yes | Get events |
| GET | /plants | No | Search plants |
| GET | /plants/{id} | No | Get plant |
| POST | /uploads | Optional | Upload file |
| GET | /uploads/{id} | Yes | Get upload |
| DELETE | /uploads/{id} | Yes | Delete upload |
| WS | /ws/stream/{id} | Yes | Streaming |
| GET | /health | No | Health check |
| GET | /health/ready | No | Readiness |

---

## Appendix B: Glossary

| Term | Definition |
|------|------------|
| **Conversation** | A chat thread containing multiple messages |
| **Engine** | Specialized AI module (Search, Validate, Placement) |
| **Intent** | Classified user goal (recommend, validate, etc.) |
| **Recommendation** | A suggested plant with confidence and reasoning |
| **Placement** | Suggested position (x,y) for a plant in room image |
| **Tier** | User subscription level (anonymous, free, premium) |
| **SSE** | Server-Sent Events for real-time streaming |

---

**Document End**

*This PRD was generated based on comprehensive analysis of the FloraMind Backend codebase.*
