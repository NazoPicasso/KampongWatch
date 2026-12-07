import React, { useEffect, useRef, useState } from 'react';

// TrustGauge — pixel-themed circular trust-score ring.
// Adapted from a 21st.dev "Gauge" (dual-arc strokeDasharray technique) into a
// dependency-free component that matches the KampongWatch parchment/wood theme.
// `value` 0..100, `tier` drives the colour (safe=green, warn=amber, scam=red).

const TIER = {
  safe: { ring: '#4a8a3a', track: '#cbe3b9' },
  warn: { ring: '#d68b1a', track: '#f0ddb4' },
  scam: { ring: '#c8473e', track: '#eec5c0' },
};

const prefersReducedMotion = () =>
  typeof window !== 'undefined' &&
  window.matchMedia &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export default function TrustGauge({ value = 0, tier = 'warn', size = 128, strokeWidth = 13 }) {
  const target = Math.max(0, Math.min(100, value));
  const [shown, setShown] = useState(prefersReducedMotion() ? target : 0);
  const raf = useRef();

  useEffect(() => {
    if (prefersReducedMotion()) {
      setShown(target);
      return undefined;
    }
    const start = performance.now();
    const dur = 950;
    const tick = (now) => {
      const t = Math.min(1, (now - start) / dur);
      const eased = 1 - Math.pow(1 - t, 3); // easeOutCubic
      setShown(target * eased);
      if (t < 1) raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [target]);

  const C = 100;
  const r = C / 2 - strokeWidth / 2;
  const circ = 2 * Math.PI * r;
  const gap = 0.07 * circ;               // small notch at the bottom (gauge feel)
  const usable = circ - gap;
  const pct = shown / 100;
  const colors = TIER[tier] || TIER.warn;
  // Rotate so the gap is centred at the bottom and the arc sweeps up & around.
  const rot = 90 + (gap / circ) * 180;

  return (
    <svg
      className="kw-gauge"
      viewBox={`0 0 ${C} ${C}`}
      width={size}
      height={size}
      shapeRendering="crispEdges"
      aria-hidden="true"
    >
      <g transform={`rotate(${rot} ${C / 2} ${C / 2})`}>
        <circle
          cx={C / 2} cy={C / 2} r={r}
          fill="none" stroke={colors.track} strokeWidth={strokeWidth}
          strokeDasharray={`${usable} ${circ}`} strokeLinecap="butt"
        />
        <circle
          cx={C / 2} cy={C / 2} r={r}
          fill="none" stroke={colors.ring} strokeWidth={strokeWidth}
          strokeDasharray={`${Math.max(0, usable * pct)} ${circ}`} strokeLinecap="butt"
        />
      </g>
      <text x="50%" y="47%" textAnchor="middle" dominantBaseline="middle" className="kw-gauge-num">
        {Math.round(shown)}
      </text>
      <text x="50%" y="68%" textAnchor="middle" dominantBaseline="middle" className="kw-gauge-lbl">
        TRUST
      </text>
    </svg>
  );
}
