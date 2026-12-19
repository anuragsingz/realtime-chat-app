# PulseChat — System Design Documentation

This document covers the architecture, protocols, data model, scalability, and failure-handling design behind **PulseChat**, designed for SDE interviews and production readiness.

---

## 1. High-Level Architecture

```mermaid
flowchart LR
    ClientA["Browser A (React + TS)"] -->|HTTPS + WSS| LB["Load Balancer / Proxy"]
    ClientB["Browser B (React + TS)"] -->|HTTPS + WSS| LB
    LB --> API1["FastAPI Instance 1\n(REST + WebSocket)"]
    LB --> API2["FastAPI Instance N\n(REST + WebSocket)"]

    API1 <-->|"Pub/Sub: pulsechat:events\nPresence TTL\nRate Limits"| Redis[("Redis 7")]
    API2 <-->|"Pub/Sub: pulsechat:events\nPresence TTL\nRate Limits"| Redis

    API1 <-->|"Pooled SQLAlchemy\nPersist-Before-Broadcast"| PG[("PostgreSQL 16")]
    API2 <-->|"Pooled SQLAlchemy\nPersist-Before-Broadcast"| PG

    API1 -.->|Validated Files| Store["Upload Storage\n(Volume / S3 in prod)"]
    API2 -.->|Validated Files| Store
```

## 2. Low-Level Design (Backend Layers)

| Layer | Responsibility | Key Files |
|---|---|---|
| **Routers** | HTTP/WS parsing, dependency injection, status codes | `app/routers/*.py`, `app/websocket/endpoint.py` |
| **Services** | Business rules, membership/admin RBAC, persist-first orchestration | `app/services/chat_service.py`, `app/services/redis_service.py` |
| **Repositories** | Parameterized SQLAlchemy 2.0 queries, eager loading (`joinedload`), pagination | `app/repositories/chat_repo.py` |
| **Models** | Normalized relational schema with FK cascades & composite indexes | `app/models/*.py` |
| **WebSocket Manager** | Multi-tab socket tracking, Redis Pub/Sub fan-out, presence TTL | `app/websocket/manager.py` |
| **Middleware** | Tiered Redis rate limiter, security headers, CORS | `app/middleware/rate_limit.py` |

## 3. Database Schema & ER Diagram

```mermaid
erDiagram
    USERS ||--o{ REFRESH_TOKENS : "owns"
    USERS ||--o{ CONVERSATION_PARTICIPANTS : "joins"
    CONVERSATIONS ||--o{ CONVERSATION_PARTICIPANTS : "contains"
    CONVERSATIONS ||--o{ MESSAGES : "stores"
    USERS ||--o{ MESSAGES : "sends"
    MESSAGES ||--o{ MESSAGES : "replies_to"
    MESSAGES ||--o{ MESSAGE_RECEIPTS : "tracks"
    USERS ||--o{ MESSAGE_RECEIPTS : "acknowledges"
    MESSAGES ||--o{ ATTACHMENTS : "includes"

    USERS {
        int id PK
        varchar username UK
        varchar email UK
        varchar display_name
        text bio
        varchar avatar_url
        varchar hashed_password
        timestamptz last_seen_at
        timestamptz created_at
    }
    CONVERSATIONS {
        int id PK
        varchar type "direct | group"
        varchar name
        text description
        varchar avatar_url
        varchar direct_key UK "sorted userA:userB"
        timestamptz updated_at
    }
    CONVERSATION_PARTICIPANTS {
        int id PK
        int conversation_id FK
        int user_id FK
        varchar role "admin | member"
        int last_read_message_id
    }
    MESSAGES {
        int id PK
        int conversation_id FK
        int sender_id FK
        text content
        varchar message_type "text | image | file"
        int reply_to_id FK
        boolean is_edited
        boolean is_deleted
        timestamptz created_at
    }
    MESSAGE_RECEIPTS {
        int id PK
        int message_id FK
        int user_id FK
        timestamptz delivered_at
        timestamptz read_at
    }
    ATTACHMENTS {
        int id PK
        int message_id FK
        varchar storage_key UK
        varchar original_name
        varchar mime_type
        int size_bytes
        boolean is_image
    }
    REFRESH_TOKENS {
        int id PK
        int user_id FK
        varchar token_hash UK "SHA-256"
        timestamptz expires_at
        timestamptz revoked_at
    }
```

**Relationship notes:**
- `direct_key` (`"{min_id}:{max_id}"` UNIQUE) guarantees at most one 1-to-1 conversation between any two users, preventing race-condition duplicate DMs.
- `conversation_participants` has a composite unique constraint `(conversation_id, user_id)` and stores `role` (`admin`/`member`) plus `last_read_message_id` for O(log n) unread counting.
- `messages` uses a self-referencing `reply_to_id` FK (`ON DELETE SET NULL`) and soft delete (`is_deleted`) so reply threads never break.

## 4. Authentication Flow (Access + Refresh Rotation)

```mermaid
sequenceDiagram
    participant C as React Client
    participant A as FastAPI Auth
    participant DB as PostgreSQL

    C->>A: POST /api/v1/auth/login
    A->>DB: Verify Argon2id hash
    A->>DB: Store SHA-256(refresh_token)
    A-->>C: access_token (30m) + refresh_token (7d)
    C->>A: API call with Bearer access_token
    A-->>C: 401 Token Expired
    C->>A: POST /api/v1/auth/refresh
    A->>DB: Validate & revoke old refresh token
    Note over A,DB: Reusing a revoked token revokes ALL user sessions
    A->>DB: Store rotated refresh token hash
    A-->>C: New access_token + refresh_token
```

## 5. Message Delivery Flow (Persist-Before-Broadcast)

```mermaid
sequenceDiagram
    participant A as Sender (Tab A)
    participant S1 as FastAPI Replica 1
    participant PG as PostgreSQL
    participant R as Redis Pub/Sub
    participant S2 as FastAPI Replica 2
    participant B as Recipient (Tab B)

    A->>S1: WS message.send {conversation_id, content, client_temp_id}
    S1->>PG: Validate membership & INSERT message (commit)
    PG-->>S1: Persisted message id=42
    S1-->>A: WS message.ack {client_temp_id, message_id: 42}
    S1->>R: PUBLISH pulsechat:events {user_ids, message.new}
    R-->>S1: Fan-out to Replica 1
    R-->>S2: Fan-out to Replica 2
    S2-->>B: WS message.new {id: 42, ...}
    B->>S2: WS receipt.delivered & receipt.read
    S2->>PG: UPSERT message_receipts
    S2->>R: PUBLISH receipt.read
    R-->>S1: Forward to Sender
    S1-->>A: WS receipt.read (blue double checkmark)
```

## 6. REST API Design

- **Auth (`/api/v1/auth`)**: `POST /register`, `POST /login`, `POST /refresh`, `POST /logout`, `GET /me`, `PUT /me`, `POST /me/avatar`
- **Users (`/api/v1/users`)**: `GET /search?q=`
- **Conversations (`/api/v1/conversations`)**: `GET /`, `POST /direct`, `POST /group`, `GET /{id}`, `PATCH /{id}`, `POST /{id}/avatar`, `POST /{id}/participants`, `DELETE /{id}/participants/{uid}`, `GET /{id}/messages?before_id=&limit=`, `POST /{id}/read`, `GET /search/messages?q=`
- **Messages (`/api/v1`)**: `POST /conversations/{id}/messages`, `PATCH /messages/{id}`, `DELETE /messages/{id}`
- **Uploads (`/api/v1/uploads`)**: `POST /`, `GET /files/{storage_key}`
- **System**: `GET /health`, `GET /ready`

## 7. WebSocket Event Protocol (`/ws?token=<access_jwt>`)

| Direction | Event | Payload |
|---|---|---|
| Client → Server | `ping` | `{}` (refreshes Redis presence TTL) |
| Server → Client | `pong` | `{}` |
| Client → Server | `message.send` | `{conversation_id, content, reply_to_id?, attachment_ids?, client_temp_id?}` |
| Server → Client | `message.ack` | `{client_temp_id, message_id, conversation_id}` |
| Server → Client | `message.new` / `message.updated` / `message.deleted` | Serialized `MessageResponse` |
| Bidirectional | `typing.start` / `typing.stop` | `{conversation_id, user_id?}` |
| Bidirectional | `receipt.delivered` | `{message_id, conversation_id?, user_id?}` |
| Bidirectional | `receipt.read` | `{conversation_id, last_read_message_id, message_ids?, user_id?}` |
| Server → Client | `presence.update` | `{user_id, is_online, last_seen_at}` |
| Server → Client | `conversation.updated` | `{conversation_id}` |

## 8. Redis Integration
1. **Pub/Sub (`pulsechat:events`)**: Decouples message fan-out from which replica owns a user's TCP socket.
2. **Presence (`pulsechat:presence:{user_id}`)**: Keys set with `SETEX` TTL (`90s`), refreshed on WS heartbeat `ping` (`25s`), deleted on clean disconnect while writing `last_seen_at` to PostgreSQL.
3. **Rate Limiting (`chat:rl:{tier}:{ip}:{window}`)**: Atomic `INCR` + `EXPIRE` shared across replicas.

## 9. Horizontal Scalability & Load Balancing
- Replicas are stateless for REST and coordinate WebSocket fan-out through Redis Pub/Sub.
- Place an L7 load balancer (Nginx/ALB/Cloudflare) supporting WebSocket `Upgrade` headers in front of multiple FastAPI replicas.
- If a replica dies, clients reconnect automatically with exponential backoff to a healthy replica.

## 10. Database Indexing & Caching Strategies
- Cursor-based message pagination uses `ix_messages_conv_id (conversation_id, id)` — avoids slow `OFFSET` scans on deep chat history.
- Unread badge queries filter `(conversation_id, id > last_read_message_id)` cleanly via the same composite index.
- Participant lookup uses `ix_participants_user_conv (user_id, conversation_id)`.
- Refresh token lookup uses unique B-tree index `ix_refresh_tokens_token_hash`.

## 11. Handling Concurrent Connections, Failures & Reconnection
- FastAPI async WebSocket loop handles thousands of idle sockets per process with minimal memory.
- Client `useChatWebSocket` hook performs **exponential backoff reconnection** (`1s → 2s → 4s → ... → 15s`), **25s heartbeat pings**, and automatically reconnects using the refreshed JWT after `pulsechat:token-refreshed`.
- If WS is temporarily offline when sending, the client gracefully falls back to `POST /api/v1/conversations/{id}/messages`.

## 12. Future Scalability Improvements
- Replace local disk uploads with **S3 / Cloudflare R2** signed URLs for multi-node persistence.
- Switch from Redis Pub/Sub (at-most-once) to **Redis Streams / Kafka** for durable cross-service event replay & offline push notifications (FCM / APNs / Web Push).
- Partition `messages` table by `created_at` or `conversation_id` hash at billions of rows.
- Add **PgBouncer** connection pooling and read replicas for search/history queries.
