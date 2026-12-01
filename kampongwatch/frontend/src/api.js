// api.js — KampongWatch backend (FastAPI on port 8000)

const API_BASE = import.meta.env.VITE_API_BASE
  || (import.meta.env.DEV ? '/api' : 'http://localhost:8000');

const DEFAULT_MAX_EXTRACT = 5;
const DEFAULT_MAX_CHECK = 3;

async function parseError(res) {
  let detail = `Request failed (${res.status})`;
  try {
    const data = await res.json();
    if (typeof data.detail === 'string') detail = data.detail;
    else if (data.detail?.message) detail = data.detail.message;
    else if (data.msg) detail = data.msg;
    else if (data.error_description) detail = data.error_description;
    else if (typeof data.detail === 'object') detail = JSON.stringify(data.detail);
  } catch (_) {
    /* keep default */
  }
  throw new Error(detail);
}

export async function signUp({ email, password, user_name }) {
  const res = await fetch(`${API_BASE}/users`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email,
      password,
      user_name,
      credibility: 0,
      email_confirm: true,
    }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function signIn({ email, password }) {
  const res = await fetch(`${API_BASE}/auth/signin`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function getProfile(userId) {
  const res = await fetch(`${API_BASE}/profiles/${userId}`);
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function getProfileLog(userId, { entryType, limit = 200 } = {}) {
  const params = new URLSearchParams();
  if (entryType) params.set('entry_type', entryType);
  if (limit) params.set('limit', String(limit));
  const qs = params.toString();
  const res = await fetch(`${API_BASE}/profiles/${userId}/log${qs ? `?${qs}` : ''}`);
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function appendProfileLog(userId, entries) {
  const res = await fetch(`${API_BASE}/profiles/${userId}/log`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ entries }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Learn Hut — Optimus agent ──────────────────────────────────────

export async function getLearnBriefing({ refresh = false } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10_000);
  try {
    const res = await fetch(`${API_BASE}/learn/briefing${refresh ? '?refresh=true' : ''}`, {
      signal: controller.signal,
    });
    if (!res.ok) await parseError(res);
    return res.json();
  } finally {
    clearTimeout(timer);
  }
}

export async function optimusChat(message, history = [], topic = '') {
  const res = await fetch(`${API_BASE}/learn/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, history, topic }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function getLearnTopics({ refresh = false } = {}) {
  const res = await fetch(`${API_BASE}/learn/topics${refresh ? '?refresh=true' : ''}`);
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function getLearnQuiz() {
  const res = await fetch(`${API_BASE}/learn/quiz`);
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Webpages (read-only from frontend) ──────────────────────────────

export async function listWebpages({ url } = {}) {
  const qs = url ? `?url=${encodeURIComponent(url)}` : '';
  const res = await fetch(`${API_BASE}/webpages${qs}`);
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Claims (read-only from frontend) ────────────────────────────────

// Pass a webpage_id to scope to one page, or omit it for the newest claims
// across the village (the Board's Top Trending Misinformation feed).
export async function listClaims(webpage_id, { limit } = {}) {
  const params = new URLSearchParams();
  if (webpage_id) params.set('webpage_id', webpage_id);
  if (limit) params.set('limit', String(limit));
  const qs = params.toString();
  const res = await fetch(`${API_BASE}/claims${qs ? `?${qs}` : ''}`);
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Scams (read-only from frontend) ─────────────────────────────────

export async function listScams({ webpage_id, scam_type, reported_by, limit } = {}) {
  const params = new URLSearchParams();
  if (webpage_id) params.set('webpage_id', webpage_id);
  if (scam_type) params.set('scam_type', scam_type);
  if (reported_by) params.set('reported_by', reported_by);
  if (limit) params.set('limit', String(limit));
  const qs = params.toString();
  const res = await fetch(`${API_BASE}/scams${qs ? `?${qs}` : ''}`);
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Votes & appeals by webpage_id (single backend call each) ─────────

export async function createVote({ webpage_id, user_id, vote_type }) {
  const res = await fetch(`${API_BASE}/votes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ webpage_id, user_id, vote_type }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

export async function createAppeal({ webpage_id, user_id, reason }) {
  const res = await fetch(`${API_BASE}/appeals`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ webpage_id, user_id, reason }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Compound actions (server handles all DB orchestration) ───────────

/** Flag a URL as a scam. Server finds-or-creates the webpage row then logs the scam. */
export async function flagWebpage({ webpage_url, webpage_site_name, user_id, scam_type, description, confidence_score }) {
  const res = await fetch(`${API_BASE}/flag`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ webpage_url, webpage_site_name, user_id, scam_type, description, confidence_score }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

/** Cast a vote on a URL. Server finds-or-creates the webpage row then records the vote. */
export async function castVote({ webpage_url, webpage_site_name, user_id, vote_type }) {
  const res = await fetch(`${API_BASE}/cast-vote`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ webpage_url, webpage_site_name, user_id, vote_type }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

/** Appeal a flagged URL. Server finds-or-creates the webpage row then creates the appeal. */
export async function submitAppeal({ webpage_url, webpage_site_name, user_id, reason }) {
  const res = await fetch(`${API_BASE}/submit-appeal`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ webpage_url, webpage_site_name, user_id, reason }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Aegis — screenshot scam scan ────────────────────────────────────

/** Watchtower screenshot path — returns tier / reasons / confidence. */
export async function scanImage(file) {
  const form = new FormData();
  form.append('file', file, file.name || 'screenshot.png');
  const res = await fetch(`${API_BASE}/scan-image`, { method: 'POST', body: form });
  if (!res.ok) await parseError(res);
  return res.json();
}

/** Full Aegis payload + optional scams-table write (Report House, logged-in users). */
export async function scanScam({ file, reported_by, webpage_id } = {}) {
  const form = new FormData();
  form.append('image', file);
  if (reported_by) form.append('reported_by', reported_by);
  if (webpage_id) form.append('webpage_id', webpage_id);
  const res = await fetch(`${API_BASE}/scan-scam`, { method: 'POST', body: form });
  if (!res.ok) await parseError(res);
  return res.json();
}

// ── Veritas — URL fact-check ────────────────────────────────────────

/**
 * Watchtower URL path — fetches the page and runs Veritas on its claims.
 * Returns { tier, title, confidence, reasons, fact_check, page_url, ... }.
 */
export async function checkUrl(url, { max_check = DEFAULT_MAX_CHECK } = {}) {
  const res = await fetch(`${API_BASE}/check-url`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url: String(url || '').trim(), max_check }),
  });
  if (!res.ok) await parseError(res);
  return res.json();
}

/** Search public.claims vector cache for a pre-computed Veritas result. */
export async function lookupClaimCache(claim) {
  const text = String(claim || '').trim();
  if (text.length < 15) return null;
  const res = await fetch(`${API_BASE}/claims-cache/lookup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ claim: text }),
  });
  if (res.status === 404) return null;
  if (!res.ok) await parseError(res);
  return res.json();
}

export { API_BASE };
