// tour.jsx
import React from 'react';
// KampongWatch — first-launch interactive tour ("coach marks" / "product tour").
// Walks the user through each building one step at a time, with a pixel-art
// speech bubble pointing to the spotlit element.

const TOUR_STEPS = [
  {
    id: 'welcome',
    target: 'center',
    title: 'WELCOME, NEIGHBOUR',
    body: "Selamat datang! This is your kampong — a village that watches out for scams together. Let me give you a quick tour.",
  },
  {
    id: 'watchtower',
    target: 'watchtower',
    title: 'THE WATCHTOWER',
    body: 'The watchman lives here. Paste a suspicious link, screenshot, or SMS — he returns a SAFE / SUSPICIOUS / SCAM verdict in under a second.',
  },
  {
    id: 'billboard',
    target: 'billboard',
    title: 'COMMUNITY BOARD',
    body: 'Trending scams the village is reporting right now. Tap APPROVE AS SCAM on any row to add your vote and warn your neighbours.',
  },
  {
    id: 'report',
    target: 'report',
    title: 'REPORT HOUSE',
    body: "Spotted a scam that isn't on the board yet? Knock here. The watchman will review your sighting and post it for the village.",
  },
  {
    id: 'learn',
    target: 'learn',
    title: 'THE LEARNING HUT',
    body: 'Short reads on how scammers trick people — fake bank logins, parcel-fee tricks, crypto drainers, and more.',
  },
  {
    id: 'reports',
    target: 'reports',
    title: 'MY LOGS',
    body: "Every link you've checked, every flag you've raised, and the karma points you've earned protecting the kampong.",
  },
  {
    id: 'settings',
    target: 'settings',
    title: 'OPTIONS',
    body: 'Notification preferences, language (EN / 中文 / BM / Tamil), and which kampongs you watch over.',
  },
  {
    id: 'guide',
    target: 'guide-fab',
    title: 'NEED A REMINDER?',
    body: 'Click the VILLAGE GUIDE button anytime to re-open this tour or read the workflow. Selamat menjaga — happy watching!',
  },
];

const TOUR_STORAGE_KEY = 'kw_tour_seen_v1';

function getTargetRect(target, layout, stageEl) {
  if (!stageEl || target === 'center') return null;
  const VB_W = 1600, VB_H = 900;
  const sr = stageEl.getBoundingClientRect();
  const sx = sr.width / VB_W;
  const sy = sr.height / VB_H;

  if (target === 'watchtower') {
    const b = layout.watchtower;
    return {
      x: sr.left + b.x * sx,
      y: sr.top + b.y * sy,
      w: b.w * sx,
      h: b.w * 2.0 * sy,
    };
  }
  if (target === 'billboard') {
    const b = layout.billboard;
    return {
      x: sr.left + b.x * sx,
      y: sr.top + b.y * sy,
      w: b.w * sx,
      h: b.w * 0.82 * sy,
    };
  }
  if (target === 'guide-fab') {
    const el = document.querySelector('.guide-fab');
    if (el) {
      const r = el.getBoundingClientRect();
      return { x: r.left, y: r.top, w: r.width, h: r.height };
    }
    return { x: sr.left + 16, y: sr.bottom - 70, w: 170, h: 50 };
  }
  const h = layout.houses.find(x => x.id === target);
  if (h) {
    return {
      x: sr.left + h.x * sx,
      y: sr.top + (h.y - 30) * sy,
      w: h.w * sx,
      h: (h.w + 50) * sy,
    };
  }
  return null;
}

function positionBubble(rect, bw, bh, target) {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const gap = 22;
  const pad = 20;

  if (!rect || target === 'center') {
    return {
      left: vw / 2 - bw / 2,
      top: vh / 2 - bh / 2,
      place: 'center',
    };
  }

  const spaceBelow = vh - (rect.y + rect.h);
  const spaceAbove = rect.y;
  let top, place;

  if (spaceBelow >= bh + gap + pad) {
    top = rect.y + rect.h + gap;
    place = 'below';
  } else if (spaceAbove >= bh + gap + pad) {
    top = rect.y - bh - gap;
    place = 'above';
  } else {
    place = (rect.x + rect.w / 2) < vw / 2 ? 'right' : 'left';
    top = Math.max(pad, Math.min(vh - bh - pad, rect.y + rect.h / 2 - bh / 2));
  }

  let left;
  if (place === 'left')  left = rect.x - bw - gap;
  else if (place === 'right') left = rect.x + rect.w + gap;
  else left = rect.x + rect.w / 2 - bw / 2;

  left = Math.max(pad, Math.min(vw - bw - pad, left));
  return { left, top, place };
}

function KampongTour({ open, stageRef, layout, onClose }) {
  const { useState, useEffect } = React;
  const [step, setStep] = useState(0);
  const [, setTick] = useState(0);

  useEffect(() => {
    if (open) setStep(0);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onResize = () => setTick(x => x + 1);
    window.addEventListener('resize', onResize);
    const id = requestAnimationFrame(() => setTick(x => x + 1));
    return () => {
      window.removeEventListener('resize', onResize);
      cancelAnimationFrame(id);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === 'Escape') onClose(true);
      else if (e.key === 'ArrowRight' || e.key === 'Enter') {
        setStep(s => (s < TOUR_STEPS.length - 1 ? s + 1 : (onClose(true), s)));
      } else if (e.key === 'ArrowLeft') {
        setStep(s => (s > 0 ? s - 1 : s));
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open || !stageRef.current) return null;

  const s = TOUR_STEPS[step];
  const rect = getTargetRect(s.target, layout, stageRef.current);
  const BUBBLE_W = 380;
  const BUBBLE_H = 250;
  const pos = positionBubble(rect, BUBBLE_W, BUBBLE_H, s.target);

  const next = () => {
    if (step < TOUR_STEPS.length - 1) setStep(step + 1);
    else onClose(true);
  };
  const back = () => { if (step > 0) setStep(step - 1); };

  const isLast = step === TOUR_STEPS.length - 1;

  return (
    <div className="tour-root" aria-live="polite">
      {rect ? (
        <>
          <div className="tour-shade" style={{ left: 0, top: 0, width: '100vw', height: rect.y + 'px' }} />
          <div className="tour-shade" style={{ left: 0, top: rect.y + 'px', width: rect.x + 'px', height: rect.h + 'px' }} />
          <div className="tour-shade" style={{ left: (rect.x + rect.w) + 'px', top: rect.y + 'px', right: 0, height: rect.h + 'px' }} />
          <div className="tour-shade" style={{ left: 0, top: (rect.y + rect.h) + 'px', width: '100vw', bottom: 0 }} />
          <div
            className="tour-spotlight"
            style={{ left: rect.x, top: rect.y, width: rect.w, height: rect.h }}
          />
        </>
      ) : (
        <div className="tour-shade tour-shade-full" />
      )}

      <div
        className={`tour-bubble place-${pos.place}`}
        style={{ left: pos.left, top: pos.top, width: BUBBLE_W }}
        role="dialog"
        aria-label={s.title}
      >
        <div className="tour-bubble-head">
          <span className="tour-step-num">
            {String(step + 1).padStart(2, '0')} / {String(TOUR_STEPS.length).padStart(2, '0')}
          </span>
          <button className="tour-skip" onClick={() => onClose(true)} aria-label="Skip tour">SKIP ✕</button>
        </div>
        <h3 className="tour-bubble-title">{s.title}</h3>
        <p className="tour-bubble-body">{s.body}</p>
        <div className="tour-dots" aria-hidden="true">
          {TOUR_STEPS.map((_, i) => (
            <span
              key={i}
              className={`tour-dot ${i === step ? 'active' : ''} ${i < step ? 'done' : ''}`}
            />
          ))}
        </div>
        <div className="tour-actions">
          <button
            className="tour-btn tour-btn-back"
            onClick={back}
            disabled={step === 0}
          >
            ← BACK
          </button>
          <button className="tour-btn tour-btn-next" onClick={next}>
            {isLast ? 'FINISH ✓' : 'NEXT →'}
          </button>
        </div>
      </div>
    </div>
  );
}

function hasSeenTour() {
  try { return localStorage.getItem(TOUR_STORAGE_KEY) === '1'; }
  catch (e) { return false; }
}
function markTourSeen() {
  try { localStorage.setItem(TOUR_STORAGE_KEY, '1'); }
  catch (e) {}
}

export { KampongTour, hasSeenTour, markTourSeen };
