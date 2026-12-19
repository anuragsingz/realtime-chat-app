# PulseChat — Production-Ready Real-Time Chat Application

A full-stack, real-time messaging platform built with **React + TypeScript + Tailwind CSS**, **FastAPI + WebSockets**, **PostgreSQL**, **Redis Pub/Sub**, and **Docker**.

---

## Features

- **Authentication & Security**: Argon2id password hashing, JWT access + **refresh token rotation** (SHA-256 hashed in DB with reuse-attack detection), logout revocation, profile editing, and avatar uploads.
- **Real-Time 1-to-1 Messaging**: Native WebSockets with **persist-before-broadcast**, `message.ack`, timestamps, sent/delivered/read double-check receipts, typing indicators, online/offline presence, and `last_seen_at`.
- **Group Chats**: Create groups with description & avatar, admin RBAC (add/remove members, edit group metadata), leave group, and real-time group broadcasting.
- **Rich Messaging**: Reply-to quoted previews, inline edit (`edited`), soft delete, emoji picker, validated image & file sharing (blocks unsafe `.svg`/`.html`/executables), cursor-based history pagination, in-chat message search, and unread badges.
- **Distributed Architecture**: Multi-tab `ConnectionManager` powered by **Redis Pub/Sub** (`pulsechat:events`), Redis TTL presence keys, and shared Redis rate limiting.
- **Modern Responsive UI**: Inspired by WhatsApp Web, Slack, and Discord with persistent dark/light themes, mobile drawer navigation, and toast notifications.

---

## Architecture

```mermaid
flowchart LR
    BrowserA["Browser A (React + TS)"] -->|HTTPS + WSS| API1["FastAPI Replica 1"]
    BrowserB["Browser B (React + TS)"] -->|HTTPS + WSS| API2["FastAPI Replica 2"]
    API1 <-->|"Pub/Sub + Presence + Rate Limit"| Redis[("Redis 7")]
    API2 <-->|"Pub/Sub + Presence + Rate Limit"| Redis
    API1 <-->|"SQLAlchemy 2.0"| PG[("PostgreSQL 16")]
    API2 <-->|"SQLAlchemy 2.0"| PG
```

See the full 15-topic SDE interview breakdown (LLD, ER diagram, auth flow, message delivery sequence, indexing, scaling, failure recovery) in [docs/system-design.md](docs/system-design.md).

---

## Quick Start (Docker Compose)

```bash
cp .env.example .env
# Edit .env to set strong JWT_SECRET_KEY, JWT_REFRESH_SECRET_KEY, and POSTGRES_PASSWORD
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API & Swagger Docs: `http://localhost:8000/docs`
- Readiness Probe: `http://localhost:8000/ready`

---

## Local Development (Without Docker)

### Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in **two different browsers or incognito windows**, register two accounts, search by username, and chat in real time!

---

## Running Tests & Linting

```bash
# Backend
cd backend
ruff check app tests
pytest --cov=app --cov-report=term-missing

# Frontend (TypeScript strict check + Vite production build)
cd frontend
npm run build
```

---

## Deployment Guide

- **Backend (Render / Railway / Fly.io):** Deploy `backend/Dockerfile` using [`render.yaml`](render.yaml) with managed **PostgreSQL** (`DATABASE_URL`) and **Redis** (`REDIS_URL`). Set `JWT_SECRET_KEY`, `JWT_REFRESH_SECRET_KEY`, `PUBLIC_BASE_URL`, and `CORS_ORIGINS`.
- **Frontend (Vercel):** Import the repo with **Root Directory** `frontend` and set `VITE_API_URL` (`https://...`) and `VITE_WS_URL` (`wss://...`). [`frontend/vercel.json`](frontend/vercel.json) handles SPA routing.
- **Persistent uploads:** For multi-node cloud deployments, replace local `uploads/` storage with S3 / Cloudflare R2.

> *Note: This project has been built and verified locally with automated tests; it has not yet been deployed to a public cloud URL.*

---

## Tech Stack

- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS, React Router, Axios, Native WebSockets, Lucide Icons
- **Backend:** Python 3.12, FastAPI, WebSockets, SQLAlchemy 2.0, Pydantic v2, Alembic, Argon2id, PyJWT
- **Data & Infra:** PostgreSQL 16, Redis 7, Docker, Docker Compose, Nginx, GitHub Actions
