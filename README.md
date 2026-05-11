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
uvicorn main:app --host 0.0.0.0 --port 8080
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
