# KampongWatch — CLAUDE.md

## What is KampongWatch?

A **Singapore-focused scam detection and civic fact-checking platform** wrapped in a pixel-art kampong (village) metaphor. Users "enter" buildings to access tools. Tagline: **Watch · Warn · Protect the Village.**

Three surfaces share one backend:
- `frontend/` — React/Vite SPA (the village UI)
- `extension/` — Chrome MV3 extension (popup verdicts for any page, WhatsApp Web hook)
- `backend/agents/` — FastAPI server wrapping the LangGraph agents

## Repository Structure

```
kampongwatch/
├── frontend/                 # React 18 + Vite SPA
│   └── src/  main, app, buildings, nature, pages, tour, login, i18n, api, profile-log, tweaks-panel, styles.css
│       └── watchtower-scan/  # Scan result panels (URL / scam / Veritas / trust gauge)
├── extension/                # Chrome extension (React + Vite via CRXJS)
│   └── src/  background/service-worker, content/ (page extract, whatsapp), lib/ (api, claim-picker, ...), popup/
├── backend/agents/
│   ├── server.py             # FastAPI app (Swagger at /docs) — single entry point
│   ├── aegis_agent.py        # Scam detection: screenshot/text → verdict
│   ├── veritas_agent.py      # Fact-checking: claim → gov.sg/CNA sources → verdict
│   ├── phantom_agent.py      # Deepfake / AI-image detection
│   ├── sage_agent.py         # Conversational Learn tutor
│   ├── optimus_agent.py      # Learn-Hub pipeline (briefing, topics, quiz)
│   ├── combo_agent.py        # Combines Aegis + Veritas inference
│   ├── claim_extract.py, page_fetch.py, scan_policy.py, claims_cache.py, embeddings.py,
│   │   agent_runtime.py, daily_briefing.py, learn_content.py, ingest_learn.py, prefetch_models.py
│   ├── sql_scripts.sql, claims_cache.sql   # Supabase setup
│   ├── .env.example          # Env var template
│   ├── samples/              # Synthetic test inputs
│   └── sample_data/          # Git-ignored scratch dir for local test images
└── docs/                     # Wireframes, mockups, submission notes
```

## Frontend Architecture

**Stack:** React 18 + Vite 6 + vanilla CSS. No UI library. Everything is hand-drawn SVG.

**The village metaphor — buildings map to features:**

| Building | Feature | Component |
|---|---|---|
| **The Watchtower** (centre, elevated) | Scam checker — paste URL / upload screenshot / paste SMS | `WatchtowerPage` |
| **Community Board** (foreground billboard) | Trending scams leaderboard, community votes | `BoardPage` |
| **Report House** (far left) | Submit a new scam sighting | `ReportPage` |
| **Learn Hut** (left inner) | Educational content on scam types | `LearnPage` |
| **My Logs House** (right inner) | Personal check history + karma points | `MyLogsPage` |
| **Options House** (far right) | Notifications, language, kampong settings | `OptionsPage` |

**Scene layers (back to front):**
1. **Sky** — gradient, sun/moon, clouds, stars (night)
2. **Background** — `PixelMountains`: left purple snowcapped peaks, right green pine slope; bases cut off by water
3. **Midground** — `PixelLake`: wide horizontal water band, ripple streaks, sun reflection
4. **Shore details** — rocks in water at the right shoreline
5. **Foreground grass** — `PixelGround`: rolling strip spanning full width, overlaps water
6. **Village** — buildings, stairs, palms, trees, bushes
7. **Billboard** — `PixelBillboard` in front of everything

**Key SVG components in `nature.jsx`:**
- `PixelMountains` — background shoreline ranges
- `PixelLake` — wide horizontal water with depth bands + ripples + sun reflection
- `PixelGround` — rolling grass with dithered tonal bands + dirt path + flowers
- `PixelPalm` — coconut palm with animated frond sway (fix: translate on outer group, rotate on inner group to avoid CSS overriding SVG transform)
- `PixelTree` — oak (pixel blobs) or pine (stacked triangles)
- `PixelCloud` — multi-puff pixel cumulus with drift animation
- `PixelSun` / `PixelStars` — day/night celestial bodies

**Key SVG components in `buildings.jsx`:**
- `PixelWatchtower` — tall stilted tower, the centrepiece
- `PixelReportHouse` — steep-roofed house with a free-standing notice board on posts
- `PixelLearnHut` — wide pagoda-style hut with double eave + hanging lantern
- `PixelLogsHouse` — tall house with balcony
- `PixelSettingsHouse` — options house
- `PixelBillboard` — community board sign with scam leaderboard

**State & routing:** No router library. `openPage` state in `App` determines which overlay is rendered. `LoginGate` wraps everything — email/password sign-in via the backend (`/users`, `/auth/signin`); the session is cached in `localStorage`.

**Tweaks panel:** Development overlay (Claude-hosted editmode protocol) for switching day/night, village layout (linear/clustered), billboard style (rustic/vintage), verdict style (card/score/stamp). The `/*EDITMODE-BEGIN*/…/*EDITMODE-END*/` markers must not be removed.

**Credibility/karma:** Profiles carry a `credibility` score and a `log` of visits, checks and votes (`/profiles/{id}`, `/profiles/{id}/log`). Intended to weight community flags; the weighting logic is still evolving.

---

---

## Backend Architecture

LangGraph pipelines served via FastAPI (`uvicorn server:app --port 8000`). Both web frontend and extension talk to it (`VITE_API_BASE` overrides the frontend base URL; the extension hardcodes `http://localhost:8000`).

### Aegis — scam detection (`aegis_agent.py`)
```
api_gateway → docling_ocr → data_processor → llm_node → output_parser
            → vector_conversion → pinecone_writer → image_deletion → END
```
Validates the image + SHA-256 dedup → DocLing OCR → cleans chat into a conversation string → Llama-3.3-70B (Groq) with an SG fraud-intel persona → Pydantic `ScamAnalysis` → MiniLM embedding (scams only) → Pinecone upsert (`aegis-scam-index`) → image always deleted (privacy).
Scam types: `PHISHING | JOB_SCAM | INVESTMENT_SCAM | LOVE_SCAM | IMPERSONATION_SCAM | LOTTERY_SCAM | LOAN_SCAM | DELIVERY_SCAM | MALWARE | NOT_SCAM | UNKNOWN`.

### Veritas — fact checking (`veritas_agent.py`)
```
main_agent → claim_interpreter → cna_worker → tavily_worker → collator
                                               ├─ llm_node → output_parser
                                               └─ broad_search_worker → output_parser   (fallback)
```
Interprets colloquial SG phrasing into a precise claim + search queries, gathers CNA RSS and gov.sg/ST/CNA (Tavily) sources, applies a relevance gate, then grades against sources only. Verdicts: `SUPPORTED | CONTRADICTED | PARTIALLY TRUE | UNVERIFIABLE`. Results are cached in Supabase (`claims_cache.py`, `claims_cache.sql`).

### Phantom, Sage, Optimus
- **Phantom** — face-gated deepfake / AI-image detection (transformers, MTCNN). Large datasets/checkpoints are git-ignored.
- **Sage** — Learn tutor (OpenAI, grounded in Pinecone-embedded lessons from `learn_content.py`).
- **Optimus** — Daily Briefing, Learn topics and quiz; per-day JSON caches are git-ignored.

### Main API routes (see `/docs` for all)
| Area | Routes |
|---|---|
| Scanning | `POST /scan-url`, `/scan-page`, `/scan-image`, `/scan-text`, `/scan-scam`, `/check-url`, `/phantom/scan-images`, `/check-deepfake`, `/detect-face` |
| Fact-check | `POST /fact-check`, `/fact-check-page`, `/extract-claims`, `/fetch-page`, `/claims-cache/lookup` |
| Community | `POST /flag`, `/cast-vote`, `/submit-appeal`; CRUD on `/webpages`, `/claims`, `/scams`, `/votes`, `/appeals` |
| Users | `POST /users`, `/auth/signin`; `/profiles/{id}`, `/profiles/{id}/log` |
| Learn | `GET /learn/briefing`, `/learn/topics`, `/learn/quiz`; `POST /learn/chat` |
| Misc | `GET /health` |

**Environment variables:** see `backend/agents/.env.example` (Groq, Tavily, OpenAI, Pinecone, Supabase; optional Hugging Face token). Many tuning knobs (`VERITAS_*`, `TAVILY_*`, `PHANTOM_*`, `EMBEDDING_*`, `TORCH_DEVICE`) are read via `os.getenv` with defaults.

---

## Known Gaps / Roadmap
- Auth is basic email/password via the backend; no OAuth, rate limiting or role model yet.
- Karma/credibility weighting of community flags is still evolving.
- Push notifications (FCM) planned for link-spike alerts.
- Weekly pattern feed from ScamShield / IRAS / SPF anti-scam sources.
- Mobile app; extension currently targets `localhost:8000` only.

## Development Setup

```bash
# Backend
cd backend/agents
python -m venv agents-venv && source agents-venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # fill in keys
uvicorn server:app --reload --host 0.0.0.0 --port 8000

# Frontend
cd frontend && npm install && npm run dev        # http://localhost:5173

# Extension
cd extension && npm install && npm run build     # load extension/dist unpacked in chrome://extensions
```

Run an agent standalone: `python veritas_agent.py` or `python aegis_agent.py sample_data/image.png` (copy a file from `samples/` into `sample_data/` first).

## Important Code Notes

- **`/*EDITMODE-BEGIN*/…/*EDITMODE-END*/` markers in `app.jsx`** — these are for the Claude tweaks-panel host protocol. Do not remove them.
- **Palm crown animation fix** — `PixelPalm` uses a wrapper `<g transform="translate(0,-trunkH)">` (static) around an inner `<g className="palm-crown">` (animated). This is intentional: CSS `transform: rotate()` in the animation would override the SVG `transform` attribute if they were on the same element, dropping the crown to the trunk base.
- **The `StubPage` component** — exported from `pages.jsx` but not used in routing; left as scaffolding.
- **`.gitignore`** — `.env` files (see `backend/agents/.env.example`), virtualenvs, `node_modules/`, `dist/`, model caches and Phantom data/checkpoints are intentionally excluded.
