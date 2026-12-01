# KampongWatch 🏘️

**Watch · Warn · Protect the Village.**

KampongWatch is a Singapore-focused scam-detection and civic fact-checking platform, wrapped in a hand-drawn 16-bit pixel-art kampong (village). Each building is a tool: paste a link, upload a screenshot or drop in a suspicious message, and get a verdict you can share with your community. A Chrome extension brings the same checks to any page you browse.

## Features

| Building | What it does |
|---|---|
| **Watchtower** | Scam checker for URLs, screenshots and message text |
| **Community Board** | Trending scams and community votes |
| **Report House** | Submit a new scam sighting |
| **Learn Hut** | Short lessons on common scam types, plus the *Sage* tutor |
| **My Logs** | Personal check history and credibility score |
| **Options House** | Language, notifications and settings |

## How it works

Backend agents are built as [LangGraph](https://langchain-ai.github.io/langgraph/) pipelines and served through one FastAPI app.

- **Aegis**: screenshot → DocLing OCR → Llama-3.3-70B (Groq) with an SG fraud-intel persona → Pydantic-validated verdict → scam indicators embedded (MiniLM) and stored in Pinecone. Uploaded images are deleted after processing.
- **Veritas**: claim → colloquial/Singlish interpretation → CNA RSS + gov.sg search (Tavily) → relevance gate → graded verdict with cited sources.
- **Phantom**: deepfake / AI-generated image detection.
- **Sage / Optimus**: Learn-Hut tutor and content pipeline, plus the Daily Briefing.

## Repository layout

```
frontend/            React 18 + Vite SPA, the pixel-art village UI
extension/           Chrome extension (Manifest V3, React + Vite via CRXJS)
backend/agents/      FastAPI server and the agent pipelines
  server.py          API entry point (Swagger at /docs)
  *_agent.py         Aegis, Veritas, Phantom, Sage, Optimus, combo
  samples/           Synthetic sample inputs for local testing
  sql_scripts.sql    Supabase setup (grants, profiles.log)
  claims_cache.sql   Supabase claims vector cache + match_claims()
docs/                Design wireframes and project notes
CLAUDE.md            Architecture notes for AI coding assistants
```

## Getting started

### Prerequisites
Python 3.12, Node.js 18+, and API keys for Groq, Tavily, Pinecone and Supabase (OpenAI for the Sage tutor).

### 1. Backend

```bash
cd backend/agents
python -m venv agents-venv
source agents-venv/bin/activate        # Windows: agents-venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env                   # then fill in your keys
python prefetch_models.py              # optional: pre-download local models

uvicorn server:app --reload --host 0.0.0.0 --port 8000
```

API docs: <http://localhost:8000/docs>

Run the Supabase SQL in `sql_scripts.sql` and `claims_cache.sql` once in your project's SQL editor.

Run an agent on its own:

```bash
python veritas_agent.py                                   # edit the sample claims near the bottom of the file
cp samples/sample_image_notscam.png sample_data/image.png
python aegis_agent.py sample_data/image.png
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev                            # http://localhost:5173 (proxies /api to :8000)
```

Set `VITE_API_BASE` to point at a different backend.

### 3. Chrome extension

```bash
cd extension
npm install
npm run build
```

Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked** and choose `extension/dist`.

## Notes

- Sign-in is basic email/password handled by the backend (Supabase); the extension currently targets `http://localhost:8000` only.
- Large Phantom datasets, model checkpoints and generated caches are git-ignored; see `.gitignore`.
- Keep real keys in `backend/agents/.env` only. It is git-ignored.
