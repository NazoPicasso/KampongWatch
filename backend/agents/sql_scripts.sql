-- Grants for FastAPI backend (service_role / DB_API_KEY)

GRANT USAGE ON SCHEMA public TO service_role;

-- appeals
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.appeals TO service_role;

-- profiles
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.profiles TO service_role;

-- FK checks on appeals INSERT
GRANT SELECT ON TABLE public.webpages TO service_role;

-- ── profiles.log (My Logs JSON history) ─────────────────────────────────────
-- Run once in Supabase SQL Editor.
-- Stores an array of entries: visit | check | vote (see server.py ProfileLogEntry).

ALTER TABLE public.profiles
ADD COLUMN IF NOT EXISTS log jsonb NOT NULL DEFAULT '[]'::jsonb;

COMMENT ON COLUMN public.profiles.log IS
  'JSON array of user activity for My Logs: visits (url+flag), scam checks (url+verdict), board votes (target+vote+at).';

-- Optional: index if you later query inside JSON (not required for read-whole-column pattern)
-- CREATE INDEX IF NOT EXISTS profiles_log_gin ON public.profiles USING gin (log);

-- ── Veritas vector storage (veritas_agent.py vector_storage_node) ────────────
-- Run once in Supabase SQL Editor.
-- Veritas checks text claims (not webpages), so webpage_id must be nullable.
-- Without this, every Veritas INSERT into claims will fail with a NOT NULL violation.

ALTER TABLE public.claims ALTER COLUMN webpage_id DROP NOT NULL;

-- Grant Veritas read/write on claims + scams via service_role key
GRANT SELECT, INSERT ON TABLE public.claims TO service_role;
GRANT INSERT ON TABLE public.scams  TO service_role;

-- ── Claims vector cache (claims_cache.sql) ───────────────────────────────────
-- Run backend/agents/claims_cache.sql in Supabase SQL Editor.
-- Adds interpreted_claim, reasoning, recommendation, flagged, page_url,
-- input_type + match_claims() RPC on your existing public.claims HNSW index.
-- Veritas + POST /claims-cache/lookup read this table before running Groq.
