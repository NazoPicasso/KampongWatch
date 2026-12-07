import React, { useMemo, useState } from 'react';
import { veritasTier } from '../lib/api.js';

function verdictLabel(v) {
  return String(v || 'UNVERIFIABLE').replace(/_/g, ' ');
}

function ScoreBar({ score }) {
  const n = Math.max(0, Math.min(100, Number(score) || 0));
  let fill = 'var(--accent-amber)';
  if (n >= 70) fill = 'var(--accent-green)';
  else if (n < 35) fill = 'var(--accent-red)';
  return (
    <div className="kw-score-wrap" title={`Truth score: ${n}/100`}>
      <div className="kw-score-bar">
        <span className="kw-score-fill" style={{ transform: `scaleX(${n / 100})`, background: fill }} />
      </div>
      <span className="kw-score-num">{n}</span>
    </div>
  );
}

function buildClaimRows(veritas) {
  const results = veritas?.results || [];
  const toCheck = (veritas?.claims_to_check?.length
    ? veritas.claims_to_check
    : veritas?.claims_extracted) || [];

  const byIndex = new Map();
  const byClaim = new Map();
  for (const r of results) {
    if (r.index != null) byIndex.set(r.index, r);
    const key = (r.claim_checked || r.claim || '').trim();
    if (key) byClaim.set(key, r);
  }

  const checkingIndex = veritas?.checking_index;
  const inProgress = veritas?.status === 'EXTRACTING' || veritas?.status === 'CHECKING';

  if (toCheck.length) {
    return toCheck
      .map((claim, i) => {
        const index = i + 1;
        const raw = byIndex.get(index) || byClaim.get(claim.trim()) || null;
        const skipped = !!raw?.skipped;
        const result = skipped ? null : raw;
        let rowStatus = 'queued';
        if (result) rowStatus = 'done';
        else if (checkingIndex === index) rowStatus = 'checking';
        else if (!inProgress && (skipped || !raw)) rowStatus = 'skipped';
        return {
          index,
          claim,
          result,
          rowStatus,
          checked: !!result,
        };
      })
      .filter((row) => row.rowStatus !== 'skipped');
  }

  return results
    .filter((r) => !r.skipped)
    .map((r, i) => ({
      index: r.index ?? i + 1,
      claim: r.claim_checked || r.claim || '',
      result: r,
      rowStatus: 'done',
      checked: true,
    }));
}

function ProgressBar({ veritas }) {
  const progress = veritas?.progress || {};
  const { phase, done = 0, total = 0 } = progress;

  if (phase === 'extract') {
    return (
      <div className="kw-veritas-progress">
        <div className="kw-progress-track kw-progress-indeterminate">
          <span className="kw-progress-fill kw-progress-fill-indeterminate" />
        </div>
        <p className="kw-progress-label">Summarising article into claims…</p>
      </div>
    );
  }

  if (phase === 'check' && total > 0) {
    const pct = Math.round((done / total) * 100);
    return (
      <div className="kw-veritas-progress">
        <div className="kw-progress-track">
          <span className="kw-progress-fill" style={{ transform: `scaleX(${pct / 100})` }} />
        </div>
        <p className="kw-progress-label">
          Validated {done} / {total} claims
          {veritas.checking_claim && done < total && (
            <span className="kw-progress-sub"> — checking claim {veritas.checking_index}</span>
          )}
        </p>
      </div>
    );
  }

  if (phase === 'done' && total > 0) {
    return (
      <div className="kw-veritas-progress kw-veritas-progress-done">
        <div className="kw-progress-track">
          <span className="kw-progress-fill" style={{ transform: 'scaleX(1)' }} />
        </div>
        <p className="kw-progress-label">All {total} claims validated</p>
      </div>
    );
  }

  return null;
}

function ClaimDetail({ row }) {
  const r = row.result;
  if (!r) {
    if (row.rowStatus === 'checking') {
      return <p className="kw-claim-detail-muted">Veritas is checking this claim…</p>;
    }
    return <p className="kw-claim-detail-muted">Waiting in queue…</p>;
  }
  const sources = r.relevant_sources || [];
  return (
    <div className="kw-claim-detail">
      <p className="kw-claim-detail-text">{row.claim}</p>
      {r.interpreted_claim && r.interpreted_claim !== row.claim && (
        <p className="kw-claim-detail-sub">
          <strong>Interpreted:</strong> {r.interpreted_claim}
        </p>
      )}
      {r.interpretation_note && (
        <p className="kw-claim-detail-sub">{r.interpretation_note}</p>
      )}
      <div className="kw-claim-detail-metrics">
        <span>Truth: <strong>{r.truth_score ?? '—'}/100</strong></span>
        <span>Confidence: <strong>{r.confidence_index != null ? Math.round(r.confidence_index * 100) : '—'}%</strong></span>
      </div>
      {r.from_cache && (
        <p className="kw-claim-detail-sub kw-cache-note">
          Served from village cache — pre-computed analysis stored in claims DB.
        </p>
      )}
      {r.reasoning && <p className="kw-claim-detail-reason">{r.reasoning}</p>}
      {r.recommendation && (
        <p className="kw-claim-detail-rec"><strong>Tip:</strong> {r.recommendation}</p>
      )}
      {sources.length > 0 && (
        <ul className="kw-claim-detail-sources">
          {sources.map((src, i) => (
            <li key={i}>
              <a href={src} target="_blank" rel="noopener noreferrer">{src}</a>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function VeritasPanel({ veritas, busy = false }) {
  const [expanded, setExpanded] = useState(null);

  const rows = useMemo(() => (veritas ? buildClaimRows(veritas) : []), [veritas]);

  if (!veritas) return null;

  if (veritas.status === 'SKIPPED') {
    const alignClass = veritas.scam_tier === 'scam' ? 'scam' : 'warn';
    return (
      <section className={`kw-section kw-section-veritas kw-section-skipped kw-section-skipped-${alignClass}`}>
        <header className="kw-section-head">
          <span className="kw-section-icon">📜</span>
          <span>Veritas fact-check</span>
          <span className={`kw-pill kw-pill-${alignClass}`}>Skipped</span>
        </header>
        <p className="kw-section-empty">{veritas.message}</p>
        <p className="kw-section-empty kw-section-note">
          Scam and fact-check results stay aligned — we do not validate claims on flagged pages.
        </p>
      </section>
    );
  }

  if (veritas.status === 'NO_CLAIMS') {
    return (
      <section className="kw-section kw-section-veritas">
        <header className="kw-section-head">
          <span className="kw-section-icon">📜</span>
          <span>Veritas fact-check</span>
        </header>
        <p className="kw-section-empty">{veritas.message || 'No claims found on this page.'}</p>
      </section>
    );
  }

  const isExtracting = veritas.status === 'EXTRACTING';
  const isChecking = veritas.status === 'CHECKING';
  const checkedCount = rows.filter((r) => r.checked).length;
  const avgScore = rows.filter((r) => r.result?.truth_score != null).length
    ? Math.round(
        rows.reduce((s, r) => s + (r.result?.truth_score || 0), 0)
        / rows.filter((r) => r.result?.truth_score != null).length,
      )
    : null;

  const warnBanner = veritas.scam_tier === 'warn'
    ? 'Aegis flagged suspicious patterns on this page — treat fact-check results with caution.'
    : null;

  return (
    <section className="kw-section kw-section-veritas">
      <header className="kw-section-head">
        <span className="kw-section-icon">📜</span>
        <span>Veritas fact-check</span>
        {busy && <span className="kw-pill kw-pill-live">Live</span>}
        {!busy && (veritas.status === 'MOCK' || veritas.status === 'OFFLINE') && (
          <span className="kw-pill kw-pill-warn">
            {veritas.status === 'OFFLINE' ? 'API offline' : 'Demo'}
          </span>
        )}
      </header>

      {warnBanner && <p className="kw-section-caution">{warnBanner}</p>}

      <ProgressBar veritas={veritas} />

      <div className="kw-stat-row">
        <div className="kw-stat">
          <span className="kw-stat-val">{rows.length || '…'}</span>
          <span className="kw-stat-lbl">extracted</span>
        </div>
        <div className="kw-stat">
          <span className="kw-stat-val">{isExtracting ? '…' : checkedCount}</span>
          <span className="kw-stat-lbl">validated</span>
        </div>
        {avgScore != null && (
          <div className="kw-stat">
            <span className="kw-stat-val">{avgScore}</span>
            <span className="kw-stat-lbl">avg score</span>
          </div>
        )}
      </div>

      {(rows.length > 0 || isExtracting) && (
        <div className="kw-claims-table-wrap">
          <table className="kw-claims-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Score</th>
                <th>Verdict</th>
                <th>Claim</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && isExtracting && (
                <tr className="kw-claims-row is-checking">
                  <td colSpan={4} className="kw-td-extracting">
                    <span className="kw-row-spinner" aria-hidden="true" />
                    Extracting claims from page…
                  </td>
                </tr>
              )}
              {rows.map((row) => {
                const r = row.result;
                const tier = r ? veritasTier(r.verdict) : 'warn';
                const isOpen = expanded === row.index;
                return (
                  <React.Fragment key={`row-${row.index}`}>
                    <tr
                      className={`kw-claims-row is-${row.rowStatus} ${isOpen ? 'is-open' : ''}`}
                      onClick={() => setExpanded(isOpen ? null : row.index)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setExpanded(isOpen ? null : row.index);
                        }
                      }}
                    >
                      <td className="kw-td-idx">{row.index}</td>
                      <td className="kw-td-score">
                        {row.rowStatus === 'checking' && (
                          <span className="kw-checking-label">
                            <span className="kw-row-spinner" aria-hidden="true" />
                          </span>
                        )}
                        {row.rowStatus === 'queued' && (
                          <span className="kw-pending-label">queued</span>
                        )}
                        {r?.truth_score != null && (
                          <ScoreBar score={r.truth_score} />
                        )}
                      </td>
                      <td className="kw-td-verdict">
                        {row.rowStatus === 'checking' && (
                          <span className="kw-verdict-pill warn">checking</span>
                        )}
                        {row.rowStatus === 'queued' && (
                          <span className="kw-pending-label">—</span>
                        )}
                        {r && (
                          <span className={`kw-verdict-pill ${tier}`} title={r.from_cache ? 'From claims cache' : undefined}>
                            {verdictLabel(r.verdict)}
                            {r.from_cache && <span className="kw-cache-tag">cached</span>}
                          </span>
                        )}
                      </td>
                      <td className="kw-td-claim">{row.claim}</td>
                    </tr>
                    {isOpen && (
                      <tr className="kw-claims-detail-row">
                        <td colSpan={4}>
                          <ClaimDetail row={row} />
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {!isExtracting && (
        <p className="kw-table-hint">
          {isChecking ? 'Scores appear as each claim is validated.' : 'Tap a row for full reasoning and sources.'}
        </p>
      )}
    </section>
  );
}
