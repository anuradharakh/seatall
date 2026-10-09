# SeatAll POC

Small proof-of-concept for an AI-powered group booking assistant using:

* Expo React Native
* FastAPI
* LangGraph
* Vertex AI (Gemini)
* Google Places API


---

# Architecture

```text
Mobile App
   ↓
FastAPI Backend
   ↓
LangGraph Workflow
   ↓
Gemini (Vertex AI)
   ↓
Google Places API
```

---

# Repo Structure

```text
seatall-poc/
├── apps/
│   ├── api/
│   └── mobile/
├── README.md
└── .gitignore
```

---

# Local Development (quick start)

Requirements:
- **Docker Desktop**
- **Python 3.10+** (3.12 recommended: `brew install python@3.12`)
- **Node.js 20** for the web app (Expo SDK 49): `brew install node@20`, then add `/opt/homebrew/opt/node@20/bin` to your PATH
- **Google Cloud login** for Gemini (Vertex AI): `gcloud auth application-default login` and
  `gcloud auth application-default set-quota-project <GCP_PROJECT_ID>` (gcloud: `brew install --cask google-cloud-sdk`)

Run everything from the repo root — `make help` lists all commands.

```bash
make setup      # apps/api/.venv with Python 3.10+ and requirements; creates apps/api/.env if missing
make db-up      # local Postgres 16 + pgvector (Docker), waits until healthy
make db-check   # API can reach the database; vector / citext / pgcrypto available
make migrate    # create all tables (alembic upgrade head) + LangGraph memory tables
make seed       # load test personas, groups and chats (safe to re-run)
make test-db    # schema tests against the seatall_test database
make api        # API on http://localhost:8080
make booking    # demo booking provider on http://localhost:8090
make web        # web app (Expo) against the local API
make status     # what's running
```

Design docs and the build plan are in [`docs/`](./docs/README.md).

---

# Backend Setup

```bash
cd apps/api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `.env`

```env
GCP_PROJECT_ID=PROJECT_ID
GCP_LOCATION=us-central1
GEMINI_MODEL=gemini-2.5-flash
GOOGLE_PLACES_API_KEY=YOUR_API_KEY
```

Run API:

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8080
```

---

# Mobile Setup

```bash
cd apps/mobile
npm install
npm run start
```

Create `.env`

```env
EXPO_PUBLIC_API_BASE_URL=http://YOUR_IP:8080
```

---

# Demo Prompt

```text
Find casual Japanese restaurants in Chicago for 3 people tonight with a moderate budget
```

---

# Current Features

* Chat-based restaurant discovery
* Gemini preference extraction
* LangGraph orchestration
* Real Google Places API integration
* Mobile recommendation cards

---

# Future Roadmap

* Group consensus scoring
* Multi-user chat
* Calendar sync
* Event APIs
* Booking integrations
* Firestore persistence
* Cloud Run deployment

---
# Application Architecture

```text
                    SeatAll — AI Group Booking Assistant Architecture


 ┌──────────────────────────────────────────────────────────────────────┐
 │                         Mobile App (Expo)                           │
 │                 Group chat UI + recommendation cards                │
 └──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │                    FastAPI Backend (Cloud/API Layer)                │
 │              Request routing + orchestration entrypoint             │
 └──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │                    LangGraph Workflow Orchestrator                  │
 │         Stateful multi-step reasoning + tool execution flow         │
 └──────────────────────────────────────────────────────────────────────┘
                 │                           │
                 │                           │
        ┌────────▼────────┐        ┌────────▼────────┐
        │ Preference      │        │ Group Memory    │
        │ Extraction      │        │ Temporary State │
        │ Gemini Flash    │        │ In-memory store │
        └────────┬────────┘        └─────────────────┘
                 │
                 ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │                  Structured User Intent Extraction                  │
 │    cuisine, budget, vibe, group size, location, dining intent      │
 └──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │                     Google Places API Search Layer                  │
 │             Nearby Search / Text Search / Place Details             │
 └──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │                        Data Normalization Layer                     │
 │      ratings • price level • address • maps URL • geo coords       │
 └──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │                     Gemini Response Generation Layer                │
 │          Conversational recommendation + group suggestions          │
 └──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────────┐
 │                    Recommendation Card Rendering                    │
 │          Chat bubbles + restaurant cards + voting-ready UI         │
 └──────────────────────────────────────────────────────────────────────┘



                    FUTURE MULTI-AGENT EXPANSION LAYER


 ┌─────────────────────┐
 │ Consensus Agent     │
 │ Group utility score │
 └─────────┬───────────┘
           │
 ┌─────────▼───────────┐
 │ Calendar Agent      │
 │ Google Calendar API │
 └─────────┬───────────┘
           │
 ┌─────────▼───────────┐
 │ Booking Agent       │
 │ OpenTable/Event APIs│
 └─────────┬───────────┘
           │
 ┌─────────▼───────────┐
 │ Notification Agent  │
 │ Push + reminders    │
 └─────────────────────┘
```

when we try to open it another time:

```bash
npx expo start --web -c

uvicorn main:app --reload --host 0.0.0.0 --port 8080
```

when we try to open the app:

source .venv/bin/activate

uvicorn main:app --reload --port 8080

#npx expo start --ios