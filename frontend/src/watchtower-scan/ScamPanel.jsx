import React from 'react';
import TrustGauge from './TrustGauge.jsx';

function hostOf(url = '') {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}

const TIER_META = {
  safe: { badge: 'TRUSTED', mark: '✓' },
  warn: { badge: 'CAUTION', mark: '!' },
  scam: { badge: 'DANGER', mark: '✕' },
};

function trustScore(verdict) {
  const conf = Math.round((verdict.confidence || 0) * 100);
  if (verdict.tier === 'safe') return conf;
  return Math.max(2, 100 - conf);
}

export default function ScamPanel({ verdict }) {
  if (!verdict) return null;

  const tier = verdict.tier || 'warn';
  const meta = TIER_META[tier] || TIER_META.warn;
  const score = trustScore(verdict);
  const reasons = verdict.reasons || [];

  return (
    <section className={`kw-hero kw-hero-${tier}`}>
      <div className="kw-hero-top">
        <TrustGauge value={score} tier={tier} />
        <div className="kw-hero-info">
          <span className={`kw-hero-badge ${tier}`}>{meta.mark} {meta.badge}</span>
          <div className="kw-hero-title">{verdict.title}</div>
          <div className="kw-hero-host">{hostOf(verdict.subject)}</div>
          {verdict.confidence > 0 && (
            <div className="kw-hero-conf">{Math.round(verdict.confidence * 100)}% confidence</div>
          )}
          {verdict.scamType && <span className="kw-type kw-hero-type">{verdict.scamType}</span>}
        </div>
      </div>

      {reasons.length > 0 && (
        <ul className="kw-reasons kw-hero-reasons">
          {reasons.map((r, i) => (
            <li className={`kw-reason kw-reason-${tier}`} style={{ '--i': i }} key={i}>{r}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
