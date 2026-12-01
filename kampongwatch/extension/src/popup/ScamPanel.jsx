import React from 'react';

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
  scam: { badge: 'DANGER',  mark: '✕' },
};

export default function ScamPanel({ verdict }) {
  if (!verdict) return null;

  const tier = verdict.tier || 'warn';
  const meta = TIER_META[tier] || TIER_META.warn;
  const reasons = verdict.reasons || [];

  return (
    <section className={`kw-hero kw-hero-${tier}`}>
      <div className="kw-hero-top">
        <div className="kw-hero-info">
          <span className={`kw-hero-badge ${tier}`}>{meta.mark} {meta.badge}</span>
          <div className="kw-hero-title">{verdict.title}</div>
          <div className="kw-hero-host">{hostOf(verdict.subject)}</div>
          {verdict.scamType && <span className="kw-type kw-hero-type">{verdict.scamType}</span>}
        </div>
      </div>

    </section>
  );
}
