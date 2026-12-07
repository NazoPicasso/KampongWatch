-- ══════════════════════════════════════════════════════════════════════════════
-- KampongWatch — public.claims vector cache extension
-- Run once in Supabase SQL Editor.
--
-- Base table (you already have this):
--   claim_id, webpage_id, user_id, claim_text, status, created_at,
--   vector_embedding vector(384), verdict, truth_score, confidence, sources text
--   + HNSW index claims_vector_idx on vector_embedding
--
-- This migration adds pre-computed Veritas fields + match_claims() RPC.
-- ══════════════════════════════════════════════════════════════════════════════

-- ── Pre-computed Veritas analysis (served on cache hit) ─────────────────────
ALTER TABLE public.claims
  ADD COLUMN IF NOT EXISTS interpreted_claim text;

ALTER TABLE public.claims
  ADD COLUMN IF NOT EXISTS reasoning text;

ALTER TABLE public.claims
  ADD COLUMN IF NOT EXISTS recommendation text;

ALTER TABLE public.claims
  ADD COLUMN IF NOT EXISTS flagged boolean NOT NULL DEFAULT false;

ALTER TABLE public.claims
  ADD COLUMN IF NOT EXISTS page_url text;

ALTER TABLE public.claims
  ADD COLUMN IF NOT EXISTS input_type text;

COMMENT ON COLUMN public.claims.sources IS
  'JSON string array of source URLs, e.g. ["https://www.gov.sg/..."]';

COMMENT ON COLUMN public.claims.vector_embedding IS
  'all-MiniLM-L6-v2 (384-dim) embedding of claim_text — used by match_claims().';

COMMENT ON COLUMN public.claims.flagged IS
  'true when the source page was scam/suspicious at check time.';

COMMENT ON COLUMN public.claims.interpreted_claim IS
  'LLM-disambiguated claim used for search; displayed on cache hit.';

COMMENT ON COLUMN public.claims.reasoning IS
  'Full Veritas reasoning — returned directly on cache hit (no re-run).';

COMMENT ON COLUMN public.claims.recommendation IS
  'Plain-language guidance — returned directly on cache hit.';

-- Veritas text-only checks do not always have a webpage row.
ALTER TABLE public.claims ALTER COLUMN webpage_id DROP NOT NULL;

-- ── Grants (service_role / DB_API_KEY) ───────────────────────────────────────
GRANT SELECT, INSERT ON TABLE public.claims TO service_role;

-- ── Vector similarity search RPC ─────────────────────────────────────────────
-- Uses your existing HNSW index (claims_vector_idx).
-- Only returns showable verdicts (never UNVERIFIABLE).
CREATE OR REPLACE FUNCTION public.match_claims(
  query_embedding vector(384),
  match_threshold float DEFAULT 0.78,
  match_count int DEFAULT 1
)
RETURNS TABLE (
  claim_id uuid,
  claim_text text,
  interpreted_claim text,
  verdict text,
  truth_score smallint,
  confidence real,
  reasoning text,
  recommendation text,
  sources text,
  flagged boolean,
  page_url text,
  similarity float
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    c.claim_id,
    c.claim_text,
    c.interpreted_claim,
    c.verdict,
    c.truth_score,
    c.confidence,
    c.reasoning,
    c.recommendation,
    c.sources,
    c.flagged,
    c.page_url,
    1 - (c.vector_embedding <=> query_embedding) AS similarity
  FROM public.claims c
  WHERE c.vector_embedding IS NOT NULL
    AND c.verdict IS NOT NULL
    AND upper(c.verdict) <> 'UNVERIFIABLE'
    AND 1 - (c.vector_embedding <=> query_embedding) >= match_threshold
  ORDER BY c.vector_embedding <=> query_embedding
  LIMIT match_count;
$$;

GRANT EXECUTE ON FUNCTION public.match_claims(vector, float, int) TO service_role;
