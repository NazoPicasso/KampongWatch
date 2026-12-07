// Extract multiple fact-checkable claims from scraped page text (mirrors backend/claim_extract.py).

const SG_SIGNALS = /singapore|cpf|iras|govt|government|payout|grant|scam|bank|mrt|lta|circle line|minister|parliament|hdb|medisave|bonus|refund|earthquake|closed down|free money|eligible|announced|official|pofma|spf/i;

const NOISE = /cookie|subscribe|sign up|click here|privacy policy|terms of use|all rights reserved|javascript|enable cookies|accept all|follow us on|share this|read more:|skip to content|log in|sign in/i;

const BULLET = /^[\-\*•●▪]\s*|^\d{1,3}[\.\)]\s*/;

const MIN_LEN = 18;
const MAX_LEN = 480;
const MAX_EXTRACT = 5;
const DEFAULT_CHECK = 5;

function normalize(s) {
  return String(s || '').replace(/\s+/g, ' ').trim();
}

function scoreLine(line) {
  let s = 0;
  if (SG_SIGNALS.test(line)) s += 4;
  if (/\$|S\$|\d{3,}/.test(line)) s += 2;
  if (/[.!?]$/.test(line)) s += 1;
  if (/\b(will|must|all|every|never|always|only)\b/i.test(line)) s += 1;
  if (/official|announced|reports|warning|eligible|confirmed/i.test(line)) s += 2;
  if (/\b(is|are|was|were|has|have)\b/i.test(line)) s += 1;
  return s;
}

function isDuplicate(candidate, kept) {
  const c = candidate.toLowerCase();
  for (const k of kept) {
    const kl = k.toLowerCase();
    if (c === kl) return true;
    if (c.length > 40 && kl.length > 40 && (c.includes(kl) || kl.includes(c))) return true;
    const cw = new Set(c.split(/\s+/));
    const kw = new Set(kl.split(/\s+/));
    if (cw.size >= 6 && kw.size >= 6) {
      let inter = 0;
      cw.forEach((w) => { if (kw.has(w)) inter += 1; });
      if (inter / Math.min(cw.size, kw.size) > 0.82) return true;
    }
  }
  return false;
}

function addCandidate(raw, bucket) {
  const s = normalize(raw.replace(BULLET, ''));
  if (s.length < MIN_LEN || s.length > MAX_LEN) return;
  if (NOISE.test(s)) return;
  bucket.push(s);
}

function splitSentences(block) {
  return block.split(/(?<=[.!?])\s+|\n+/).map((p) => p.trim()).filter(Boolean);
}

/**
 * @returns {{ claims: string[], to_check: string[], total_extracted: number }}
 */
export function extractClaimsFromPageText(
  text = '',
  title = '',
  { maxExtract = MAX_EXTRACT, maxCheck = DEFAULT_CHECK } = {},
) {
  const raw = [];

  const t = normalize(title);
  if (t.length >= MIN_LEN && t.length <= MAX_LEN) raw.push(t);

  const body = String(text || '');
  for (const line of body.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    if (trimmed.length >= MIN_LEN && trimmed.length <= MAX_LEN) {
      addCandidate(trimmed, raw);
    } else if (trimmed.length > MAX_LEN) {
      for (const sent of splitSentences(trimmed)) addCandidate(sent, raw);
    }
  }

  const flat = normalize(body);
  if (flat) {
    for (const sent of splitSentences(flat)) addCandidate(sent, raw);
  }

  const unique = [];
  for (const c of raw) {
    if (!isDuplicate(c, unique)) unique.push(c);
  }

  const ranked = unique
    .map((c) => ({ c, s: scoreLine(c) }))
    .sort((a, b) => b.s - a.s || b.c.length - a.c.length)
    .map((x) => x.c);

  if (!ranked.length && flat.length >= MIN_LEN) ranked.push(flat.slice(0, MAX_LEN));

  const claims = ranked.slice(0, maxExtract);
  return {
    claims,
    to_check: claims.slice(0, maxCheck),
    total_extracted: claims.length,
  };
}

/** @deprecated use extractClaimsFromPageText */
export function pickClaimFromPageText(text = '', title = '') {
  const { to_check } = extractClaimsFromPageText(text, title, { maxCheck: 1 });
  return to_check[0] || '';
}
