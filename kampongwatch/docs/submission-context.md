# KampongWatch — "Best Use of AI" Submission Context

## The pitch in one line

We built an AI-powered scam-detection platform with AI at every layer of the stack, then used AI to design it, polish it, document it, and now to present it. This submission itself is the final layer.

## What KampongWatch is

A Singapore-focused scam detection and civic fact-checking platform dressed as a hand-drawn 16-bit pixel-art kampong (village). Each building is a tool: the Watchtower checks suspicious links and screenshots, the Community Board shows trending scams, the Report House logs new sightings. Tagline: **Watch · Warn · Protect the Village.** A Chrome extension brings the Watchtower verdict to any page you're browsing.

## AI inside the product (what we shipped)

- **Aegis agent** — a LangGraph pipeline that takes a screenshot of a suspicious chat, runs DocLing OCR, sends the conversation to Llama-3.3-70B on Groq with a Singapore fraud-intelligence persona, validates the verdict with Pydantic, embeds scam indicators with SentenceTransformers, and writes them to Pinecone so the village gets smarter with every scan. The image is deleted after processing.
- **Veritas agent** — a fact-checking pipeline that interprets colloquial Singlish claims ("Circle Line closed", "kena scammed"), generates precise search queries, scrapes CNA RSS and gov.sg sources via Tavily, and grades each claim with a truth score and cited sources.
- **Optimus agent** — orchestration layer serving these pipelines through the backend API.

## AI as our design team

We ran the entire frontend through Claude Code with a stack of specialist skills, each acting like a different senior hire:

- **emil-design-eng** — Emil Kowalski's interface-polish philosophy. We used it on micro-interactions and animation decisions: palm fronds that sway without detaching from trunks, verdict cards that land with weight.
- **impeccable** — UX audits on the Watchtower flow, hierarchy fixes on the verdict screens, error and empty states for the overlay pages.
- **ui-ux-pro-max** — color palettes, font pairings, and layout rules for the day/night village scenes and the extension popup.
- **stop-slop** — every line of UX copy and this very document went through it to strip generic AI phrasing.
- **Magic MCP (21st.dev)** — generated and refined the extension popup's trust-first verdict hero, then we rethemed it into the warm wood-plank kampong style. The commit history shows the trail: "Reimagine extension verdict as a trust-first hero (via Magic MCP)."

The result: an interface with zero UI libraries. Every mountain, lake, palm, and building is hand-tuned SVG, art-directed in conversation with Claude.

## AI as our engineering team

- **Claude Code** handled all high-level editing across the codebase: it built and iterated the React/Vite frontend, the pixel-art SVG component system, and the Chrome extension. We switched models deliberately mid-workflow — Opus for architecture decisions, multi-file refactors, and design reasoning; Sonnet for fast iteration loops on individual components. Matching the model to the task kept quality high where it mattered and velocity high everywhere else.
- **Cursor** hardened the backend: the agent pipelines, the API server connecting Aegis and Veritas to the frontend, error handling and caching (topics cache for the fact-checker).

## AI made this submission

- **Gemini** generated the imagery for the deck and tightened the narration script.
- **Gamma** turned that script into the slides you're viewing.
- **Claude** wrote this context document, drawing on the codebase it helped build.

## Why this deserves the prize

Most teams use AI as a feature. We used it as a colleague at every stage: it detects the scams (Groq + LangGraph + Pinecone), it designed the village (Claude skills + Magic MCP), it wrote the backend glue (Cursor), and it produced this explanation of itself (Gemini + Gamma + Claude). The loop closes: AI explaining AI building AI.
