// pages.jsx
import React from 'react';
import { getLoginName, clearLogin, getSession } from './login.jsx';
import { getProfile, getProfileLog, getLearnBriefing, optimusChat, getLearnQuiz, getLearnTopics,
  scanImage, checkUrl, flagWebpage, castVote, submitAppeal, listScams, listWebpages, listClaims } from './api.js';
import { canLog, formatLogWhen, logCheck, logVote, logVisit, logTrivia } from './profile-log.js';
import { LANGS, useT } from './i18n.js';
// Overlay pages: WatchtowerPage (scam check), BoardPage (community feed), Stub.

/* ──────────────────────────────────────────────────────────────────
   Watchtower — scam-check
   Inputs: URL paste, Screenshot upload, SMS / message text
   Output: Verdict card (3 styles available via Tweaks)
   ──────────────────────────────────────────────────────────────────*/

function apiToWatchtowerResult(apiRes, inputLabel) {
  const tier = apiRes.tier || 'warn';
  const flags = [...(apiRes.reasons || [])];
  if (apiRes.scamType && apiRes.scamType !== 'NOT_SCAM' && apiRes.scamType !== 'UNKNOWN') {
    flags.push(`Scam type: ${String(apiRes.scamType).replace(/_/g, ' ')}`);
  }
  const seed = (inputLabel?.length || 0) + flags.length;
  const totalVotes = 80 + (seed % 700);
  const scamFrac = tier === "scam" ? 0.78 + ((seed % 18) / 100)
                  : tier === "warn" ? 0.55 + ((seed % 25) / 100)
                  : 0.12 + ((seed % 15) / 100);
  const red = Math.round(totalVotes * scamFrac);
  const green = totalVotes - red;
  const okPoints = tier === "safe"
    ? ["No major scam indicators detected by Aegis"]
    : [];
  return {
    tier,
    flags,
    okPoints,
    red,
    green,
    total: totalVotes,
    input: inputLabel || apiRes.subject || 'Scanned content',
    confidence: apiRes.confidence,
    scanId: apiRes.scan_id,
    messageCount: apiRes.message_count,
    aegisErrors: apiRes.errors || [],
    scamType: apiRes.scamType,
  };
}

function WatchtowerPage({ onClose, verdictStyle = "card" }) {
  const { t } = useT();
  const [tab, setTab] = React.useState("url");
  const [url, setUrl] = React.useState("");
  const [screenshot, setScreenshot] = React.useState(null);
  const [screenshotPreview, setScreenshotPreview] = React.useState(null);
  const [result, setResult] = React.useState(null);
  const [veritas, setVeritas] = React.useState(null);
  const [veritasBusy, setVeritasBusy] = React.useState(false);
  const [loading, setLoading] = React.useState(false);
  const [scanError, setScanError] = React.useState("");

  const fileRef = React.useRef(null);

  const logResult = (logUrl, inputType, analysis) => {
    if (!canLog()) return;
    logCheck({
      url: logUrl,
      input_type: inputType,
      verdict: analysis.tier,
      reasons: analysis.flags,
      summary: analysis.flags[0] || (analysis.tier === "safe" ? "No major red flags" : "Watchtower scan"),
    }).catch(() => {});
  };

  // Screenshot tab → real Aegis backend scan; URL → Veritas fact-check.
  const onCheck = async () => {
    setScanError("");
    if (tab === "screenshot") {
      if (!screenshot?.file) return;
      setLoading(true);
      setResult(null);
      setScanError("");
      try {
        const scan = await scanImage(screenshot.file);
        const analysis = apiToWatchtowerResult(scan, screenshot.filename || scan.subject || "screenshot");
        setResult(analysis);
        logResult(screenshot.filename || "screenshot", "screenshot", analysis);
      } catch (err) {
        setScanError(err.message || "Aegis could not read that screenshot. Is the API running on port 8000?");
      } finally {
        setLoading(false);
      }
      return;
    }

    // URL tab → real Veritas backend: fetch the page, extract & fact-check claims.
    if (tab === "url") {
      const target = url.trim();
      if (!target) return;
      setLoading(true);
      setResult(null);
      setVeritas(null);
      setVeritasBusy(true);
      try {
        const fc = await checkUrl(target);
        const analysis = apiToWatchtowerResult(fc, fc.page_title || target);
        setResult(analysis);
        setVeritas(fc.fact_check || null);
        logResult(fc.page_url || target, "url", analysis);
      } catch (err) {
        setScanError(err.message || "Veritas could not check that link. Is the API running on port 8000?");
      } finally {
        setLoading(false);
        setVeritasBusy(false);
      }
      return;
    }
  };

  const onFile = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setScreenshot({ filename: f.name, size: f.size, file: f });
    setScanError("");
    setResult(null);
    if (screenshotPreview) URL.revokeObjectURL(screenshotPreview);
    setScreenshotPreview(URL.createObjectURL(f));
  };

  React.useEffect(() => () => {
    if (screenshotPreview) URL.revokeObjectURL(screenshotPreview);
  }, [screenshotPreview]);

  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className="scroll-panel">
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>

        {/* Pixel-art watchtower banner */}
        <svg
          viewBox="0 0 640 88"
          width="100%"
          height="88"
          style={{ display: 'block', marginBottom: 18, imageRendering: 'pixelated', shapeRendering: 'crispEdges' }}
          xmlns="http://www.w3.org/2000/svg"
        >
          {/* Banner background — dark wood planks */}
          <rect x="0" y="0" width="640" height="88" fill="var(--wood-darkest)" />
          {/* Plank lines */}
          {[22, 44, 66].map((py, i) => (
            <rect key={i} x="0" y={py} width="640" height="2" fill="var(--roof-dark)" opacity="0.7" />
          ))}
          {/* Subtle vignette sides */}
          <rect x="0" y="0" width="30" height="88" fill="var(--roof-dark)" opacity="0.4" />
          <rect x="610" y="0" width="30" height="88" fill="var(--roof-dark)" opacity="0.4" />

          {/* ── SPOTLIGHT BEAMS from tower window ── */}
          <polygon points="518,44 240,10 160,78" fill="var(--window-glow)" opacity="0.08" />
          <polygon points="518,44 280,4 180,84" fill="var(--window-glow)" opacity="0.05" />
          <polygon points="518,44 310,18 260,70" fill="var(--window-glow)" opacity="0.10" />

          {/* ── PIXEL TOWER SILHOUETTE (right side) ── */}
          {/* stilts */}
          <rect x="498" y="56" width="7" height="28" fill="var(--wood-dark)" />
          <rect x="498" y="56" width="3" height="28" fill="var(--wood-darkest)" />
          <rect x="543" y="56" width="7" height="28" fill="var(--wood-dark)" />
          <rect x="546" y="56" width="3" height="28" fill="var(--wood-darkest)" />
          {/* cross brace */}
          <polygon points="498,60 550,74 550,78 498,64" fill="var(--trunk-dark)" />
          <polygon points="550,60 498,74 498,78 550,64" fill="var(--trunk-dark)" />
          {/* floor cap */}
          <rect x="492" y="54" width="66" height="5" fill="var(--wood-darkest)" />
          {/* body walls */}
          <rect x="496" y="28" width="58" height="28" fill="var(--wood-light)" />
          <rect x="540" y="28" width="14" height="28" fill="var(--wood-mid)" />
          {/* plank line */}
          <rect x="496" y="42" width="58" height="2" fill="var(--wood-dark)" opacity="0.55" />
          {/* big eye window */}
          <rect x="507" y="32" width="30" height="20" fill="var(--window)" stroke="var(--wood-darkest)" strokeWidth="2" />
          <rect x="521" y="32" width="2" height="20" fill="var(--wood-darkest)" />
          <rect x="507" y="41" width="30" height="2" fill="var(--wood-darkest)" />
          {/* eye glow */}
          <circle cx="522" cy="42" r="6" fill="var(--window-glow)" opacity="0.9" />
          <circle cx="522" cy="42" r="3" fill="var(--window)" />
          <circle cx="520" cy="40" r="1" fill="var(--paper)" />
          {/* deck */}
          <rect x="488" y="22" width="74" height="8" fill="var(--wood-darkest)" />
          {[0,0.2,0.4,0.6,0.8,1].map((p,i) => (
            <rect key={i} x={488+74*p-1} y="24" width="2" height="6" fill="var(--wood-dark)" />
          ))}
          {/* roof */}
          <polygon points="488,22 525,2 562,22" fill="var(--roof-mid)" />
          <polygon points="488,22 562,22 556,22 492,22" fill="var(--roof-dark)" />
          <polygon points="492,20 525,4 528,4 493,20" fill="var(--roof-light)" />
          {/* shingle lines */}
          <line x1="491" y1="15" x2="559" y2="15" stroke="var(--roof-dark)" strokeWidth="1.5" opacity="0.7" />
          <line x1="494" y1="10" x2="556" y2="10" stroke="var(--roof-dark)" strokeWidth="1.5" opacity="0.6" />
          {/* flag pole */}
          <rect x="524" y="-6" width="2" height="10" fill="var(--wood-darkest)" />
          <polygon points="526,-6 540,-2 526,2" fill="var(--accent-red)" />

          {/* ── LEFT TEXT CONTENT ── */}
          <text x="30" y="30" fontFamily="'Press Start 2P',monospace" fontSize="11" fill="var(--paper)" letterSpacing="0.06em">{t('watchtower.heading')}</text>
          <text x="30" y="50" fontFamily="'Press Start 2P',monospace" fontSize="8" fill="var(--window-glow)" letterSpacing="0.04em">{t('watchtower.subheading')}</text>

          {/* Small eye emblem */}
          <rect x="30" y="60" width="26" height="16" rx="0" fill="none" stroke="var(--paper)" strokeWidth="2" />
          <circle cx="43" cy="68" r="5" fill="var(--paper)" />
          <circle cx="43" cy="68" r="2.5" fill="var(--wood-darkest)" />
          <circle cx="42" cy="67" r="1" fill="var(--paper)" />
          {/* scan line */}
          <line x1="56" y1="68" x2="90" y2="68" stroke="var(--window-glow)" strokeWidth="1.5" strokeDasharray="4 3" opacity="0.7" />

          {/* decorative nail heads on panel border */}
          {[16, 160, 304, 448, 592].map((nx, i) => (
            <circle key={i} cx={nx} cy="6" r="3" fill="var(--metal-shine)" />
          ))}
          {[16, 160, 304, 448, 592].map((nx, i) => (
            <circle key={i} cx={nx} cy="82" r="3" fill="var(--metal-shine)" />
          ))}
          {/* top and bottom border strips */}
          <rect x="0" y="0" width="640" height="3" fill="var(--roof-mid)" />
          <rect x="0" y="85" width="640" height="3" fill="var(--roof-mid)" />
        </svg>

        <div className="tabs">
          <div className={`tab ${tab === "url" ? "active" : ""}`}        onClick={() => { setTab("url"); setResult(null); setVeritas(null); }}>{t('watchtower.tab.url')}</div>
          <div className={`tab ${tab === "screenshot" ? "active" : ""}`} onClick={() => { setTab("screenshot"); setResult(null); setVeritas(null); }}>{t('watchtower.tab.screenshot')}</div>
        </div>

        {tab === "url" && (
          <div>
            <div className="field-label">{t('watchtower.url.label')}</div>
            <input
              className="field-input"
              type="text"
              placeholder="https://verify-account-dbs.tk/login"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && onCheck()}
            />
            <div style={{ marginTop: 8, fontSize: 'var(--fs-xs)', fontFamily: 'var(--font-body)', color: 'var(--wood-mid)' }}>
              {t('watchtower.url.hint')}
            </div>
            <div style={{ marginTop: 8, fontSize: 'var(--fs-sm)', fontFamily: 'var(--font-display)', color: 'var(--wood-mid)' }}>
              try one: {" "}
              <a style={linkLike} onClick={() => setUrl("https://verify-account-dbs-secure.tk/login")}>fake bank</a> {" · "}
              <a style={linkLike} onClick={() => setUrl("https://sgpost-track-package.com/pay-fee")}>fake delivery</a> {" · "}
              <a style={linkLike} onClick={() => setUrl("https://www.singpost.com")}>real one</a>
            </div>
          </div>
        )}

        {tab === "screenshot" && (
          <div>
            <div className="field-label">{t('watchtower.screenshot.label')}</div>
            <input ref={fileRef} type="file" accept="image/*" onChange={onFile} style={{ display: 'none' }} />
            <div className="upload-zone" onClick={() => fileRef.current?.click()}>
              {screenshotPreview ? (
                <img
                  src={screenshotPreview}
                  alt="Screenshot preview"
                  className="upload-preview"
                />
              ) : (
                <span className="icon">[ + ]</span>
              )}
              {screenshot
                ? <span>{screenshot.filename} — ready for Aegis</span>
                : <span>Click to upload a screenshot of the suspicious message or site</span>}
            </div>
            <div style={{ marginTop: 8, fontSize: 'var(--fs-xs)', fontFamily: 'var(--font-body)', color: 'var(--wood-mid)' }}>
              {t('watchtower.screenshot.hint')}
            </div>
          </div>
        )}

        <button className="btn-primary" onClick={onCheck} disabled={loading || veritasBusy}>
          {loading
            ? (tab === "screenshot" ? t('watchtower.btn.aegis') : t('watchtower.btn.looking'))
            : veritasBusy ? t('watchtower.btn.veritas') : t('watchtower.btn.idle')}
        </button>

        {scanError && (
          <div className="login-error" role="alert" style={{ marginTop: 14 }}>{scanError}</div>
        )}

        {result && (
          <>
            {tab === "screenshot" && result.messageCount > 0 && (
              <div className="aegis-meta" style={{ marginTop: 14, fontSize: 'var(--fs-xs)', fontFamily: 'var(--font-body)', color: 'var(--wood-mid)' }}>
                Aegis read {result.messageCount} message{result.messageCount === 1 ? '' : 's'} from the screenshot.
              </div>
            )}
            {verdictStyle === "score" ? <VerdictScore r={result} /> :
             verdictStyle === "stamp" ? <VerdictStamp r={result} /> :
                                        <VerdictCard r={result} />}
            {tab === "url" && veritas && <VeritasClaims veritas={veritas} />}
          </>
        )}
      </div>
    </div>
  );
}

const linkLike = {
  color: 'var(--roof-mid)',
  cursor: 'pointer',
  textDecoration: 'underline',
  fontFamily: 'var(--font-display)',
  fontSize: 'var(--fs-xs)',
};

/* ───── Veritas per-claim breakdown (URL fact-check) ───── */
function veritasVerdictTier(verdict) {
  const v = String(verdict || '').toUpperCase();
  if (v === 'CONTRADICTED') return 'scam';
  if (v === 'PARTIALLY TRUE') return 'warn';
  if (v === 'SUPPORTED') return 'safe';
  return 'warn';
}

function VeritasClaims({ veritas }) {
  const results = (veritas?.results || []).filter((r) => r && r.claim);
  if (!results.length) {
    const msg = veritas?.message
      || (veritas?.status === 'NO_CLAIMS'
        ? 'Veritas found no fact-checkable claims on this page.'
        : null);
    if (!msg) return null;
    return (
      <div className="veritas-claims" style={{ marginTop: 14 }}>
        <div className="field-label">VERITAS FACT-CHECK</div>
        <p style={{ fontFamily: 'var(--font-body)', fontSize: 'var(--fs-sm)', color: 'var(--wood-mid)' }}>{msg}</p>
      </div>
    );
  }
  return (
    <div className="veritas-claims" style={{ marginTop: 16 }}>
      <div className="field-label">VERITAS FACT-CHECK — {results.length} CLAIM{results.length === 1 ? '' : 'S'}</div>
      <ul className="risk-list" style={{ listStyle: 'none', padding: 0 }}>
        {results.map((r, i) => {
          const sources = r.relevant_sources || [];
          return (
            <li key={i} style={{ marginBottom: 12, paddingBottom: 12, borderBottom: i < results.length - 1 ? '1px solid var(--wood-light)' : 'none' }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap' }}>
                <span className={`verdict-strip ${veritasVerdictTier(r.verdict)}`} style={{ padding: '2px 8px', fontSize: 'var(--fs-2xs)', display: 'inline-block' }}>
                  {String(r.verdict || 'UNVERIFIABLE').replace(/_/g, ' ')}
                </span>
                {r.truth_score != null && (
                  <span style={{ fontSize: 'var(--fs-xs)', fontFamily: 'var(--font-display)', color: 'var(--wood-mid)' }}>
                    truth {r.truth_score}/100
                  </span>
                )}
              </div>
              <p style={{ margin: '6px 0', fontFamily: 'var(--font-body)', fontSize: 'var(--fs-sm)', color: 'var(--wood-darkest)' }}>
                "{r.claim}"
              </p>
              {r.reasoning && (
                <p style={{ margin: '4px 0', fontFamily: 'var(--font-body)', fontSize: 'var(--fs-xs)', color: 'var(--wood-mid)' }}>
                  {r.reasoning}
                </p>
              )}
              {sources.length > 0 && (
                <div style={{ marginTop: 4, fontSize: 'var(--fs-2xs)', fontFamily: 'var(--font-display)' }}>
                  {sources.slice(0, 4).map((src, si) => (
                    <a key={si} href={src} target="_blank" rel="noopener noreferrer" style={{ ...linkLike, display: 'block', wordBreak: 'break-all' }}>
                      {src}
                    </a>
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/* ───── Verdict variants ───── */
function tierLabel(t) {
  return t === 'scam' ? 'LIKELY SCAM' : t === 'warn' ? 'SUSPICIOUS' : 'LOOKS SAFE';
}
function tierIcon(t) {
  return t === 'scam' ? '✕' : t === 'warn' ? '!' : '✓';
}

function VerdictCard({ r }) {
  const redPct = (r.red / r.total) * 100;
  return (
    <div className="verdict">
      <div className={`verdict-strip ${r.tier}`}>
        <span>{tierIcon(r.tier)}  {tierLabel(r.tier)}</span>
        <span style={{ fontSize: 'var(--fs-2xs)', opacity: 0.9 }}>{r.flags.length} risk factor{r.flags.length === 1 ? '' : 's'}</span>
      </div>
      <div className="verdict-body">
        <p className="url-line">"{r.input.slice(0, 110)}{r.input.length > 110 ? '...' : ''}"</p>
        <ul className="risk-list">
          {r.flags.map((f, i) => <li key={`f${i}`}>{f}</li>)}
          {r.okPoints.map((o, i) => <li key={`o${i}`} className="ok">{o}</li>)}
          {!r.flags.length && !r.okPoints.length && <li className="ok">No common scam patterns detected</li>}
        </ul>
        <div style={{ marginTop: 12, fontFamily: 'var(--font-display)', fontSize: 'var(--fs-xs)', color: 'var(--wood-mid)' }}>
          NEIGHBOURS WHO CHECKED THIS
        </div>
        <div className="vote-bar-row">
          <div className="vote-bar">
            <div className="red"   style={{ width: `${redPct}%` }} />
            <div className="green" style={{ width: `${100 - redPct}%` }} />
          </div>
        </div>
        <div className="vote-meta">
          <span>{r.red} flagged as scam</span>
          <span>{r.green} said it's fine</span>
        </div>
      </div>
    </div>
  );
}

function VerdictScore({ r }) {
  const score = r.confidence != null
    ? Math.round(
        r.tier === 'safe' ? 60 + r.confidence * 40
        : r.tier === 'scam' ? Math.max(0, Math.round(40 * (1 - r.confidence)))
        : Math.round(50 + (1 - r.confidence) * 25)
      )
    : Math.max(0, 100 - r.flags.length * 22);
  const C = 2 * Math.PI * 38;
  const dash = C * (score / 100);
  // warn tier uses --warn-ink (dark amber) so the score text/ring stay
  // legible on the cream paper; the old #d68b1a failed contrast (~2.1:1).
  const color = score < 40 ? 'var(--accent-red)' : score < 70 ? 'var(--warn-ink)' : 'var(--accent-green)';
  const redPct = (r.red / r.total) * 100;
  return (
    <div className="verdict">
      <div className="score-layout">
        <div className="score-circle">
          <svg viewBox="0 0 100 100">
            <circle cx="50" cy="50" r="38" fill="none" stroke="var(--paper-shade)" strokeWidth="10" />
            <circle cx="50" cy="50" r="38" fill="none" style={{ stroke: color }} strokeWidth="10"
              strokeDasharray={`${dash} ${C}`} strokeLinecap="butt" />
          </svg>
          <div className="score-text" style={{ color }}>{score}</div>
        </div>
        <div style={{ flex: 1 }}>
          <div style={{ fontFamily: 'var(--font-display)', fontSize: 'var(--fs-sm)', color, marginBottom: 4 }}>
            TRUST SCORE
          </div>
          <div style={{ fontFamily: 'var(--font-body)', fontSize: 'var(--fs-md)', color: 'var(--wood-darkest)', marginBottom: 10 }}>
            {tierLabel(r.tier)} — {r.flags.length} risk factor{r.flags.length === 1 ? '' : 's'} found
          </div>
          <div style={{ fontFamily: 'var(--font-display)', fontSize: 'var(--fs-2xs)', color: 'var(--wood-mid)', marginBottom: 4 }}>
            VILLAGE CONSENSUS
          </div>
          <div className="vote-bar" style={{ height: 14 }}>
            <div className="red"   style={{ width: `${redPct}%` }} />
            <div className="green" style={{ width: `${100 - redPct}%` }} />
          </div>
          <div className="vote-meta" style={{ marginTop: 4 }}>
            <span>{r.red} flagged</span><span>{r.green} cleared</span>
          </div>
        </div>
      </div>
      <div className="verdict-body" style={{ borderTop: '3px solid var(--wood-darkest)' }}>
        <p className="url-line">"{r.input.slice(0, 110)}{r.input.length > 110 ? '...' : ''}"</p>
        <ul className="risk-list">
          {r.flags.map((f, i) => <li key={`f${i}`}>{f}</li>)}
          {r.okPoints.map((o, i) => <li key={`o${i}`} className="ok">{o}</li>)}
          {!r.flags.length && !r.okPoints.length && <li className="ok">No common scam patterns detected</li>}
        </ul>
      </div>
    </div>
  );
}

function VerdictStamp({ r }) {
  const stampClass = r.tier === 'safe' ? 'safe' : r.tier === 'warn' ? 'warn' : '';
  const stampText = r.tier === 'scam' ? 'SCAM' : r.tier === 'warn' ? 'CAUTION' : 'CLEARED';
  const redPct = (r.red / r.total) * 100;
  return (
    <div className="verdict">
      <div className="stamp-card">
        <div className={`stamp ${stampClass}`}>{stampText}</div>
        <div style={{ fontFamily: 'var(--font-display)', fontSize: 'var(--fs-xs)', color: 'var(--wood-mid)', letterSpacing: '0.05em', marginBottom: 6 }}>
          INSPECTION REPORT
        </div>
        <div style={{ fontFamily: 'var(--font-body)', fontSize: 'var(--fs-md)', color: 'var(--wood-mid)', marginBottom: 14, paddingRight: 110, wordBreak: 'break-all' }}>
          "{r.input.slice(0, 90)}{r.input.length > 90 ? '...' : ''}"
        </div>
        <ul className="risk-list" style={{ marginBottom: 14 }}>
          {r.flags.map((f, i) => <li key={`f${i}`}>{f}</li>)}
          {r.okPoints.map((o, i) => <li key={`o${i}`} className="ok">{o}</li>)}
          {!r.flags.length && !r.okPoints.length && <li className="ok">No common scam patterns detected</li>}
        </ul>
        <div style={{ fontFamily: 'var(--font-display)', fontSize: 'var(--fs-2xs)', color: 'var(--wood-mid)', marginBottom: 4 }}>
          VILLAGE VOTES — {r.total} CHECKED
        </div>
        <div className="vote-bar" style={{ height: 14 }}>
          <div className="red"   style={{ width: `${redPct}%` }} />
          <div className="green" style={{ width: `${100 - redPct}%` }} />
        </div>
        <div className="vote-meta">
          <span>{r.red} flagged as scam</span>
          <span>{r.green} said it's fine</span>
        </div>
      </div>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────
   Community Board page
   ──────────────────────────────────────────────────────────────────*/

// Decorative-only preview shown on the village billboard SVG (cosmetic signage,
// not real community data — the live board pulls from the backend below).
const BILLBOARD_PREVIEW = [
  { label: "Fake DBS login",     red: 9, green: 1 },
  { label: "Fake parcel fee",    red: 8, green: 2 },
  { label: "Fake tax refund",    red: 7, green: 2 },
];

// Map a claim's verification status to a display badge.
const CLAIM_STATUS_META = {
  verified_false: { label: "CONFIRMED FALSE", cls: "scam" },
  verified_true:  { label: "VERIFIED TRUE",   cls: "safe" },
  unverified:     { label: "UNVERIFIED",      cls: "warn" },
};

function timeAgo(iso) {
  if (!iso) return "";
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "";
  const sec = Math.floor((Date.now() - then.getTime()) / 1000);
  if (sec < 60) return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  return `${Math.floor(sec / 86400)}d ago`;
}

/* ── Appeal island: a small modal to write down why you're appealing ── */
function AppealModal({ subject, onCancel, onSubmit }) {
  const [reason, setReason] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");

  const submit = async () => {
    if (!reason.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      await onSubmit(reason.trim());
    } catch (err) {
      setError(err.message || "Could not submit the appeal. Try again.");
      setBusy(false);
    }
  };

  return (
    <div className="appeal-island-backdrop" onClick={(e) => e.target.classList.contains("appeal-island-backdrop") && onCancel()}>
      <div className="appeal-island" role="dialog" aria-modal="true">
        <div className="appeal-island-title">⚖ APPEAL THIS FLAG</div>
        <div className="appeal-island-subject">{subject}</div>
        <div className="field-label" style={{ marginTop: 12 }}>WHY SHOULD THIS BE RE-REVIEWED?</div>
        <textarea
          className="field-input"
          rows={4}
          autoFocus
          placeholder="e.g. This is our official company site — the flag is a false positive."
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        {error && <div className="login-error" role="alert" style={{ marginTop: 8 }}>{error}</div>}
        <div className="appeal-island-actions">
          <button className="btn-ghost" onClick={onCancel} disabled={busy}>CANCEL</button>
          <button className="btn-primary" onClick={submit} disabled={!reason.trim() || busy}>
            {busy ? "SUBMITTING…" : "SUBMIT APPEAL"}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ── One board row (works for both a scam and a misinformation claim) ──
   The title is collapsed to a few lines by default; an expand toggle reveals
   the full text plus the row's database fields (`details`) and any source. */
function BoardRow({ rank, title, subtitle, badge, badgeCls, when, subjectKey, subjectName, details = [], sourceUrl, onVote, onAppeal }) {
  const [vote, setVote] = React.useState(() =>
    localStorage.getItem(`vote:${subjectKey}`) || null // 'up' | 'down' | null
  );
  const [appealed, setAppealed] = React.useState(() =>
    localStorage.getItem(`appealed:${subjectKey}`) === "1"
  );
  const [expanded, setExpanded] = React.useState(false);

  // One vote per user: clicking the active arrow does nothing; the other switches.
  const cast = (direction) => {
    if (vote === direction) return;
    setVote(direction);
    localStorage.setItem(`vote:${subjectKey}`, direction);
    onVote?.(subjectKey, subjectName, direction);
  };

  const score = vote === "up" ? 1 : vote === "down" ? -1 : 0;
  const tags = [subtitle, when ? `logged ${when}` : null].filter(Boolean);
  const hasMore = details.length > 0 || !!sourceUrl;

  return (
    <div className="bc-card">
      <div className="bc-header">
        <div className="bc-rank">#{rank}</div>
        <div className={`bc-verdict ${badgeCls}`}>{badge}</div>
      </div>
      <div className="bc-body">
        <div className={`bc-title ${expanded ? "" : "bc-clamp"}`}>{title}</div>
        {hasMore && (
          <button
            className="bc-expand"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
          >
            <span className={`bc-expand-chevron ${expanded ? "open" : ""}`}>▾</span>
            {expanded ? "Hide details" : "Show details"}
          </button>
        )}
        {expanded && hasMore && (
          <div className="bc-details">
            {details.map((d, i) => (
              <div key={i} className="bc-detail-row">
                <span className="bc-detail-label">{d.label}</span>
                <span className="bc-detail-value">{d.value}</span>
              </div>
            ))}
            {sourceUrl && (
              <div className="bc-detail-row">
                <span className="bc-detail-label">Source</span>
                <a className="bc-detail-link" href={sourceUrl} target="_blank" rel="noopener noreferrer">
                  {sourceUrl}
                </a>
              </div>
            )}
          </div>
        )}
        {tags.length > 0 && (
          <div className="bc-tags">
            {tags.map((t, i) => <span key={i} className="bc-tag">{t}</span>)}
          </div>
        )}
        <div className="bc-vote-panel">
          <button
            className={`bc-vote up ${vote === "up" ? "active" : ""}`}
            onClick={() => cast("up")}
            title="Agree — this is real"
            aria-label="Upvote"
          >▲</button>
          <div className={`bc-score ${vote === "up" ? "pos" : vote === "down" ? "neg" : ""}`}>
            {score > 0 ? `+${score}` : score}
          </div>
          <button
            className={`bc-vote down ${vote === "down" ? "active" : ""}`}
            onClick={() => cast("down")}
            title="Disagree"
            aria-label="Downvote"
          >▼</button>
        </div>
        <button
          className={`bc-appeal ${appealed ? "done" : ""}`}
          onClick={() => onAppeal?.(subjectKey, subjectName, title, () => setAppealed(true))}
          disabled={appealed}
          title="Appeal this flag"
        >
          {appealed ? "⚔ APPEALED" : "⚔ APPEAL DECISION"}
        </button>
      </div>
    </div>
  );
}

function BoardPage({ onClose, vintage = false }) {
  const { useState, useEffect } = React;
  const { t } = useT();
  const [tab, setTab] = useState("misinfo");
  const [claims, setClaims] = useState([]);
  const [scams, setScams] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [appealFor, setAppealFor] = useState(null); // { webpageId, title, markDone }
  const [toast, setToast] = useState(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        setError("");
        const [claimRows, scamRows] = await Promise.all([
          listClaims(undefined, { limit: 50 }),
          listScams({ limit: 50 }),
        ]);
        if (cancelled) return;
        // Deduplicate claims by claim_text — Veritas writes a new row every run.
        // Also defend against scraped junk: drop placeholders and anything that
        // looks like leaked credentials / .env contents so it never renders.
        const SECRET_RE = /(api[_-]?key|sb_secret|sb_publishable|secret|\.env|bearer\s|eyJ[A-Za-z0-9_-]{10})/i;
        const seen = new Set();
        const unique = (Array.isArray(claimRows) ? claimRows : []).filter(c => {
          const t = (c.claim_text || "").trim();
          const verdict = String(c.verdict || "").toUpperCase();
          if (!t || t === "NONE" || t === "[redacted]" || seen.has(t)) return false;
          if (verdict === "UNVERIFIABLE") return false;
          if (SECRET_RE.test(t)) return false;
          seen.add(t);
          return true;
        });
        setClaims(unique);
        // Same secret/junk guard for the scams feed (description field).
        const cleanScams = (Array.isArray(scamRows) ? scamRows : []).filter(s => {
          const d = (s.description || "").trim();
          if (d === "[redacted]" || SECRET_RE.test(d)) return false;
          return true;
        });
        setScams(cleanScams);
      } catch (err) {
        if (!cancelled) setError(err.message || "Could not load the community board.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // Each board row gets a stable proxy webpage (kw://claim/<id> or kw://scam/<id>).
  // The server's compound endpoints find-or-create that webpage, then persist the
  // vote/appeal against it — so rows with no real source URL still save to Supabase.
  const handleVote = (subjectKey, subjectName, vote) => {
    if (!vote) return; // un-voting — nothing to persist
    const session = getSession();
    if (!session || session.isGuest || !session.user_id) return;
    logVote({ target: subjectKey, vote }).catch(() => {});
    castVote({ webpage_url: subjectKey, webpage_site_name: subjectName, user_id: session.user_id, vote_type: vote })
      .catch(() => {});
  };

  // Open the appeal island for any row; the modal's onSubmit does the backend call.
  const openAppeal = (subjectKey, subjectName, title, markDone) => {
    const persist = () => {
      markDone?.();
      localStorage.setItem(`appealed:${subjectKey}`, "1");
    };
    setAppealFor({ subjectKey, subjectName, title, markDone: persist });
  };

  const submitAppealReason = async (reason) => {
    const session = getSession();
    if (!session || session.isGuest || !session.user_id) {
      throw new Error("Sign in to submit an appeal.");
    }
    const { subjectKey, subjectName, markDone } = appealFor;
    await submitAppeal({ webpage_url: subjectKey, webpage_site_name: subjectName, user_id: session.user_id, reason });
    markDone?.();
    setAppealFor(null);
    setToast("Appeal submitted — a moderator will review this flag.");
    setTimeout(() => setToast(null), 2800);
  };

  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className={`scroll-panel board-page ${vintage ? 'vintage' : ''}`}>
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>
        <div className="panel-title">{t('page.board.title')}</div>
        <div className="panel-subtitle">What the village has flagged, straight from the watchtower records. Vote to add your voice, or appeal a flag you think is wrong.</div>

        <div className="tabs">
          <div className={`tab ${tab === "misinfo" ? "active" : ""}`} onClick={() => setTab("misinfo")}>
            TOP TRENDING MISINFORMATION
          </div>
          <div className={`tab ${tab === "scams" ? "active" : ""}`} onClick={() => setTab("scams")}>
            TOP TRENDING SCAMS
          </div>
        </div>

        {loading && <div className="panel-subtitle" style={{ marginTop: 14 }}>Loading the board…</div>}
        {error && <div className="login-error" role="alert" style={{ marginTop: 12 }}>{error}</div>}

        {!loading && !error && tab === "misinfo" && (
          claims.length === 0 ? (
            <div className="panel-subtitle" style={{ marginTop: 14 }}>No misinformation claims logged yet.</div>
          ) : claims.map((c, i) => {
            const m = CLAIM_STATUS_META[c.status] || CLAIM_STATUS_META.unverified;
            const details = [];
            if (c.verdict) details.push({ label: "Verdict", value: String(c.verdict).replace(/_/g, " ") });
            if (typeof c.truth_score === "number") details.push({ label: "Truth score", value: `${c.truth_score}/100` });
            details.push({ label: "Status", value: m.label });
            return (
              <BoardRow
                key={c.claim_id}
                rank={i + 1}
                title={c.claim_text}
                subtitle="Fact-check claim"
                badge={m.label}
                badgeCls={m.cls}
                when={timeAgo(c.created_at)}
                subjectKey={`kw://claim/${c.claim_id}`}
                subjectName={(c.claim_text || "claim").slice(0, 80)}
                details={details}
                sourceUrl={c.page_url || null}
                onVote={handleVote}
                onAppeal={openAppeal}
              />
            );
          })
        )}

        {!loading && !error && tab === "scams" && (
          scams.length === 0 ? (
            <div className="panel-subtitle" style={{ marginTop: 14 }}>No scams logged yet.</div>
          ) : scams.map((s, i) => {
            const details = [];
            details.push({ label: "Scam type", value: (s.scam_type || "unknown").replace(/_/g, " ") });
            if (typeof s.confidence_score === "number") {
              details.push({ label: "Confidence", value: `${Math.round(s.confidence_score * 100)}%` });
            }
            if (s.description) details.push({ label: "Reported", value: timeAgo(s.created_at) });
            return (
              <BoardRow
                key={s.scam_id}
                rank={i + 1}
                title={s.description || "Reported scam"}
                subtitle={(s.scam_type || "unknown").replace(/_/g, " ")}
                badge={typeof s.confidence_score === "number" ? `${Math.round(s.confidence_score * 100)}%` : "SCAM"}
                badgeCls="scam"
                when={timeAgo(s.created_at)}
                subjectKey={`kw://scam/${s.scam_id}`}
                subjectName={(s.scam_type || "scam").replace(/_/g, " ").slice(0, 80)}
                details={details}
                onVote={handleVote}
                onAppeal={openAppeal}
              />
            );
          })
        )}

        {toast && (
          <div className="flag-toast">
            <b>DONE</b>
            <span>{toast}</span>
          </div>
        )}
      </div>

      {appealFor && (
        <AppealModal
          subject={appealFor.title}
          onCancel={() => setAppealFor(null)}
          onSubmit={submitAppealReason}
        />
      )}
    </div>
  );
}

/* ══════════════════════════════════════════════════════════════════
   REPORT PAGE — submit a new scam sighting
   ══════════════════════════════════════════════════════════════════*/
const REPORT_CATEGORIES = [
  "Bank phishing", "Parcel / delivery fee", "Government refund",
  "Crypto / airdrop", "E-commerce voucher", "Family impersonation",
  "Investment / get-rich", "Lucky draw / prize", "Other",
];

// Map Report Page category labels to the scam_type values Aegis uses.
const CAT_TO_SCAM_TYPE = {
  "Bank phishing":           "phishing",
  "Parcel / delivery fee":   "delivery_scam",
  "Government refund":       "impersonation_scam",
  "Crypto / airdrop":        "investment_scam",
  "E-commerce voucher":      "phishing",
  "Family impersonation":    "love_scam",
  "Investment / get-rich":   "investment_scam",
  "Lucky draw / prize":      "lottery_scam",
  "Other":                   "unknown",
};

function ReportPage({ onClose }) {
  const { t } = useT();
  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className="scroll-panel">
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>
        <div className="panel-title">{t('page.report.title')}</div>
        <div className="panel-subtitle">
          Spotted something suspicious? Singapore's official anti-scam portal lets you report
          scam calls, SMS, and websites directly to the authorities. Your report helps protect
          the whole village.
        </div>

        <div className="scamshield-hero">
          <div className="scamshield-icon">🛡️</div>
          <div className="scamshield-body">
            <div className="scamshield-name">ScamShield</div>
            <div className="scamshield-desc">
              Official Singapore government portal — report scam calls, messages, and URLs.
              Operated by the Singapore Police Force and NCPC.
            </div>
            <a
              className="scamshield-cta"
              href="https://www.scamshield.gov.sg/"
              target="_blank"
              rel="noopener noreferrer"
            >
              Open ScamShield ↗
            </a>
          </div>
        </div>

        <div className="scamshield-tips">
          <div className="section-head" style={{ marginBottom: 10 }}>WHAT TO REPORT</div>
          {[
            ["📞", "Scam calls", "Unexpected calls asking for money, OTPs, or personal info"],
            ["💬", "Scam SMS / messages", "Phishing links, fake delivery notices, lucky draw traps"],
            ["🌐", "Fake websites", "Look-alike banking, government, or e-commerce portals"],
          ].map(([icon, title, desc]) => (
            <div key={title} className="scamshield-tip-row">
              <span className="scamshield-tip-icon">{icon}</span>
              <div>
                <div className="scamshield-tip-title">{title}</div>
                <div className="scamshield-tip-desc">{desc}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ══════════════════════════════════════════════════════════════════
   LEARN PAGE — short reads on scam tactics
   ══════════════════════════════════════════════════════════════════*/
const LEARN_TIP = {
  title: "Tip of the day",
  body: "Real banks NEVER ask for your full PIN or OTP over SMS, email, or phone. If anyone does — it's a scam. Hang up and call the bank's official number.",
};

const LEARN_TOPICS = [
  {
    id: "bank", icon: "🏦", title: "Bank phishing & fake logins", count: 5, mins: 3, level: "Beginner",
    body: "Scammers send SMS or WhatsApp pretending to be your bank, then trick you into entering credentials on a look-alike site. Red flags: urgency ('account suspended'), misspelt domains (paypa1.com), free TLDs (.tk, .gq). Always type the bank URL yourself or use the app — never click the link.",
  },
  {
    id: "parcel", icon: "📦", title: "Parcel-fee tricks", count: 3, mins: 2, level: "Beginner",
    body: "You get an SMS from 'SingPost' or 'DHL' saying a small fee ($1.20) is needed to release your parcel. The site collects your card details and OTP. Real couriers never ask for fees over SMS. If unsure, track via the courier's official app.",
  },
  {
    id: "crypto", icon: "💰", title: "Crypto-airdrop drainers", count: 4, mins: 5, level: "Intermediate",
    body: "A 'free token claim' page asks you to connect your wallet and sign a transaction — which actually approves the scammer to drain it. Never sign blind transactions. Check what permissions you're granting. Free money on the internet is almost always bait.",
  },
  {
    id: "govt", icon: "🏛", title: "Govt & tax refund scams", count: 6, mins: 4, level: "Beginner",
    body: "Fake IRAS, CPF, or MOM messages offering a refund or bonus. Real Singapore agencies use SMS Sender ID 'gov.sg' and never link to .com / .life / .top domains. When in doubt: call the agency directly or use Singpass.",
  },
  {
    id: "draw", icon: "🎁", title: "Lucky draw & voucher bait", count: 3, mins: 3, level: "Beginner",
    body: "Shopee / Lazada / NTUC 'birthday voucher' pages ask you to log in to claim. The login is a phishing form. Real promotions live inside the official app, not on a random domain. Always check the URL bar carefully.",
  },
  {
    id: "family", icon: "👨‍👩‍👧", title: "Family / friend impersonation", count: 2, mins: 4, level: "Intermediate",
    body: "A WhatsApp from a 'new number' claims to be your child / parent who's lost their phone, then asks for money. Always voice-call the original number to verify. Set a family password word.",
  },
];

/* ── Optimus: live daily overview card ─────────────────────────────── */
const STATUS_STYLE = {
  "HIGH ALERT": { color: "#c8473e", label: "HIGH ALERT" },
  "WATCHFUL":   { color: "#c9922e", label: "WATCHFUL" },
  "QUIET":      { color: "#3f8f5b", label: "QUIET" },
};

function OptimusBriefing() {
  const { useState, useEffect, useCallback } = React;
  const [data, setData]         = useState(null);
  const [err, setErr]           = useState(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback((forceRefresh = false) => {
    let live = true;
    if (forceRefresh) {
      setRefreshing(true);
      setData(null);
      setErr(null);
    }
    getLearnBriefing({ refresh: forceRefresh })
      .then(b  => { if (live) { setData(b); setRefreshing(false); } })
      .catch(e => { if (live) { setErr(e.message); setRefreshing(false); } });
    return () => { live = false; };
  }, []);

  useEffect(() => load(false), [load]);

  if (err) return null;                          // silently fall back to evergreen content
  if (!data) {
    return (
      <div className="optimus-card optimus-loading">
        <div className="optimus-scan-dots">
          <span /><span /><span /><span /><span />
        </div>
      </div>
    );
  }

  const s = STATUS_STYLE[data.village_status] || STATUS_STYLE.QUIET;
  const spotlights = (data.spotlights || []).slice(0, 3);
  return (
    <div className="optimus-card">
      <div className="optimus-head">
        <span className="optimus-eyebrow">TODAY IN THE VILLAGE</span>
        <div className="optimus-head-right">
          <span className="optimus-status" style={{ color: s.color, borderColor: s.color }}>{s.label}</span>
          <button
            className="optimus-refresh-btn"
            onClick={() => load(true)}
            title="Re-scan for latest scam news"
          >
            <span style={{ fontSize: '14px' }}>↺</span> Refresh
          </button>
        </div>
      </div>
      <div className="optimus-summary">{data.summary}</div>

      {spotlights.length > 0 && (
        <div className="optimus-watch-list">
          {spotlights.map((sp, i) => (
            <SpotlightRow key={i} sp={sp} />
          ))}
        </div>
      )}

      {data.tip_of_the_day && (
        <div className="optimus-tip">💡 {data.tip_of_the_day}</div>
      )}
    </div>
  );
}

/* One scam, collapsed by default — tap to see how it works. Keeps the
   "today" view scannable instead of dumping every detail at once. */
function SpotlightRow({ sp }) {
  const { useState } = React;
  const [open, setOpen] = useState(false);
  return (
    <div className={`watch-row ${open ? "is-open" : ""}`}>
      <button className="watch-row-head" onClick={() => setOpen(o => !o)}>
        <span className="watch-dot" />
        <span className="watch-headline">{sp.headline || sp.scam_type}</span>
        <span className="watch-toggle">{open ? "−" : "+"}</span>
      </button>
      {open && (
        <div className="watch-row-body">
          <p>{sp.how_it_works}</p>
          {(sp.red_flags || []).length > 0 && (
            <div className="watch-flags">
              {sp.red_flags.slice(0, 3).map((f, j) => (
                <span key={j} className="watch-flag">⚑ {f}</span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ── tiny markdown renderer for chat replies (bold/italic/code/links/lists) ── */
function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function inlineMd(s) {
  let out = escapeHtml(s);
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, "<em>$1</em>");
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  return out;
}

function renderMarkdown(text) {
  const lines = (text || "").split("\n");
  const html = [];
  let list = [];
  const flushList = () => {
    if (list.length) {
      html.push(`<ul>${list.map(li => `<li>${inlineMd(li)}</li>`).join("")}</ul>`);
      list = [];
    }
  };
  for (const raw of lines) {
    const line = raw.trim();
    const bullet = line.match(/^[-*•]\s+(.*)$/);
    if (bullet) {
      list.push(bullet[1]);
      continue;
    }
    flushList();
    if (line) html.push(`<p>${inlineMd(line)}</p>`);
  }
  flushList();
  return html.join("");
}

function ChatBubbleContent({ role, content }) {
  if (role !== "assistant") return <>{content}</>;
  return <span dangerouslySetInnerHTML={{ __html: renderMarkdown(content) }} />;
}

/* ── Optimus: grounded chat tutor ──────────────────────────────────── */
function OptimusChat() {
  const { useState, useRef, useEffect } = React;
  const [input, setInput] = useState("");
  const [turns, setTurns] = useState([]);
  const [busy, setBusy] = useState(false);
  const logRef = useRef(null);

  // Auto-scroll to bottom whenever new messages arrive
  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [turns, busy]);

  async function send(preset) {
    const msg = (typeof preset === "string" ? preset : input).trim();
    if (!msg || busy) return;
    const history = turns.slice(-12);  // keep last 12 turns for context
    const next = [...turns, { role: "user", content: msg }];
    setTurns(next);
    setInput("");
    setBusy(true);
    try {
      const res = await optimusChat(msg, history);
      setTurns([...next, { role: "assistant", content: res.reply }]);
    } catch (e) {
      setTurns([...next, { role: "assistant", content: "Aiyo, I couldn't reach the lookout just now. Try again in a bit." }]);
    } finally {
      setBusy(false);
    }
  }

  const SUGGESTIONS = [
    "Any new scams this week?",
    "How do I spot a phishing SMS?",
    "What's a love scam?",
    "Is this DBS message real?",
  ];

  return (
    <div className="optimus-chat">
      <div className="optimus-chat-header">
        <div className="optimus-chat-avatar">🗼</div>
        <div>
          <div className="optimus-chat-name">Optimus</div>
          <div className="optimus-chat-status">
            <span className="optimus-online-dot" />
            Watching the village
          </div>
        </div>
      </div>

      <div className="optimus-chat-log" ref={logRef}>
        {/* Welcome message always shown */}
        <div className="chat-bubble chat-assistant">
          <ChatBubbleContent role="assistant" content="Eh, hello! I'm Optimus — I keep watch over the village. Ask me anything about scams going around Singapore right now." />
        </div>
        {turns.map((t, i) => (
          <div key={i} className={`chat-bubble chat-${t.role}`}>
            <ChatBubbleContent role={t.role} content={t.content} />
          </div>
        ))}
        {busy && (
          <div className="chat-bubble chat-assistant chat-typing-bubble">
            <span/><span/><span/>
          </div>
        )}
      </div>

      {/* Quick suggestion chips — shown only when no turns yet */}
      {turns.length === 0 && (
        <div className="optimus-suggestions">
          {SUGGESTIONS.map((s, i) => (
            <button key={i} className="optimus-suggestion-chip"
              onClick={() => send(s)}
            >{s}</button>
          ))}
        </div>
      )}

      <div className="optimus-chat-row">
        <input
          className="optimus-chat-input"
          placeholder="Ask about any scam…"
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === "Enter" && send()}
          disabled={busy}
          autoFocus
        />
        <button className="btn-primary optimus-send-btn" onClick={send} disabled={busy || !input.trim()}>
          ➤
        </button>
      </div>
    </div>
  );
}

/* ── Trivia: one question at a time, +1 karma per correct answer ─────── */
function OptimusTrivia() {
  const { useState, useEffect, useCallback } = React;
  const [q, setQ] = useState(null);
  const [picked, setPicked] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(false);
  const [earned, setEarned] = useState(0);        // karma earned this session
  const [awarded, setAwarded] = useState(false);  // did the current question pay out?

  const loadQuestion = useCallback(() => {
    setLoading(true); setErr(false); setPicked(null); setAwarded(false);
    getLearnQuiz()
      .then(data => setQ(data))
      .catch(() => setErr(true))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { loadQuestion(); }, [loadQuestion]);

  async function pick(i) {
    if (picked !== null) return;
    setPicked(i);
    if (i === q.answer_index && canLog()) {
      try {
        await logTrivia({ scam_type: q.scam_type });
        setEarned(e => e + 1);
        setAwarded(true);
      } catch (_) { /* karma is best-effort — never block the game */ }
    }
  }

  if (loading) return (
    <div className="trivia-pane trivia-loading">
      <div className="optimus-scan-dots"><span/><span/><span/><span/><span/></div>
    </div>
  );
  if (err || !q) {
    return <div className="trivia-pane trivia-loading">Trivia is resting — check back soon.</div>;
  }

  const correct = picked !== null && picked === q.answer_index;
  return (
    <div className="trivia-pane">
      <div className="trivia-bar">
        <span className="trivia-badge">SPOT THE SCAM</span>
        <span className="trivia-karma">★ {earned} karma earned</span>
      </div>
      <div className="trivia-question">{q.question}</div>
      <div className="trivia-options">
        {(q.options || []).map((opt, i) => {
          const revealed = picked !== null;
          const cls = !revealed ? "" : i === q.answer_index ? "trivia-correct" : (i === picked ? "trivia-wrong" : "");
          return (
            <button key={i} className={`trivia-option ${cls}`} onClick={() => pick(i)} disabled={revealed}>
              <span className="trivia-letter">{String.fromCharCode(65 + i)}</span>{opt}
            </button>
          );
        })}
      </div>
      {picked !== null && (
        <div className={`trivia-result ${correct ? "ok" : "no"}`}>
          <div className="trivia-result-head">
            {correct ? "✓ Correct!" : "Not quite —"}
            {correct && awarded && <span className="trivia-plus">+1 karma</span>}
            {correct && !awarded && !canLog() && <span className="trivia-hint">sign in to earn karma</span>}
          </div>
          <p>{q.explanation}</p>
          <button className="btn-primary" onClick={loadQuestion}>NEXT QUESTION</button>
        </div>
      )}
    </div>
  );
}

const LEARN_TABS = [
  { id: "today",  label: "Today" },
  { id: "topics", label: "Topics" },
  { id: "trivia", label: "Trivia" },
  { id: "ask",    label: "Ask" },
];

function LiveTopics() {
  const { useState, useEffect, useCallback } = React;
  const [topics, setTopics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [openId, setOpenId] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    getLearnTopics()
      .then(data => setTopics((data?.topics?.length ? data.topics : LEARN_TOPICS)))
      .catch(() => setTopics(LEARN_TOPICS))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const list = topics || LEARN_TOPICS;
  const topic = list.find(t => t.id === openId);

  if (loading) {
    return <div className="trivia-loading">Optimus is checking what's circulating…</div>;
  }

  if (topic) {
    return (
      <div className="article">
        <button className="article-back" onClick={() => setOpenId(null)}>‹ back to topics</button>
        <div className="article-icon">{topic.icon}</div>
        <div className="article-title">{topic.title}</div>
        <div className="article-meta">{topic.mins} min read · {topic.level}</div>
        <div className="article-body">{topic.body}</div>
        <div className="article-cta">
          <button className="btn-primary" onClick={() => setOpenId(null)}>GOT IT</button>
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="learn-lead">What scammers are actually trying in the village right now.</div>
      <div className="topic-grid">
        {list.map(t => (
          <button key={t.id} className="topic-card" onClick={() => setOpenId(t.id)}>
            <div className="topic-icon">{t.icon}</div>
            <div className="topic-main">
              <div className="topic-title">{t.title}</div>
              <div className="topic-meta">
                <span>{t.mins} min read</span>
                <span className={`topic-level lvl-${(t.level || "beginner").toLowerCase()}`}>{t.level}</span>
              </div>
            </div>
            <div className="topic-arrow">›</div>
          </button>
        ))}
      </div>
    </>
  );
}

/* ══════════════════════════════════════════════════════════════════
   HouseBanner — shared pixel-art signboard header.
   Mirrors the Watchtower banner's visual language (dark-wood planks,
   nail heads, border strips, left title block) so every house overlay
   shares one identity. `art` renders the building silhouette on the
   right; `accent` tints the eyebrow + emblem glow.
   ══════════════════════════════════════════════════════════════════*/
function HouseBanner({ title, eyebrow, accent = 'var(--window-glow)', art }) {
  return (
    <svg
      viewBox="0 0 640 88"
      width="100%"
      height="88"
      style={{ display: 'block', marginBottom: 18, imageRendering: 'pixelated', shapeRendering: 'crispEdges' }}
      xmlns="http://www.w3.org/2000/svg"
    >
      {/* plank background */}
      <rect x="0" y="0" width="640" height="88" fill="var(--wood-darkest)" />
      {[22, 44, 66].map((py, i) => (
        <rect key={i} x="0" y={py} width="640" height="2" fill="var(--roof-dark)" opacity="0.7" />
      ))}
      <rect x="0" y="0" width="30" height="88" fill="var(--roof-dark)" opacity="0.4" />
      <rect x="610" y="0" width="30" height="88" fill="var(--roof-dark)" opacity="0.4" />

      {/* right-side building art */}
      {art}

      {/* left title block */}
      <text x="30" y="34" fontFamily="'Press Start 2P',monospace" fontSize="11" fill="var(--paper)" letterSpacing="0.06em">{title}</text>
      <text x="30" y="54" fontFamily="'Press Start 2P',monospace" fontSize="8" fill={accent} letterSpacing="0.04em">{eyebrow}</text>
      <line x1="30" y1="64" x2="120" y2="64" stroke={accent} strokeWidth="1.5" strokeDasharray="4 3" opacity="0.7" />

      {/* nail heads + border strips */}
      {[16, 160, 304, 448, 592].map((nx, i) => (
        <circle key={`t${i}`} cx={nx} cy="6" r="3" fill="var(--metal-shine)" />
      ))}
      {[16, 160, 304, 448, 592].map((nx, i) => (
        <circle key={`b${i}`} cx={nx} cy="82" r="3" fill="var(--metal-shine)" />
      ))}
      <rect x="0" y="0" width="640" height="3" fill="var(--roof-mid)" />
      <rect x="0" y="85" width="640" height="3" fill="var(--roof-mid)" />
    </svg>
  );
}

/* Pagoda hut silhouette — the Learning Hut */
const LearnHutArt = (
  <g>
    {/* hanging lantern */}
    <rect x="600" y="20" width="2" height="10" fill="var(--wood-darkest)" />
    <rect x="595" y="30" width="12" height="14" fill="var(--accent-red)" />
    <rect x="595" y="34" width="12" height="2" fill="var(--wood-darkest)" opacity="0.5" />
    <circle cx="601" cy="37" r="3" fill="var(--window-glow)" opacity="0.9" />
    {/* body */}
    <rect x="500" y="42" width="76" height="30" fill="var(--wood-light)" />
    <rect x="558" y="42" width="18" height="30" fill="var(--wood-mid)" />
    <rect x="500" y="56" width="76" height="2" fill="var(--wood-dark)" opacity="0.5" />
    {/* doorway */}
    <rect x="528" y="52" width="18" height="20" fill="var(--window)" stroke="var(--wood-darkest)" strokeWidth="2" />
    <rect x="536" y="52" width="2" height="20" fill="var(--wood-darkest)" />
    {/* lower eave */}
    <polygon points="492,42 538,24 584,42" fill="var(--roof-mid)" />
    <polygon points="492,42 584,42 578,42 498,42" fill="var(--roof-dark)" />
    {/* upper eave */}
    <polygon points="502,24 538,8 574,24" fill="var(--roof-mid)" />
    <polygon points="502,24 574,24 568,24 508,24" fill="var(--roof-dark)" />
    <polygon points="506,22 538,9 540,9 508,22" fill="var(--roof-light)" />
    {/* finial */}
    <rect x="537" y="2" width="2" height="8" fill="var(--wood-darkest)" />
    <circle cx="538" cy="3" r="2.5" fill="var(--metal-shine)" />
  </g>
);

/* Balcony ledger-house silhouette — My Logs */
const LogsHouseArt = (
  <g>
    {/* stilts */}
    <rect x="512" y="58" width="6" height="26" fill="var(--wood-dark)" />
    <rect x="558" y="58" width="6" height="26" fill="var(--wood-dark)" />
    {/* body */}
    <rect x="504" y="34" width="68" height="24" fill="var(--wood-light)" />
    <rect x="556" y="34" width="16" height="24" fill="var(--wood-mid)" />
    {/* balcony rail */}
    <rect x="500" y="56" width="76" height="4" fill="var(--wood-darkest)" />
    {[504,514,524,534,544,554,564,572].map((rx,i)=>(
      <rect key={i} x={rx} y="58" width="2" height="6" fill="var(--wood-dark)" />
    ))}
    {/* two windows = ledger pages */}
    <rect x="512" y="40" width="16" height="14" fill="var(--window)" stroke="var(--wood-darkest)" strokeWidth="2" />
    <rect x="548" y="40" width="16" height="14" fill="var(--window)" stroke="var(--wood-darkest)" strokeWidth="2" />
    <rect x="514" y="45" width="12" height="1.5" fill="var(--wood-mid)" opacity="0.6" />
    <rect x="550" y="45" width="12" height="1.5" fill="var(--wood-mid)" opacity="0.6" />
    {/* roof */}
    <polygon points="498,34 538,14 578,34" fill="var(--roof-mid)" />
    <polygon points="498,34 578,34 572,34 504,34" fill="var(--roof-dark)" />
    <polygon points="502,32 538,16 540,16 506,32" fill="var(--roof-light)" />
    {/* karma star pennant */}
    <rect x="537" y="6" width="2" height="9" fill="var(--wood-darkest)" />
    <text x="540" y="14" fontFamily="monospace" fontSize="12" fill="var(--metal-shine)">★</text>
  </g>
);

/* Gear-crowned settings house — Options */
const SettingsHouseArt = (
  <g>
    {/* rotating-look gear above */}
    <g transform="translate(601,12)">
      {[0,45,90,135].map((a,i)=>(
        <rect key={i} x="-2" y="-9" width="4" height="18" fill="var(--metal-shine)" transform={`rotate(${a})`} />
      ))}
      <circle cx="0" cy="0" r="6" fill="var(--wood-mid)" stroke="var(--wood-darkest)" strokeWidth="2" />
      <circle cx="0" cy="0" r="2" fill="var(--wood-darkest)" />
    </g>
    {/* body */}
    <rect x="504" y="38" width="68" height="34" fill="var(--wood-light)" />
    <rect x="556" y="38" width="16" height="34" fill="var(--wood-mid)" />
    <rect x="504" y="54" width="68" height="2" fill="var(--wood-dark)" opacity="0.5" />
    {/* door */}
    <rect x="530" y="50" width="18" height="22" fill="var(--window)" stroke="var(--wood-darkest)" strokeWidth="2" />
    <circle cx="544" cy="61" r="1.5" fill="var(--wood-darkest)" />
    {/* side window */}
    <rect x="510" y="44" width="12" height="10" fill="var(--window)" stroke="var(--wood-darkest)" strokeWidth="2" />
    {/* roof */}
    <polygon points="498,38 538,20 578,38" fill="var(--roof-mid)" />
    <polygon points="498,38 578,38 572,38 504,38" fill="var(--roof-dark)" />
    <polygon points="502,36 538,22 540,22 506,36" fill="var(--roof-light)" />
  </g>
);

function LearnPage({ onClose }) {
  const { useState } = React;
  const { t } = useT();
  const [tab, setTab] = useState("today");

  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className={`scroll-panel${tab === 'ask' ? ' scroll-panel-wide' : ''}`}>
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>
        <HouseBanner title={t('page.learn.title')} eyebrow={t('page.learn.eyebrow')} accent="var(--window-glow)" art={LearnHutArt} />

        <div className="learn-tabs">
          {LEARN_TABS.map(t => (
            <button
              key={t.id}
              className={`learn-tab ${tab === t.id ? "is-active" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab === "today" && (
          <div className="learn-pane">
            <div className="learn-lead">A quick look at the scams going around right now.</div>
            <OptimusBriefing />
          </div>
        )}

        {tab === "topics" && (
          <div className="learn-pane">
            <LiveTopics />
          </div>
        )}

        {tab === "trivia" && (
          <div className="learn-pane">
            <div className="learn-lead">Test yourself — earn ★1 karma for each one you get right.</div>
            <OptimusTrivia />
          </div>
        )}

        {tab === "ask" && (
          <div className="learn-pane learn-pane-chat">
            <OptimusChat />
          </div>
        )}
      </div>
    </div>
  );
}

/* ══════════════════════════════════════════════════════════════════
   MY LOGS PAGE — personal check & report history + karma
   ══════════════════════════════════════════════════════════════════*/
const VERDICT_META = {
  scam: { label: "SCAM",       color: "var(--accent-red)",   dot: "#c8473e" },
  warn: { label: "SUSPICIOUS", color: "#b97a1f",             dot: "#e0a020" },
  safe: { label: "SAFE",       color: "var(--accent-green)", dot: "#4a8a3a" },
};

const VOTE_META = {
  up:   { label: "CONFIRMED SCAM", color: "var(--accent-red)",   dot: "#c8473e" },
  down: { label: "NOT A SCAM",     color: "var(--accent-green)", dot: "#4a8a3a" },
};

function karmaProgress(score) {
  if (score >= 5000) return { tier: "WATCHMAN", next: 10000 };
  if (score >= 1500) return { tier: "VILLAGE ELDER", next: 5000 };
  if (score >= 500) return { tier: "SCOUT", next: 1500 };
  return { tier: "NEIGHBOUR", next: 500 };
}

function computeStats(entries) {
  const checks = entries.filter((e) => e.type === "check");
  const votes = entries.filter((e) => e.type === "vote");
  const visits = entries.filter((e) => e.type === "visit");
  const scamChecks = checks.filter((e) => e.verdict === "scam").length;
  const upVotes = votes.filter((e) => e.vote === "up").length;
  const days = new Set(
    entries.map((e) => new Date(e.at).toISOString().slice(0, 10))
  ).size;
  return [
    { label: "Total checks", value: checks.length },
    { label: "Scams flagged", value: scamChecks + upVotes },
    { label: "Sites visited", value: visits.length },
    { label: "Active days", value: days },
  ];
}

function MyLogsPage({ onClose }) {
  const { useState, useEffect } = React;
  const { t } = useT();
  const [tab, setTab] = useState("checks");
  const [entries, setEntries] = useState([]);
  const [credibility, setCredibility] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Community knowledge-base history (global, served from the backend DB).
  const [scams, setScams] = useState([]);
  const [webpages, setWebpages] = useState([]);
  const [claimsByPage, setClaimsByPage] = useState({});
  const [kbError, setKbError] = useState("");

  const session = getSession();
  const isGuest = !session || session.isGuest || !session.user_id;

  useEffect(() => {
    if (isGuest) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        setError("");
        const [profile, logData] = await Promise.all([
          getProfile(session.user_id),
          getProfileLog(session.user_id, { limit: 200 }),
        ]);
        if (cancelled) return;
        setCredibility(profile.credibility ?? 0);
        setEntries(logData.entries || []);
      } catch (err) {
        if (!cancelled) setError(err.message || "Could not load your logs.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [isGuest, session?.user_id]);

  // Load flagged-scam + webpage-flag history (with their claims) once signed in.
  useEffect(() => {
    if (isGuest) return;
    let cancelled = false;
    (async () => {
      try {
        setKbError("");
        const [scamRows, pageRows] = await Promise.all([listScams(), listWebpages()]);
        if (cancelled) return;
        setScams(Array.isArray(scamRows) ? scamRows : []);
        const pages = Array.isArray(pageRows) ? pageRows : [];
        setWebpages(pages);
        // Pull the claims attached to the most recent flagged pages.
        const recent = pages.slice(0, 10);
        const claimLists = await Promise.all(
          recent.map((p) => listClaims(p.webpage_id).catch(() => [])),
        );
        if (cancelled) return;
        const map = {};
        recent.forEach((p, i) => { map[p.webpage_id] = claimLists[i] || []; });
        setClaimsByPage(map);
      } catch (err) {
        if (!cancelled) setKbError(err.message || "Could not load community history.");
      }
    })();
    return () => { cancelled = true; };
  }, [isGuest, session?.user_id]);

  const checkEntries = entries.filter((e) => e.type === "check");
  const activityEntries = entries.filter((e) => e.type === "visit" || e.type === "vote");
  const stats = computeStats(entries);
  const { tier, next } = karmaProgress(credibility);
  const karmaPct = Math.min(100, (credibility / next) * 100);

  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className="scroll-panel">
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>
        <HouseBanner title={t('page.logs.title')} eyebrow={t('page.logs.eyebrow')} accent="var(--metal-shine)" art={LogsHouseArt} />
        <div className="panel-subtitle">Every link you've checked, every flag you've raised, and the karma you've earned.</div>

        {isGuest ? (
          <div className="login-error" style={{ marginTop: 16 }}>
            Sign in with an account to save and view your village history. Guest mode is not stored.
          </div>
        ) : (
          <>
            <div className="karma-card">
              <div className="karma-left">
                <div className="karma-label">KARMA</div>
                <div className="karma-number">{credibility.toLocaleString()}</div>
              </div>
              <div className="karma-right">
                <div className="karma-tier">{tier}</div>
                <div className="karma-sub">Credibility from the kampong</div>
                <div className="karma-bar">
                  <div className="karma-bar-fill" style={{ width: karmaPct + "%" }} />
                </div>
                <div className="karma-progress">{Math.max(0, next - credibility)} pts to next tier</div>
              </div>
            </div>

            {error && <div className="login-error" role="alert">{error}</div>}

            <div className="tabs">
              <div className={`tab ${tab === "checks" ? "active" : ""}`} onClick={() => setTab("checks")}>
                CHECKS ({checkEntries.length})
              </div>
              <div className={`tab ${tab === "reports" ? "active" : ""}`} onClick={() => setTab("reports")}>
                ACTIVITY ({activityEntries.length})
              </div>
              <div className={`tab ${tab === "scams" ? "active" : ""}`} onClick={() => setTab("scams")}>
                SCAMS ({scams.length})
              </div>
              <div className={`tab ${tab === "flags" ? "active" : ""}`} onClick={() => setTab("flags")}>
                FLAGS ({webpages.length})
              </div>
              <div className={`tab ${tab === "stats" ? "active" : ""}`} onClick={() => setTab("stats")}>
                STATS
              </div>
            </div>

            {kbError && (tab === "scams" || tab === "flags") && (
              <div className="login-error" role="alert">{kbError}</div>
            )}

            {loading && <div className="panel-subtitle" style={{ marginTop: 12 }}>Loading your logs…</div>}

            {!loading && tab === "checks" && (
              <div className="log-list">
                {checkEntries.length === 0 ? (
                  <div className="panel-subtitle">No checks yet — try the Watchtower.</div>
                ) : checkEntries.map((c) => {
                  const m = VERDICT_META[c.verdict] || VERDICT_META.warn;
                  return (
                    <div key={c.id} className="log-row">
                      <span className="log-dot" style={{ background: m.dot }} />
                      <div className="log-main">
                        <div className="log-what">{c.url}</div>
                        <div className="log-meta">
                          <span style={{ color: m.color, fontWeight: 700 }}>{m.label}</span>
                          <span> · checked {formatLogWhen(c.at)}</span>
                          {c.input_type && <span> · {c.input_type}</span>}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {!loading && tab === "reports" && (
              <div className="log-list">
                {activityEntries.length === 0 ? (
                  <div className="panel-subtitle">No board activity yet — vote on the Community Board.</div>
                ) : activityEntries.map((entry) => {
                  if (entry.type === "visit") {
                    const m = VERDICT_META[entry.flag] || VERDICT_META.warn;
                    return (
                      <div key={entry.id} className="log-row">
                        <span className="log-dot" style={{ background: m.dot }} />
                        <div className="log-main">
                          <div className="log-what">{entry.url}</div>
                          <div className="log-meta">
                            <span style={{ color: m.color, fontWeight: 700 }}>VISITED · {m.label}</span>
                            <span> · {formatLogWhen(entry.at)}</span>
                          </div>
                        </div>
                      </div>
                    );
                  }
                  const m = VOTE_META[entry.vote] || VOTE_META.up;
                  return (
                    <div key={entry.id} className="log-row">
                      <span className="log-dot" style={{ background: m.dot }} />
                      <div className="log-main">
                        <div className="log-what">{entry.target}</div>
                        <div className="log-meta">
                          <span style={{ color: m.color, fontWeight: 700 }}>{m.label}</span>
                          <span> · voted {formatLogWhen(entry.at)}</span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {tab === "scams" && (
              <div className="log-list">
                {scams.length === 0 ? (
                  <div className="panel-subtitle">No scams logged yet — scan a screenshot in the Watchtower.</div>
                ) : scams.map((s) => (
                  <div key={s.scam_id} className="log-row">
                    <span className="log-dot" style={{ background: "var(--accent-red)" }} />
                    <div className="log-main">
                      <div className="log-what">{(s.scam_type || "unknown").replace(/_/g, " ").toUpperCase()}</div>
                      <div className="log-meta">
                        {typeof s.confidence_score === "number" && (
                          <span style={{ color: "var(--accent-red)", fontWeight: 700 }}>
                            {Math.round(s.confidence_score * 100)}% confidence
                          </span>
                        )}
                        <span> · logged {formatLogWhen(s.created_at)}</span>
                      </div>
                      {s.description && (
                        <div className="log-meta" style={{ marginTop: 4 }}>{s.description}</div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {tab === "flags" && (
              <div className="log-list">
                {webpages.length === 0 ? (
                  <div className="panel-subtitle">No flagged webpages yet — flag a site on the Community Board.</div>
                ) : webpages.map((p) => {
                  const claims = claimsByPage[p.webpage_id] || [];
                  return (
                    <div key={p.webpage_id} className="log-row">
                      <span className="log-dot" style={{ background: "var(--wood-mid)" }} />
                      <div className="log-main">
                        <div className="log-what">{p.webpage_site_name || p.webpage_url}</div>
                        <div className="log-meta">
                          <span>flagged {formatLogWhen(p.created_at)}</span>
                          {claims.length > 0 && <span> · {claims.length} claim{claims.length === 1 ? "" : "s"}</span>}
                        </div>
                        {claims.map((c) => (
                          <div key={c.claim_id} className="log-meta" style={{ marginTop: 4 }}>
                            <span style={{ fontWeight: 700 }}>“{c.claim_text}”</span>
                            <span> · {(c.status || "unverified").replace(/_/g, " ")}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {!loading && tab === "stats" && (
              <div className="stats-grid">
                {stats.map((s) => (
                  <div key={s.label} className="stat-card">
                    <div className="stat-value">{s.value}</div>
                    <div className="stat-label">{s.label}</div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        <button className="btn-primary" onClick={onClose} style={{ marginTop: 18 }}>
          CLOSE
        </button>
      </div>
    </div>
  );
}

/* ══════════════════════════════════════════════════════════════════
   OPTIONS PAGE — settings, language, kampongs
   ══════════════════════════════════════════════════════════════════*/
// Labels/descriptions are looked up at render via i18n (notify.<id>.label/.desc).
const NOTIFY_DEFAULTS = [
  { id: "spike",  on: true },
  { id: "match",  on: true },
  { id: "digest", on: false },
  { id: "weekly", on: true },
];

// `count` is rendered with the translated "watchers" word at display time.
const KAMPONGS_DEFAULT = [
  { name: "Singapore — main",  count: "1.2M" },
  { name: "Johor Bahru",       count: "184K" },
];

/* ══════════════════════════════════════════════════════════════════
   PROFILE PAGE — the villager's own identity card
   ══════════════════════════════════════════════════════════════════*/

// ── Pixel-wizard avatar ────────────────────────────────────────────
// Every villager is a little arcane watcher: a pointy-hatted mage with a
// hat jewel and a cloak. The silhouette is fixed; the colours randomise
// deterministically from the username so each person gets a unique-but-stable
// wizard. The "family" (hat/robe hue) is user-selectable; the gem, skin tone
// and metal trim are derived from the name hash on top of that.

// 8 hat/robe colour families — the selectable part of the look.
// [hat, hatHi(light), hatSh(dark), robe, robeSh, tile(background)]
const WIZARD_FAMILIES = [
  { id: 0, name: "Arcane Blue",  hat: "#3b3f96", hatHi: "#5a61c8", hatSh: "#262a63", robe: "#30357e", robeSh: "#21255c", tile: "#dfe6f5" },
  { id: 1, name: "Royal Purple", hat: "#5a3a93", hatHi: "#7d54c6", hatSh: "#3c2666", robe: "#482f7e", robeSh: "#311f59", tile: "#e9e2f5" },
  { id: 2, name: "Crimson",      hat: "#9c3340", hatHi: "#c85462", hatSh: "#6a212c", robe: "#86303b", robeSh: "#5a1f27", tile: "#f5e0e2" },
  { id: 3, name: "Emerald",      hat: "#2f7d4d", hatHi: "#4fb072", hatSh: "#1d5435", robe: "#2a6e46", robeSh: "#1b4a2f", tile: "#dff0e4" },
  { id: 4, name: "Teal",         hat: "#2f767d", hatHi: "#4fa9b0", hatSh: "#1d5054", robe: "#2a686e", robeSh: "#1b474c", tile: "#dff0f0" },
  { id: 5, name: "Ember",        hat: "#b5602a", hatHi: "#e0853f", hatSh: "#7e4019", robe: "#9c5024", robeSh: "#6e3717", tile: "#f5e8db" },
  { id: 6, name: "Rose",         hat: "#a83a6a", hatHi: "#d65c8e", hatSh: "#732449", robe: "#8f315a", robeSh: "#62213e", tile: "#f5e0eb" },
  { id: 7, name: "Slate",        hat: "#46505e", hatHi: "#6a778a", hatSh: "#2e353f", robe: "#3a424e", robeSh: "#262c34", tile: "#e6e9ee" },
];

// Hat & chest jewel colours (the spark of character).
const WIZARD_GEMS = ["#4fc3f7", "#e040fb", "#ffd23f", "#69f0ae", "#ff5252", "#b388ff", "#ff8a3d", "#40e0d0"];
// Skin tones as [base, shadow].
const WIZARD_SKINS = [["#f1c9a5", "#d6a578"], ["#e6b487", "#c4895a"], ["#c88e5e", "#a0683d"], ["#9c6b43", "#79502f"], ["#79502f", "#5c3a1f"]];
// Metal trims (band, clasps) as [light, dark]: gold, silver.
const WIZARD_METALS = [["#e8bb55", "#a87e24"], ["#c8d0d8", "#8a939c"]];
const WIZARD_OUTLINE = "#1a1426";
const WIZARD_EYE = "#241f2b";

// Deterministic 32-bit-ish hash so the same name always yields the same wizard.
function avatarHash(str) {
  let h = 2166136261;
  for (let i = 0; i < (str || "anon").length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

// Default colour family when the user hasn't picked one — derived from the
// seed so unclaimed villagers still get a varied, stable wizard.
function defaultFamilyFor(seed) {
  return avatarHash(`fam:${seed || "anon"}`) % WIZARD_FAMILIES.length;
}

// Paint the wizard onto an N×N grid of colour keys, then auto-outline the
// silhouette (any empty cell touching a painted cell becomes the dark outline).
function buildWizardGrid(palette) {
  const N = 16;
  const g = Array.from({ length: N }, () => Array(N).fill(null));
  const set = (x, y, c) => { if (c && x >= 0 && x < N && y >= 0 && y < N) g[y][x] = c; };
  const row = (y, x0, x1, c) => { for (let x = x0; x <= x1; x++) set(x, y, c); };

  // Pointy hat — a cone whose tip leans right, widening to the brim.
  const hatTop = 0, hatBot = 6;
  for (let y = hatTop; y <= hatBot; y++) {
    const t = (y - hatTop) / (hatBot - hatTop);
    const cx = 9.7 - 1.6 * t;          // tip sits right of centre
    const hw = 0.2 + 4.2 * t;          // widen toward the brim
    const xl = Math.round(cx - hw), xr = Math.round(cx + hw);
    row(y, xl, xr, "H");
    set(xl, y, "HI");                  // lit left edge
    set(xr, y, "HS");                  // shaded right edge
  }
  // Hat band + jewel.
  row(6, 4, 12, "M");
  set(11, 6, "MS");
  set(7, 6, "G"); set(8, 6, "G");
  set(7, 5, "G");                       // jewel pokes up a touch

  // Wide brim (the hat's dark underside).
  row(7, 2, 13, "HS");
  row(8, 1, 14, "HS");
  set(2, 8, "H"); set(13, 8, "H");      // brim tips catch a little light

  // Face, tucked under the brim's shadow.
  row(9, 5, 10, "K");
  row(10, 5, 10, "K");
  row(11, 5, 10, "K");
  row(12, 6, 9, "K");                   // chin narrows
  for (let y = 9; y <= 11; y++) set(10, y, "KS");
  set(6, 10, "E"); set(9, 10, "E");     // eyes

  // Shoulders & cloak.
  set(3, 12, "P"); set(4, 12, "P"); set(11, 12, "P"); set(12, 12, "P");
  row(13, 2, 13, "P");
  row(14, 1, 14, "P");
  row(15, 1, 14, "P");
  set(1, 14, "PS"); set(14, 14, "PS");
  set(1, 15, "PS"); set(14, 15, "PS");
  // Collar clasps + cloak trim.
  set(5, 13, "R"); set(10, 13, "R");
  // Chest jewel.
  set(7, 14, "N"); set(8, 14, "N"); set(7, 15, "N"); set(8, 15, "N");
  set(6, 15, "R"); set(9, 15, "R");

  // Auto-outline pass — wrap the whole silhouette in a crisp dark edge.
  const out = g.map((r) => r.slice());
  for (let y = 0; y < N; y++) {
    for (let x = 0; x < N; x++) {
      if (g[y][x] !== null) continue;
      const near = (g[y - 1] && g[y - 1][x]) || (g[y + 1] && g[y + 1][x]) || g[y][x - 1] || g[y][x + 1];
      if (near) out[y][x] = "O";
    }
  }
  return out;
}

const wizardColor = (key, palette) => ({
  H: palette.fam.hat, HI: palette.fam.hatHi, HS: palette.fam.hatSh,
  M: palette.metal[0], MS: palette.metal[1],
  K: palette.skin[0], KS: palette.skin[1],
  P: palette.fam.robe, PS: palette.fam.robeSh,
  R: palette.metal[0], G: palette.gem, N: palette.gem,
  E: WIZARD_EYE, O: WIZARD_OUTLINE,
}[key]);

/* A procedurally-drawn pixel wizard. Same signature as the old identicon so
   every call site keeps working: <PixelAvatar name variant size />. */
// Defensive wrapper so a bad seed can never white-screen the profile.
function PixelAvatar(props) {
  try {
    return PixelAvatarInner(props);
  } catch (_) {
    const s = props.size || 96;
    const fam = WIZARD_FAMILIES[props.variant] || WIZARD_FAMILIES[0];
    return <svg width={s} height={s} viewBox="0 0 100 100"><rect width="100" height="100" fill={fam.tile} /></svg>;
  }
}

function PixelAvatarInner({ name, variant = 0, size = 96 }) {
  const fam = WIZARD_FAMILIES[variant] || WIZARD_FAMILIES[0];
  const hash = avatarHash(name);
  const palette = {
    fam,
    gem: WIZARD_GEMS[(hash >>> 2) % WIZARD_GEMS.length],
    skin: WIZARD_SKINS[(hash >>> 6) % WIZARD_SKINS.length],
    metal: WIZARD_METALS[(hash >>> 11) & 1],
  };
  const grid = buildWizardGrid(palette);
  const N = grid.length;
  const px = 100 / N;
  const cells = [];
  for (let y = 0; y < N; y++) {
    for (let x = 0; x < N; x++) {
      const k = grid[y][x];
      if (!k) continue;
      cells.push(<rect key={`${x}-${y}`} x={x * px} y={y * px} width={px + 0.2} height={px + 0.2} fill={wizardColor(k, palette)} />);
    }
  }
  return (
    <svg
      viewBox="0 0 100 100"
      width={size}
      height={size}
      role="img"
      aria-label={`Pixel wizard avatar for ${name || "guest"} (${fam.name})`}
      style={{ imageRendering: "pixelated", shapeRendering: "crispEdges", display: "block" }}
    >
      <rect x="0" y="0" width="100" height="100" fill={fam.tile} />
      {cells}
    </svg>
  );
}

function avatarVariantFor(userId) {
  try {
    const v = parseInt(localStorage.getItem(`kw_avatar:${userId}`), 10);
    if (Number.isInteger(v)) return Math.max(0, Math.min(WIZARD_FAMILIES.length - 1, v));
  } catch (_) { /* fall through to hashed default */ }
  return defaultFamilyFor(userId);
}

function ProfilePage({ onClose, onOpen }) {
  const { useState, useEffect } = React;
  const { t } = useT();
  const session = getSession();
  const isGuest = !session || session.isGuest || !session.user_id;

  const [variant, setVariant] = useState(() =>
    isGuest ? defaultFamilyFor(getLoginName() || 'guest') : avatarVariantFor(session.user_id));
  const [credibility, setCredibility] = useState(session?.credibility ?? 0);
  const [entries, setEntries] = useState([]);
  const [loading, setLoading] = useState(!isGuest);
  const [memberSince, setMemberSince] = useState(null);

  useEffect(() => {
    if (isGuest) return;
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        const [profile, logData] = await Promise.all([
          getProfile(session.user_id),
          getProfileLog(session.user_id, { limit: 200 }),
        ]);
        if (cancelled) return;
        setCredibility(profile.credibility ?? 0);
        setMemberSince(profile.created_at || null);
        setEntries(logData.entries || []);
      } catch (_) {
        /* keep optimistic session values */
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, [isGuest, session?.user_id]);

  const pickVariant = (id) => {
    setVariant(id);
    try { localStorage.setItem(`kw_avatar:${session.user_id}`, String(id)); } catch (_) {}
  };

  const name = getLoginName() || "guest";
  const famName = (WIZARD_FAMILIES[variant] || WIZARD_FAMILIES[0]).name;
  const { tier, next } = karmaProgress(credibility);
  const karmaPct = Math.min(100, (credibility / next) * 100);
  const stats = computeStats(entries);
  const sinceLabel = memberSince
    ? new Date(memberSince).toLocaleDateString(undefined, { month: "short", year: "numeric" })
    : null;

  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className="scroll-panel">
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>
        <div className="panel-title">{t('page.profile.title')}</div>

        {isGuest ? (
          <div className="login-error" style={{ marginTop: 16 }}>
            You're browsing as a guest. Sign in to claim a profile, pick an avatar, and earn karma.
          </div>
        ) : loading ? (
          <div className="profile-hero profile-skeleton" aria-hidden="true">
            <div className="profile-avatar-frame profile-shimmer" style={{ width: 96, height: 96 }} />
            <div style={{ flex: 1 }}>
              <div className="profile-shimmer" style={{ height: 18, width: "60%", marginBottom: 10 }} />
              <div className="profile-shimmer" style={{ height: 12, width: "40%" }} />
            </div>
          </div>
        ) : (
          <>
            <div className="profile-hero">
              <div className="profile-avatar-frame">
                <PixelAvatar name={name} variant={variant} size={96} />
              </div>
              <div className="profile-id">
                <div className="profile-name">{name}</div>
                <div className="profile-class">{famName} Mage</div>
                <span className="profile-tier">★ {tier}</span>
                <div className="profile-since">
                  {sinceLabel ? `Village watcher since ${sinceLabel}` : "Village watcher"}
                </div>
                {session.email && <div className="profile-email">{session.email}</div>}
              </div>
            </div>

            <div className="karma-card profile-karma">
              <div className="karma-left">
                <div className="karma-label">KARMA</div>
                <div className="karma-number">{credibility.toLocaleString()}</div>
              </div>
              <div className="karma-right">
                <div className="karma-tier">{tier}</div>
                <div className="karma-sub">Credibility earned from the kampong</div>
                <div className="karma-bar">
                  <div className="karma-bar-fill" style={{ width: karmaPct + "%" }} />
                </div>
                <div className="karma-progress">{Math.max(0, next - credibility)} pts to next tier</div>
              </div>
            </div>

            <div className="section-head">YOUR TALLY</div>
            <div className="stats-grid">
              {stats.map((s) => (
                <div key={s.label} className="stat-card">
                  <div className="stat-value">{s.value}</div>
                  <div className="stat-label">{s.label}</div>
                </div>
              ))}
            </div>

            <div className="section-head">CHOOSE YOUR ROBE</div>
            <div className="avatar-picker" role="radiogroup" aria-label="Wizard robe colour">
              {WIZARD_FAMILIES.map((av) => (
                <button
                  key={av.id}
                  className={`avatar-swatch ${variant === av.id ? "is-active" : ""}`}
                  onClick={() => pickVariant(av.id)}
                  role="radio"
                  aria-checked={variant === av.id}
                  aria-label={`${av.name} robe`}
                  title={av.name}
                >
                  <PixelAvatar name={name} variant={av.id} size={48} />
                </button>
              ))}
            </div>
            <div className="avatar-pick-label">Robe colour: <b>{famName}</b> · your hat jewel & sigils are unique to <b>{name}</b></div>

            <button
              className="btn-primary"
              style={{ marginTop: 18 }}
              onClick={() => onOpen?.('reports')}
            >
              VIEW FULL ACTIVITY LOG
            </button>
          </>
        )}
      </div>
    </div>
  );
}

function OptionsPage({ onClose, onOpen }) {
  const { useState } = React;
  const { t, lang, setLang } = useT();
  const [notify, setNotify] = useState(NOTIFY_DEFAULTS);
  const [kampongs, setKampongs] = useState(KAMPONGS_DEFAULT);
  const [toast, setToast] = useState(null);

  const toggle = (id) => setNotify(n => n.map(x => x.id === id ? { ...x, on: !x.on } : x));
  const remove = (i) => setKampongs(k => k.filter((_, idx) => idx !== i));
  const addOne = () => {
    setKampongs(k => [...k, { name: "Penang", count: "62K" }]);
    setToast(t('settings.kampongAdded', { name: 'Penang' })); setTimeout(() => setToast(null), 2200);
  };
  const pickLang = (code) => {
    setLang(code);
    const picked = LANGS.find(l => l.code === code);
    setToast(`${t('settings.langChanged')}: ${picked?.name || code}`);
    setTimeout(() => setToast(null), 2200);
  };
  const resetTour = () => {
    try { localStorage.removeItem('kw_tour_seen_v1'); } catch(e) {}
    setToast(t('settings.tourReset'));
    setTimeout(() => setToast(null), 2400);
  };

  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className="scroll-panel">
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>
        <HouseBanner title={t('settings.title')} eyebrow={t('settings.eyebrow')} accent="var(--window-glow)" art={SettingsHouseArt} />
        <div className="panel-subtitle">
          {t('settings.subtitle.prefix')} <b>{getLoginName() || 'guest'}</b> {t('settings.subtitle.suffix')}
        </div>

        <button className="profile-link-btn" onClick={() => onOpen?.('profile')}>
          <span className="profile-link-avatar">
            <PixelAvatar
              name={getLoginName() || 'guest'}
              variant={(getSession() && !getSession().isGuest) ? avatarVariantFor(getSession().user_id) : 0}
              size={40}
            />
          </span>
          <span className="profile-link-text">
            <span className="profile-link-title">{t('settings.profileLink.title')}</span>
            <span className="profile-link-sub">{t('settings.profileLink.sub')}</span>
          </span>
          <span className="profile-link-arrow">›</span>
        </button>

        <div className="section-head">{t('settings.notifications')}</div>
        <div className="opt-list">
          {notify.map(n => (
            <div key={n.id} className="opt-row">
              <div className="opt-main">
                <div className="opt-label">{t(`notify.${n.id}.label`)}</div>
                <div className="opt-desc">{t(`notify.${n.id}.desc`)}</div>
              </div>
              <button
                className={`toggle ${n.on ? 'on' : ''}`}
                onClick={() => toggle(n.id)}
                aria-pressed={n.on}
              >
                <span className="toggle-knob" />
              </button>
            </div>
          ))}
        </div>

        <div className="section-head">{t('settings.language')}</div>
        <div className="lang-row">
          {LANGS.map(l => (
            <button
              key={l.code}
              className={`lang-btn ${lang === l.code ? 'active' : ''}`}
              onClick={() => pickLang(l.code)}
              title={l.name}
            >
              {l.label}
            </button>
          ))}
        </div>
        <div className="lang-note">{t('settings.language.selected')} <b>{LANGS.find(l => l.code === lang)?.name}</b></div>

        <div className="section-head">{t('settings.kampongs')}</div>
        <div className="opt-list">
          {kampongs.map((k, i) => (
            <div key={i} className="opt-row">
              <div className="opt-main">
                <div className="opt-label">🏘 {k.name}</div>
                <div className="opt-desc">{k.count} {t('settings.watchers')}</div>
              </div>
              <button className="opt-remove" onClick={() => remove(i)}>{t('settings.remove')}</button>
            </div>
          ))}
        </div>
        <button className="btn-primary" onClick={addOne} style={{ marginTop: 10 }}>{t('settings.addKampong')}</button>

        <div className="section-head danger">{t('settings.danger')}</div>
        <div className="danger-row">
          <button className="btn-danger" onClick={resetTour}>{t('settings.resetTour')}</button>
          <button className="btn-danger" onClick={() => {
            clearLogin();
            location.reload();
          }}>{t('settings.signOut')}</button>
        </div>

        {toast && (
          <div className="flag-toast">
            <b>{t('settings.updated')}</b>
            <span>{toast}</span>
          </div>
        )}
      </div>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────
   Stub overlay (fallback for any unmapped house id)
   ──────────────────────────────────────────────────────────────────*/
function StubPage({ title, blurb, accent, onClose }) {
  return (
    <div className="overlay" onClick={(e) => e.target.classList.contains('overlay') && onClose()}>
      <div className="scroll-panel" style={{ maxWidth: 460, textAlign: 'center' }}>
        <button className="panel-close" onClick={onClose} aria-label="Close">✕</button>
        <svg className="stub-icon" viewBox="0 0 64 64" style={{ shapeRendering: 'crispEdges' }}>
          <rect x="14" y="22" width="36" height="28" fill={accent || "var(--roof-mid)"} />
          <polygon points="10,22 32,8 54,22" fill="var(--roof-dark)" />
          <rect x="26" y="32" width="12" height="18" fill="var(--wood-darkest)" />
          <rect x="34" y="40" width="2" height="2" fill="var(--metal-shine)" />
        </svg>
        <div className="panel-title">{title}</div>
        <div className="stub-text">{blurb}</div>
        <div className="stub-pill">UNDER CONSTRUCTION</div>
        <div style={{ marginTop: 20 }}>
          <button className="btn-primary" onClick={onClose}>BACK TO THE KAMPONG</button>
        </div>
      </div>
    </div>
  );
}

export {
  WatchtowerPage, BoardPage, StubPage,
  ReportPage, LearnPage, MyLogsPage, OptionsPage, ProfilePage,
  BILLBOARD_PREVIEW,
};
