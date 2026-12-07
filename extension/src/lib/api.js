// api.js — THE SEAM.
import { extractClaimsFromPageText } from './claim-picker.js';

// Scam scan: mock until Aegis FastAPI is wired. Veritas: calls backend/agents/server.py.
const MOCK_SCAM = false;
/** When true, POST /fact-check on KampongWatch API; falls back to demo if server is down. */
const USE_VERITAS_API = true;
/** When true, POST /phantom/scan-images for face-gated deepfake checks. */
const USE_PHANTOM_API = true;
const BASE = 'http://localhost:8000';
const DEFAULT_MAX_PHANTOM_IMAGES = 6;
const MIN_PHANTOM_IMAGE_PX = 80;

// ── Verdict shape (shared contract with the backend) ───────────────────────
// {
//   tier: 'safe' | 'warn' | 'scam',
//   title: string,            // "LOOKS SAFE" | "SUSPICIOUS" | "LIKELY SCAM"
//   confidence: number,       // 0..1
//   subject: string,          // the url / text checked
//   reasons: string[],        // bullet red-flags / notes
//   scamType?: string,        // Aegis classification, image scans only
// }

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// Deterministic mock verdict so the same URL always reads the same in dev.
function mockVerdictForUrl(url = '') {
  return mockVerdictForPage({ url });
}

// Mock that weighs the URL *and* the extracted page signals together — mirrors
// the real /scan-page contract where the backend gets them at once.
//   text   — cleaned visible text (phrase fingerprints match here reliably)
//   html   — raw markup (structural fingerprints: password fields, schemes)
//   images — [{ src, alt }] collected from the page
function mockVerdictForPage({ url = '', html = '', text = '', images = [] }) {
  const u = url.toLowerCase();
  const h = (html || '').toLowerCase();
  // Phrase checks read the cleaned visible text first, falling back to raw
  // markup so callers that only pass html (legacy) still match.
  const t = ((text || '') + '\n' + (html || '')).toLowerCase();
  const reasons = [];

  // ── URL fingerprints ──
  if (/\.(tk|gq|ml|cf|click|cc)(\/|$)/.test(u)) reasons.push({ w: 2, t: "Uses a free/throwaway TLD common to scams" });
  if (/verify-?account|account-?suspended|reset-?password/.test(u)) reasons.push({ w: 2, t: "Phishing-style 'verify account' link" });
  if (/dbs-?secure|uob-?login|ocbc-?verify|iras-?refund|cpf-?bonus|govt-?grant/.test(u)) reasons.push({ w: 2, t: "Impersonates a Singapore bank / government site" });
  if (/paypa1|paypal[^.]/.test(u)) reasons.push({ w: 2, t: "Look-alike brand domain" });
  if (/claim-?token|airdrop|connect-?wallet/.test(u)) reasons.push({ w: 2, t: "Crypto-drainer URL pattern" });
  if (/payout|voucher|bonus|free|gift|login|otp|urgent|grab-driver/.test(u)) reasons.push({ w: 1, t: "URL mentions a payout / login lure" });

  // ── Page-text fingerprints (cleaned visible text) ──
  if (/enter your otp|one-time password|verification code/.test(t)) reasons.push({ w: 2, t: "Page asks for a one-time password (OTP)" });
  if (/wallet seed|seed phrase|connect your wallet|private key/.test(t)) reasons.push({ w: 2, t: "Page requests a crypto wallet seed / key" });
  if (/verify your (account|identity)|confirm your (details|identity)/.test(t)) reasons.push({ w: 2, t: "Page text pushes you to 'verify your account'" });
  if (/you have won|congratulations|claim your (prize|reward|gift)|lucky draw/.test(t)) reasons.push({ w: 1, t: "Prize / lucky-draw bait in the page text" });
  if (/act now|within \d+ ?(hours|minutes)|limited time|expires (today|soon)/.test(t)) reasons.push({ w: 1, t: "Urgency pressure tactics in the page text" });

  // ── Structural fingerprints (raw markup) ──
  if (/<input[^>]+type=["']?password/.test(h) && !/https:/.test(u)) reasons.push({ w: 1, t: "Password field served over an insecure connection" });

  const score = reasons.reduce((s, r) => s + r.w, 0);
  const tier = score >= 3 ? 'scam' : score >= 1 ? 'warn' : 'safe';
  const list = reasons.map((r) => r.t);

  if (tier === 'scam') {
    return { tier, title: 'LIKELY SCAM', confidence: 0.94, subject: url, reasons: list };
  }
  if (tier === 'warn') {
    return { tier, title: 'SUSPICIOUS', confidence: 0.61, subject: url, reasons: list };
  }
  return {
    tier: 'safe',
    title: 'LOOKS SAFE',
    confidence: 0.88,
    subject: url,
    reasons: ["No known scam fingerprints matched this page."],
  };
}

// ── Public API ─────────────────────────────────────────────────────────────

/** Check a URL for scam indicators. (Aegis / Watchtower URL path) */
export async function scanURL(url) {
  if (MOCK_SCAM) {
    await wait(750);
    return mockVerdictForUrl(url);
  }
  const res = await fetch(`${BASE}/scan-url`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  });
  if (!res.ok) throw new Error(`scan-url ${res.status}`);
  return res.json();
}

/**
 * Check a whole page — URL + extracted signals together. (passive page scan)
 * @param {{url:string, html?:string, text?:string, images?:{src:string,alt:string}[]}} page
 */
export async function scanPage({ url, html = '', text = '', images = [] }) {
  if (MOCK_SCAM) {
    await wait(750);
    return mockVerdictForPage({ url, html, text, images });
  }
  const res = await fetch(`${BASE}/scan-page`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url, html, text, images }),
  });
  if (!res.ok) throw new Error(`scan-page ${res.status}`);
  return res.json();
}

/** Check a screenshot/image for scam content. (Aegis OCR path) */
export async function scanImage(blob) {
  if (MOCK_SCAM) {
    await wait(1100);
    return {
      tier: 'scam',
      title: 'LIKELY SCAM',
      confidence: 0.9,
      subject: 'Screenshot',
      scamType: 'IMPERSONATION_SCAM',
      reasons: [
        "Message impersonates a courier/parcel service",
        "Urgency: 'pay customs fee within 12 hours'",
        "Links to a non-official domain",
      ],
    };
  }
  const form = new FormData();
  form.append('file', blob, 'screenshot.png');
  const res = await fetch(`${BASE}/scan-image`, { method: 'POST', body: form });
  if (!res.ok) throw new Error(`scan-image ${res.status}`);
  return res.json();
}

/** Map Veritas verdict → popup tier colour. */
export function veritasTier(verdict = '') {
  const v = String(verdict).toUpperCase();
  if (v === 'SUPPORTED') return 'safe';
  if (v === 'CONTRADICTED') return 'scam';
  return 'warn';
}

function mockVeritasResult(claim, { offline = false, error = '' } = {}) {
  const c = claim.toLowerCase();
  let verdict = 'UNVERIFIABLE';
  let truth_score = 40;
  let reasoning = 'No strong Singapore official sources matched this claim in demo mode.';
  if (/cpf.*5000|cash payout|living cost|grant|iras refund/.test(c)) {
    verdict = 'PARTIALLY TRUE';
    truth_score = 55;
    reasoning = 'Some payout schemes exist but amounts and eligibility are often misstated in viral posts.';
  }
  if (/circle line.*clos|permanently close|earthquake.*singapore|building.*collapse/.test(c)) {
    verdict = 'CONTRADICTED';
    truth_score = 12;
    reasoning = 'Official LTA and CNA sources do not support a permanent shutdown or major earthquake in Singapore.';
  }
  if (/gov\.sg|official announcement|ministry of health confirmed/.test(c)) {
    verdict = 'SUPPORTED';
    truth_score = 82;
    reasoning = 'Claim aligns with published government communications.';
  }
  return {
    claim,
    interpreted_claim: claim,
    interpretation_note: offline ? 'Veritas API offline — demo result shown.' : 'Demo fact-check (start API server for live Veritas).',
    verdict,
    truth_score,
    confidence_index: truth_score / 100,
    reasoning,
    relevant_sources: ['https://www.gov.sg/', 'https://www.channelnewsasia.com/'],
    recommendation: verdict === 'CONTRADICTED'
      ? 'Do not share — likely false.'
      : 'Verify on gov.sg before forwarding.',
    status: offline ? 'OFFLINE' : 'MOCK',
    errors: error ? [error] : [],
  };
}

/**
 * Search public.claims vector cache for a pre-computed Veritas result.
 * Returns null on miss (404) — caller should run full fact-check.
 */
export async function lookupClaimCache(claim) {
  const text = String(claim || '').trim();
  if (text.length < 15) return null;
  const res = await fetch(`${BASE}/claims-cache/lookup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ claim: text }),
  });
  if (res.status === 404) return null;
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`claims-cache/lookup ${res.status}: ${err}`);
  }
  return res.json();
}

/** Fact-check a single claim — cache first, then full Veritas pipeline on miss. */
export async function factCheck(claim, url = '', { page_flagged = false } = {}) {
  if (!USE_VERITAS_API) {
    await wait(400);
    const row = mockVeritasResult(claim);
    if (row.verdict === 'UNVERIFIABLE') return null;
    return row;
  }
  try {
    // 1. public.claims vector cache (HNSW + match_claims RPC)
    const cached = await lookupClaimCache(claim).catch(() => null);
    if (cached && String(cached.verdict || '').toUpperCase() !== 'UNVERIFIABLE') {
      return { ...cached, claim_checked: claim, page_url: url };
    }

    // 2. Full Veritas pipeline (also checks cache server-side, then stores result)
    const res = await fetch(`${BASE}/fact-check`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ claim, url, page_flagged }),
    });
    if (!res.ok) {
      if (res.status === 422) return null;
      const err = await res.text();
      throw new Error(`fact-check ${res.status}: ${err}`);
    }
    const row = await res.json();
    if (String(row.verdict || '').toUpperCase() === 'UNVERIFIABLE') return null;
    return { ...row, claim_checked: claim };
  } catch (e) {
    await wait(400);
    const row = mockVeritasResult(claim, { offline: true, error: String(e) });
    if (row.verdict === 'UNVERIFIABLE') return null;
    return row;
  }
}

const DEFAULT_MAX_EXTRACT = 5;
const DEFAULT_MAX_CHECK = 5;

function pageBody(text = '', title = '', url = '') {
  return {
    text,
    title,
    url,
    max_extract: DEFAULT_MAX_EXTRACT,
    max_check: DEFAULT_MAX_CHECK,
  };
}

async function extractClaimsFromApi(body) {
  const res = await fetch(`${BASE}/extract-claims`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`extract-claims ${res.status}: ${err}`);
  }
  return res.json();
}

function mockExtractBundle(body) {
  const { claims, to_check, total_extracted } = extractClaimsFromPageText(body.text, body.title, {
    maxExtract: DEFAULT_MAX_EXTRACT,
    maxCheck: DEFAULT_MAX_CHECK,
  });
  if (!to_check.length) {
    return {
      status: 'NO_CLAIMS',
      page_url: body.url,
      claims_found: 0,
      claims_extracted: [],
      to_check: [],
      message: 'Not enough readable text to extract fact-checkable claims.',
    };
  }
  return {
    status: 'OK',
    page_url: body.url,
    claims_found: total_extracted,
    claims_extracted: claims,
    to_check,
    extraction_method: 'heuristic',
  };
}

/**
 * Extract claims, then fact-check each one — calls onUpdate after every step.
 * @param {{ text, title, url, onUpdate?: (partial) => void }} opts
 */
export async function factCheckPageProgressive({
  text = '',
  title = '',
  url = '',
  scamTier = 'safe',
  onUpdate = () => {},
} = {}) {
  const page_flagged = scamTier !== 'safe';
  const body = pageBody(text, title, url);
  let offline = false;

  const push = (partial) => onUpdate({ page_url: url, results: [], ...partial });

  push({
    status: 'EXTRACTING',
    claims_extracted: [],
    claims_found: 0,
    claims_checked: 0,
    progress: { phase: 'extract', done: 0, total: 0 },
  });

  let extracted;
  if (!USE_VERITAS_API) {
    await wait(350);
    extracted = mockExtractBundle(body);
  } else {
    try {
      extracted = await extractClaimsFromApi(body);
    } catch (e) {
      offline = true;
      await wait(200);
      extracted = mockExtractBundle(body);
      extracted.offline_reason = String(e);
    }
  }

  if (extracted.status === 'NO_CLAIMS') {
    push({
      status: 'NO_CLAIMS',
      message: extracted.message,
      claims_extracted: [],
      claims_found: 0,
      claims_checked: 0,
      progress: { phase: 'done', done: 0, total: 0 },
    });
    return;
  }

  const claims = extracted.claims_extracted || [];
  const toCheck = (Array.isArray(extracted.to_check) && extracted.to_check.length)
    ? extracted.to_check
    : claims;
  const total = toCheck.length;

  push({
    status: 'CHECKING',
    claims_extracted: claims,
    claims_to_check: toCheck,
    claims_found: claims.length,
    claims_checked: 0,
    extraction_method: extracted.extraction_method,
    results: [],
    checking_index: null,
    progress: { phase: 'check', done: 0, total },
  });

  const yieldToUI = () => new Promise((resolve) => {
    requestAnimationFrame(() => { setTimeout(resolve, 0); });
  });

  const results = [];
  for (let i = 0; i < total; i += 1) {
    const claim = toCheck[i];
    const rowIndex = i + 1;
    push({
      status: 'CHECKING',
      claims_extracted: claims,
      claims_to_check: toCheck,
      claims_found: claims.length,
      claims_checked: i,
      results: [...results],
      checking_index: rowIndex,
      checking_claim: claim,
      progress: { phase: 'check', done: i, total },
    });
    await yieldToUI();

    let row;
    if (!USE_VERITAS_API) {
      await wait(450);
      row = mockVeritasResult(claim, { offline });
    } else {
      try {
        row = await factCheck(claim, url, { page_flagged });
        if (!row) {
          results.push({
            index: rowIndex,
            claim_checked: claim,
            skipped: true,
            skip_reason: 'unverifiable',
          });
          push({
            status: 'CHECKING',
            claims_extracted: claims,
            claims_to_check: toCheck,
            claims_found: claims.length,
            claims_checked: i + 1,
            results: [...results],
            checking_index: null,
            checking_claim: null,
            progress: { phase: 'check', done: i + 1, total },
          });
          continue;
        }
        if (row.status === 'OFFLINE') offline = true;
      } catch (e) {
        offline = true;
        await wait(200);
        row = mockVeritasResult(claim, { offline: true, error: String(e) });
      }
    }

    if (row?.verdict === 'UNVERIFIABLE') {
      results.push({
        index: rowIndex,
        claim_checked: claim,
        skipped: true,
        skip_reason: 'unverifiable',
      });
      push({
        status: 'CHECKING',
        claims_extracted: claims,
        claims_to_check: toCheck,
        claims_found: claims.length,
        claims_checked: i + 1,
        results: [...results],
        checking_index: null,
        checking_claim: null,
        progress: { phase: 'check', done: i + 1, total },
      });
      continue;
    }

    results.push({
      ...row,
      index: rowIndex,
      claim_checked: claim,
    });

    push({
      status: 'CHECKING',
      claims_extracted: claims,
      claims_to_check: toCheck,
      claims_found: claims.length,
      claims_checked: i + 1,
      results: [...results],
      checking_index: null,
      checking_claim: null,
      progress: { phase: 'check', done: i + 1, total },
    });
  }

  push({
    status: offline ? 'OFFLINE' : 'OK',
    claims_extracted: claims,
    claims_to_check: toCheck,
    claims_found: claims.length,
    claims_checked: total,
    extraction_method: extracted.extraction_method,
    results,
    checking_index: null,
    progress: { phase: 'done', done: total, total },
    errors: extracted.offline_reason ? [extracted.offline_reason] : [],
  });
}

function mockFactCheckPageBundle({ text = '', title = '', url = '' }, { offline = false, error = '' } = {}) {
  const { claims, to_check, total_extracted } = extractClaimsFromPageText(text, title, {
    maxExtract: DEFAULT_MAX_EXTRACT,
    maxCheck: DEFAULT_MAX_CHECK,
  });
  if (!to_check.length) {
    return {
      status: 'NO_CLAIMS',
      page_url: url,
      claims_found: 0,
      claims_extracted: [],
      claims_checked: 0,
      results: [],
      message: 'Not enough readable text to extract fact-checkable claims.',
    };
  }
  return {
    status: offline ? 'OFFLINE' : 'MOCK',
    page_url: url,
    claims_found: total_extracted,
    claims_extracted: claims,
    claims_checked: to_check.length,
    results: to_check.map((claim, i) => ({
      ...mockVeritasResult(claim, { offline, error: i === 0 ? error : '' }),
      index: i + 1,
      claim_checked: claim,
    })),
    errors: error ? [error] : [],
  };
}

/**
 * Extract many claims from page text and fact-check the top-scored ones via Veritas.
 * @returns {{ status, claims_found, claims_extracted, claims_checked, results[] }}
 */
export async function factCheckPage({ text = '', title = '', url = '', maxCheck = DEFAULT_MAX_CHECK } = {}) {
  const body = {
    text,
    title,
    url,
    max_extract: DEFAULT_MAX_EXTRACT,
    max_check: maxCheck,
  };

  if (!USE_VERITAS_API) {
    await wait(500);
    return mockFactCheckPageBundle(body);
  }

  try {
    const res = await fetch(`${BASE}/fact-check-page`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.text();
      throw new Error(`fact-check-page ${res.status}: ${err}`);
    }
    return res.json();
  } catch (e) {
    await wait(500);
    return mockFactCheckPageBundle(body, { offline: true, error: String(e) });
  }
}

/** Keep photos large enough and on http(s) for Phantom. */
export function filterPageImages(images = [], { max = DEFAULT_MAX_PHANTOM_IMAGES } = {}) {
  const seen = new Set();
  const out = [];
  for (const img of images || []) {
    const src = String(img?.src || '').trim();
    if (!src.startsWith('http://') && !src.startsWith('https://')) continue;
    if (seen.has(src)) continue;
    const w = Number(img?.width) || 0;
    const h = Number(img?.height) || 0;
    if (w > 0 && h > 0 && Math.min(w, h) < MIN_PHANTOM_IMAGE_PX) continue;
    seen.add(src);
    out.push({
      src,
      alt: img?.alt || '',
      width: w,
      height: h,
    });
    if (out.length >= max) break;
  }
  return out;
}

function mockPhantomPageScan(images = []) {
  return {
    status: images.length ? 'OK' : 'NO_IMAGES',
    images_found: images.length,
    faces_checked: 0,
    results: images.map((img) => ({
      src: img.src,
      alt: img.alt || '',
      status: 'skipped',
      has_face: false,
      face_count: 0,
      skip_reason: 'demo_mode',
    })),
  };
}

/**
 * Face-gate then deepfake-check scraped page photos via Phantom.
 * @returns {{ status, images_found, faces_checked, results[] }}
 */
export async function scanPagePhantom({
  images = [],
  maxImages = DEFAULT_MAX_PHANTOM_IMAGES,
  onUpdate,
} = {}) {
  const filtered = filterPageImages(images, { max: maxImages });
  const empty = {
    status: 'NO_IMAGES',
    images_found: 0,
    faces_checked: 0,
    results: [],
    message: 'No suitable photos on this page.',
  };

  if (!filtered.length) {
    onUpdate?.(empty);
    return empty;
  }

  const scanning = {
    status: 'SCANNING',
    images_found: filtered.length,
    faces_checked: 0,
    results: [],
    progress: { done: 0, total: filtered.length },
  };
  onUpdate?.(scanning);

  if (!USE_PHANTOM_API) {
    await wait(800);
    const mock = mockPhantomPageScan(filtered);
    onUpdate?.({ ...mock, status: 'DONE' });
    return { ...mock, status: 'DONE' };
  }

  try {
    const res = await fetch(`${BASE}/phantom/scan-images`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ images: filtered, max_images: maxImages }),
    });
    if (!res.ok) {
      const err = await res.text();
      throw new Error(`phantom/scan-images ${res.status}: ${err}`);
    }
    const data = await res.json();
    const done = { ...data, status: 'DONE' };
    onUpdate?.(done);
    return done;
  } catch (e) {
    await wait(500);
    const fallback = {
      ...mockPhantomPageScan(filtered),
      status: 'OFFLINE',
      error: String(e),
      message: 'Phantom API offline — showing demo placeholders.',
    };
    onUpdate?.(fallback);
    return fallback;
  }
}

/** Phantom — deepfake classification on one uploaded image (face-gated). */
export async function checkDeepfake(blob) {
  if (MOCK_SCAM || !USE_PHANTOM_API) {
    await wait(1000);
    return {
      status: 'skipped',
      has_face: false,
      skip_reason: 'demo_mode',
      result: null,
    };
  }
  const form = new FormData();
  form.append('file', blob, 'image.png');
  const res = await fetch(`${BASE}/check-deepfake`, { method: 'POST', body: form });
  if (!res.ok) throw new Error(`check-deepfake ${res.status}`);
  return res.json();
}
