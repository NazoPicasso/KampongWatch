// app.jsx
// KampongWatch — top-level scene + routing + tweaks.

import React, { useState, useRef, useEffect } from 'react';
import {
  useTweaks, TweaksPanel, TweakSection, TweakRadio, TweakButton,
} from './tweaks-panel.jsx';
import {
  PixelCloud, PixelMountains, PixelFarShore, PixelLake, PixelBoats, PixelTree, PixelBush,
  PixelGround, PixelPalm, PixelBanana, PixelSun, PixelStars,
} from './nature.jsx';
import {
  PixelHouse, PixelReportHouse, PixelLearnHut, PixelLogsHouse,
  PixelSettingsHouse, PixelWatchtower, PixelBillboard,
} from './buildings.jsx';
import {
  WatchtowerPage, BoardPage, ReportPage, LearnPage,
  MyLogsPage, OptionsPage, ProfilePage, BILLBOARD_PREVIEW,
} from './pages.jsx';
import { KampongTour, hasSeenTour, markTourSeen } from './tour.jsx';
import { LoginGate, hasLogin } from './login.jsx';
import { useT } from './i18n.js';

const TWEAK_DEFAULTS = /*EDITMODE-BEGIN*/{
  "time": "day",
  "layout": "linear",
  "billboardStyle": "rustic",
  "verdictStyle": "card"
}/*EDITMODE-END*/;

/* Raster scene backdrop. Set to an image path (relative to KampongWatch.html)
   to paint the village over a pixel-art illustration; set to null to use the
   fully hand-drawn SVG scene (mountains, lake, trees, ground).
   NOTE: needs a high-resolution image (~1920×1080). Low-res files look blocky. */
const SCENE_BG = null;

/* Mobile quick-access dock — mirrors the buildings as a tap bar so every tool
   stays reachable when the sliced village crops side buildings off-screen.
   Keys must match the openPage values used in <App />. Labels are translated
   at render time via i18n (dock.<key>). */
const MOBILE_DOCK_ITEMS = [
  { key: 'watchtower', icon: '🗼' },
  { key: 'billboard',  icon: '📋' },
  { key: 'report',     icon: '🚨' },
  { key: 'learn',      icon: '📖' },
  { key: 'reports',    icon: '📜' },
  { key: 'settings',   icon: '⚙️' },
];

function HoverLabel({ x, y, title, description, visible }) {
  return (
    <div
      className={`hotspot-label ${visible ? 'show' : ''}`}
      style={{ left: x, top: y }}
    >
      <div className="hl-title">{title}</div>
      {description && <div className="hl-desc">{description}</div>}
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────
   Building positions
   Two layouts: "linear" (spread across) and "clustered" (tighter, organic)
   ──────────────────────────────────────────────────────────────────*/
const LAYOUTS = {
  linear: {
    watchtower: { x: 690, y: 140, w: 220 },
    billboard:  { x: 600, y: 600, w: 400 },
    houses: [
      // Houses pulled DOWN into the foreground grass and sized up a little; the
      // compact centred staircase frees the inner slots so the bigger huts still
      // clear the stairs. Bases kept ~728-764 with the shoreline + palms behind.
      // Report — far left slot (x nudged so the letterbox clears the edge).  H=338 → base ≈728
      { id: "report",   x: 48,   y: 390, w: 256, label: "Report",   doorColor: "#9b3a2c", text: "REPORT"   },
      // Learn — left inner slot, right edge ≈562 clears the left handrail (x≈714); H=217 → base ≈745
      { id: "learn",    x: 326,  y: 528, w: 236, label: "Learn",    doorColor: "#3d6e8a", text: "LEARN"    },
      // My Logs — right inner slot, left edge ≈1060 clears the right handrail (x≈886); H=342 → base ≈764
      { id: "reports",  x: 1060, y: 422, w: 236, label: "My Logs",  doorColor: "#5a3a86", text: "MY LOGS"  },
      // Options — far right slot; H=205 → base ≈728
      { id: "settings", x: 1316, y: 523, w: 256, label: "Settings", doorColor: "#6b4f1f", text: "OPTIONS"  },
    ],
  },
  clustered: {
    watchtower: { x: 670, y: 110, w: 240 },
    billboard:  { x: 230, y: 640, w: 340 },
    houses: [
      { id: "report",   x: 980,  y: 450, w: 230, label: "Report",   doorColor: "#9b3a2c", text: "REPORT"   },
      { id: "learn",    x: 1200, y: 480, w: 210, label: "Learn",    doorColor: "#3d6e8a", text: "LEARN"    },
      { id: "reports",  x: 1340, y: 510, w: 180, label: "My Logs",  doorColor: "#5a3a86", text: "MY LOGS"  },
      { id: "settings", x: 60,   y: 500, w: 200, label: "Settings", doorColor: "#6b4f1f", text: "OPTIONS"  },
    ],
  },
};

/* ──────────────────────────────────────────────────────────────────
   The kampong scene (SVG, scales to viewport)
   ──────────────────────────────────────────────────────────────────*/
function KampongScene({ onOpen, isNight, layout, stageRef, guideOpen, setGuideOpen, onReplayTour }) {
  const VB_W = 1600;
  const VB_H = 900;
  const [hover, setHover] = useState(null);
  const { t: tr } = useT();

  const L = LAYOUTS[layout] || LAYOUTS.linear;

  // Hover label positions (in CSS px) — convert from SVG coords
  const labelPosFor = (key) => {
    if (!stageRef.current) return { left: 0, top: 0 };
    const rect = stageRef.current.getBoundingClientRect();
    const scaleX = rect.width / VB_W;
    const scaleY = rect.height / VB_H;
    let cx, cy, text;
    if (key === 'watchtower') {
      const b = L.watchtower;
      cx = b.x + b.w / 2; cy = b.y; text = tr('nav.watchtower.title').toUpperCase();
    } else if (key === 'billboard') {
      const b = L.billboard;
      cx = b.x + b.w / 2; cy = b.y - 30; text = tr('nav.billboard.title').toUpperCase();
    } else {
      const h = L.houses.find(h => h.id === key);
      if (!h) return { left: 0, top: 0, text: '', desc: '' };
      cx = h.x + h.w / 2; cy = h.y; text = tr(`nav.${key}.title`).toUpperCase();
    }
    return {
      left: cx * scaleX,
      top:  cy * scaleY,
      text,
      desc: tr(`nav.${key}.desc`),
    };
  };

  // Hover label
  const labelInfo = hover ? labelPosFor(hover) : null;

  return (
    <div className="stage" ref={stageRef}>
      <svg
        className="scene-svg pixelart"
        viewBox={`0 0 ${VB_W} ${VB_H}`}
        preserveAspectRatio="xMidYMid slice"
        overflow="hidden"
        onMouseLeave={() => setHover(null)}
      >
        {/* ── Scene backdrop: raster illustration if provided, else the drawn pixel scene ── */}
        {SCENE_BG && (
          <image
            href={SCENE_BG}
            x={0} y={0} width={VB_W} height={VB_H}
            preserveAspectRatio="xMidYMid slice"
            style={{ imageRendering: 'auto' }}
          />
        )}
        {SCENE_BG && isNight && (
          <rect x={0} y={0} width={VB_W} height={VB_H} fill="#0b1438" opacity="0.5" />
        )}

        {!SCENE_BG && (<>
        {/* Sky gradient + warm horizon haze — declared inline so it picks up theme vars */}
        <defs>
          <linearGradient id="sky-grad" x1="0" y1="0" x2="0" y2="1">
            {/* Richer multi-stop sky — deep zenith → mid cerulean → hazy horizon */}
            <stop offset="0%"   stopColor={isNight ? '#060d22' : '#0d4fa0'} />
            <stop offset="18%"  stopColor={isNight ? '#0a1530' : '#1565C0'} />
            <stop offset="42%"  stopColor={isNight ? '#152049' : '#2e8fd8'} />
            <stop offset="65%"  stopColor={isNight ? '#1c2a58' : '#5ab8e8'} />
            <stop offset="82%"  stopColor={isNight ? '#22305e' : '#90d4f0'} />
            <stop offset="100%" stopColor={isNight ? '#283568' : '#c8eaf8'} />
          </linearGradient>

          {/* Warm horizon glow — the sky warms to amber/gold near the treeline */}
          <linearGradient id="horizon-glow" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%"   stopColor={isNight ? '#1a2a60' : '#ffe8a0'} stopOpacity="0" />
            <stop offset="60%"  stopColor={isNight ? '#1a2a60' : '#ffd060'} stopOpacity={isNight ? 0 : 0.18} />
            <stop offset="100%" stopColor={isNight ? '#1a2a60' : '#ffb030'} stopOpacity={isNight ? 0.08 : 0.32} />
          </linearGradient>

          {/* Radial sun halo — wider and softer */}
          <radialGradient id="sun-glow" cx="50%" cy="50%" r="50%">
            <stop offset="0%"   stopColor={isNight ? '#cdd8ff' : '#fff7c0'} stopOpacity={isNight ? 0.22 : 0.7} />
            <stop offset="45%"  stopColor={isNight ? '#cdd8ff' : '#ffe880'} stopOpacity={isNight ? 0.08 : 0.25} />
            <stop offset="100%" stopColor={isNight ? '#cdd8ff' : '#ffd040'} stopOpacity="0" />
          </radialGradient>

          {/* Pixel-dither texture */}
          <pattern id="sky-dither" width="8" height="8" patternUnits="userSpaceOnUse">
            <rect x="0" y="0" width="2" height="2" fill={isNight ? '#dfe7ff' : '#ffffff'} />
            <rect x="4" y="4" width="2" height="2" fill={isNight ? '#dfe7ff' : '#ffffff'} />
          </pattern>
          <linearGradient id="dither-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%"   stopColor="#fff" stopOpacity="1" />
            <stop offset="60%"  stopColor="#fff" stopOpacity="0.5" />
            <stop offset="100%" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
          <mask id="dither-mask">
            <rect x="0" y="0" width={VB_W} height="460" fill="url(#dither-fade)" />
          </mask>
        </defs>

        {/* ── Sky base gradient ── */}
        <rect x="0" y="0" width={VB_W} height={VB_H} fill="url(#sky-grad)" />

        {/* Warm horizon glow band */}
        <rect x="0" y="200" width={VB_W} height="260" fill="url(#horizon-glow)" />

        {/* Dither overlay */}
        <rect x="0" y="0" width={VB_W} height="460" fill="url(#sky-dither)"
              opacity={isNight ? 0.16 : 0.08} mask="url(#dither-mask)" />

        {/* ── Atmospheric light rays from sun (day only) ── */}
        {!isNight && (
          <g opacity="0.07">
            {[0, 18, 36, 54, 72, 90, 108].map((angle, i) => {
              const rad = (angle - 20) * Math.PI / 180;
              const len = 700;
              return (
                <line key={`ray${i}`}
                  x1={1240} y1={300}
                  x2={1240 + Math.cos(rad) * len}
                  y2={300  + Math.sin(rad) * len}
                  stroke="#fff8d0" strokeWidth={28 + i * 8}
                  strokeLinecap="round"
                />
              );
            })}
          </g>
        )}

        {/* Stars (night only) */}
        {isNight && <PixelStars w={VB_W} h={420} count={80} />}

        {/* ── High-altitude cirrus streaks (day only) ── */}
        {!isNight && (
          <g opacity="0.28" stroke="#e8f4ff" strokeLinecap="round" fill="none">
            <g style={{ animation: 'cloud-drift 220s linear infinite', animationDelay: '0s' }}>
              <path d="M-80,55 q120,-8 200,4 q80,10 140,-2" strokeWidth="5"/>
              <path d="M-40,68 q90,-5 150,3 q60,7 100,-1" strokeWidth="3"/>
            </g>
            <g style={{ animation: 'cloud-drift 260s linear infinite', animationDelay: '-80s' }}>
              <path d="M-60,30 q150,-10 240,6 q90,12 160,-4" strokeWidth="4"/>
              <path d="M-20,18 q100,-6 180,4" strokeWidth="2.5"/>
            </g>
            <g style={{ animation: 'cloud-drift 190s linear infinite', animationDelay: '-140s' }}>
              <path d="M-50,88 q110,-6 190,5 q80,8 120,-2" strokeWidth="3.5"/>
            </g>
          </g>
        )}

        {/* ── Cumulus clouds — 5 layers at different heights/speeds/scales ── */}
        <g>
          {/* Layer 1 — large, slow, low */}
          <g style={{ animation: 'cloud-drift 90s linear infinite' }}>
            <PixelCloud x={-60} y={160} scale={1.1} opacity={isNight ? 0.5 : 1} />
          </g>
          {/* Layer 2 — medium, mid height */}
          <g style={{ animation: 'cloud-drift 115s linear infinite', animationDelay: '-28s' }}>
            <PixelCloud x={-60} y={80} scale={0.75} opacity={isNight ? 0.4 : 0.92} />
          </g>
          {/* Layer 3 — large offset, high */}
          <g style={{ animation: 'cloud-drift 145s linear infinite', animationDelay: '-62s' }}>
            <PixelCloud x={-60} y={38} scale={0.9} opacity={isNight ? 0.5 : 0.95} />
          </g>
          {/* Layer 4 — small, very high, fast */}
          <g style={{ animation: 'cloud-drift 70s linear infinite', animationDelay: '-15s' }}>
            <PixelCloud x={-60} y={22} scale={0.5} opacity={isNight ? 0.3 : 0.75} />
          </g>
          {/* Layer 5 — medium, mid-low, opposite starting position */}
          <g style={{ animation: 'cloud-drift 130s linear infinite', animationDelay: '-50s' }}>
            <PixelCloud x={600} y={120} scale={0.65} opacity={isNight ? 0.35 : 0.85} />
          </g>
        </g>

        {/* Pale sun — larger halo, lower on horizon */}
        <circle cx={1240} cy={300} r={220} fill="url(#sun-glow)" />
        <PixelSun x={1240} y={300} r={46} isNight={isNight} />

        {/* ── BACKGROUND: shoreline ranges. Left = purple snowcaps,
            right = green pine slope. Bases are cut off by the water band. ── */}
        <PixelMountains y={446} w={VB_W} isNight={isNight} />

        {/* ── MIDGROUND: wide horizontal water band spanning the scene ── */}
        <PixelLake x={0} y={430} w={VB_W} h={200} isNight={isNight} sunX={1240} />

        {/* Grassy far-shore bank the treeline stands on — drawn AFTER the lake
            so it covers the water's upper edge, giving the trees solid ground. */}
        <PixelFarShore y={430} w={VB_W} isNight={isNight} />

        {/* Boats float ON the water — drawn AFTER the far shore so masts/sails
            sit in front of the distant bank instead of being clipped by it.
            Includes the Thousand Sunny cruising left → right. */}
        <PixelBoats y={430} w={VB_W} h={200} isNight={isNight} />

        {/* Rocks now rendered inside PixelLake with ripple reactions */}

        {/* ── FOREGROUND: grass strip spanning full width, overlapping the
            water behind it. The village sits on this. ── */}
        <PixelGround y={600} w={VB_W} h={300} isNight={isNight} />

        {/* Palms standing along the SHORELINE (y≈640-665), BEHIND the house row —
            drawn before the houses so each trunk base is occluded by the hut in
            front of it, giving a layered "village by the water" depth. */}
        <PixelPalm x={235}  y={650} scale={0.85} variant="l" hasCoconuts />   {/* behind report */}
        <PixelPalm x={600}  y={658} scale={0.8}  variant="r" />               {/* gap learn↔left stair */}
        <PixelPalm x={1295} y={646} scale={0.9}  variant="r" hasCoconuts />   {/* gap my-logs↔options */}
        {/* Background trees on the banks — pine relocated out of the Options hut
            (was x=1370, poking through its roof) to the clear gap left of My Logs. */}
        <PixelTree x={120}  y={638} scale={0.78} isNight={isNight} variant="oak" />
        <PixelTree x={1035} y={652} scale={0.78} isNight={isNight} variant="pine" />
        <PixelBush x={470}  y={702} scale={0.9} />
        <PixelBush x={1150} y={708} scale={1.0} />
        </>)}

        {/* Watchtower (placed before front-row houses, behind front palms) */}
        <g onMouseEnter={() => setHover('watchtower')}>
          <PixelWatchtower
            {...L.watchtower}
            onClick={() => onOpen('watchtower')}
            hoverLabel="watchtower"
          />
        </g>

        {/* Front staircase — a single compact flight descending straight toward the
            viewer from the watchtower deck (y≈438) to the path (y≈628). Narrow at
            the top, a touch wider at the base for perspective, with a wooden
            handrail (posts + top + mid rail) down each side. Drawn AFTER the tower
            so it reads in front of the stilts. */}
        {(() => {
          const cx = 800, topY = 438, botY = 628;
          const n = 9;
          const topHalfW = 50, botHalfW = 86;
          const lerp = (a, b, t) => a + (b - a) * t;
          const steps = Array.from({ length: n }, (_, i) => ({
            i,
            yTop: lerp(topY, botY, i / n),
            yBot: lerp(topY, botY, (i + 1) / n),
            hwTop: lerp(topHalfW, botHalfW, i / n),
            hwBot: lerp(topHalfW, botHalfW, (i + 1) / n),
          }));
          return (
            <g>
              {/* ground shadow */}
              <ellipse cx={cx} cy={botY + 5} rx={botHalfW + 10} ry={9} fill="rgba(0,0,0,0.18)" />
              {/* side stringers (behind the treads) */}
              <polygon points={`${cx - topHalfW},${topY} ${cx - topHalfW - 7},${topY} ${cx - botHalfW - 9},${botY} ${cx - botHalfW},${botY}`} fill="var(--wood-darkest)" />
              <polygon points={`${cx + topHalfW},${topY} ${cx + topHalfW + 7},${topY} ${cx + botHalfW + 9},${botY} ${cx + botHalfW},${botY}`} fill="var(--wood-darkest)" />
              {/* treads, back-to-front so nearer steps overlap farther ones */}
              {steps.map(({ i, yTop, yBot, hwTop, hwBot }) => (
                <g key={i}>
                  {/* riser face (trapezoid) */}
                  <polygon points={`${cx - hwTop},${yTop} ${cx + hwTop},${yTop} ${cx + hwBot},${yBot} ${cx - hwBot},${yBot}`} fill="var(--wood-mid)" />
                  {/* tread top highlight */}
                  <rect x={cx - hwBot} y={yBot - 3} width={hwBot * 2} height={3} fill="var(--wood-light)" opacity="0.5" />
                  {/* shadow line under tread */}
                  <rect x={cx - hwBot} y={yBot} width={hwBot * 2} height={2} fill="var(--wood-darkest)" opacity="0.35" />
                </g>
              ))}
              {/* Handrails — posts + top rail + mid rail down each side */}
              {[-1, 1].map((side) => {
                const x1 = cx + side * topHalfW, y1 = topY;
                const x2 = cx + side * botHalfW, y2 = botY;
                const railH = 26;
                const posts = [0, 0.34, 0.67, 1].map((t) => ({ x: lerp(x1, x2, t), y: lerp(y1, y2, t) }));
                return (
                  <g key={side}>
                    {posts.map((p, j) => (
                      <rect key={j} x={p.x - 2} y={p.y - railH} width={4} height={railH + 2} fill="var(--wood-dark)" />
                    ))}
                    {/* top rail */}
                    <line x1={x1} y1={y1 - railH} x2={x2} y2={y2 - railH} stroke="var(--wood-dark)" strokeWidth="4.5" strokeLinecap="round" />
                    <line x1={x1} y1={y1 - railH - 1} x2={x2} y2={y2 - railH - 1} stroke="var(--wood-light)" strokeWidth="1.2" opacity="0.45" />
                    {/* mid rail */}
                    <line x1={x1} y1={y1 - railH * 0.42} x2={x2} y2={y2 - railH * 0.42} stroke="var(--wood-dark)" strokeWidth="2.5" opacity="0.8" />
                  </g>
                );
              })}
            </g>
          );
        })()}

        {/* Front houses — each uses its own unique component */}
        {L.houses.map(h => {
          const HOUSE_MAP = {
            report:   PixelReportHouse,
            learn:    PixelLearnHut,
            reports:  PixelLogsHouse,
            settings: PixelSettingsHouse,
          };
          const HouseComp = HOUSE_MAP[h.id] || PixelHouse;
          return (
            <g key={h.id} onMouseEnter={() => setHover(h.id)}>
              <HouseComp
                x={h.x}
                y={h.y}
                w={h.w}
                idle={isNight}
                onClick={() => onOpen(h.id)}
                hoverLabel={h.id}
              />
            </g>
          );
        })}

        {!SCENE_BG && (<>
        {/* Foreground banana plants — y=740 so leaves (stemH≈81px) clear the grass line at y=620 */}
        <PixelBanana x={20}   y={740} scale={0.9} />
        <PixelBanana x={VB_W - 30} y={740} scale={0.85} />

        {/* Front-row big palms — y=760 so crown (trunkH≈220px) sits visibly above grass line.
            Left palm framed at the very edge so it no longer stands in front of the Report house. */}
        <PixelPalm x={1500} y={760} scale={1.1} variant="r" hasCoconuts />
        <PixelPalm x={-30}  y={760} scale={1.0} variant="l" />

        {/* Dark foreground foliage framing the bottom corners (depth vignette) */}
        <PixelBush x={120} y={880} scale={1.6} />
        <PixelBush x={250} y={898} scale={1.3} />
        <PixelBush x={VB_W - 120} y={884} scale={1.7} />
        <PixelBush x={VB_W - 250} y={900} scale={1.3} />
        </>)}

        {/* ── Path lamp-posts (symmetric top-lantern; light glows from the bulb) ── */}
        {[
          { x: 690, y: 648 }, { x: 910, y: 648 },   // flank stair base
          { x: 632, y: 738 }, { x: 968, y: 738 },   // mid path
          { x: 560, y: 826 }, { x: 1040, y: 826 },  // near viewer
        ].map(({ x, y }, i) => (
          <g key={`lamp-${i}`} transform={`translate(${x},${y})`}>
            {/* warm light pool cast on the ground (night only) */}
            {isNight && <ellipse cx={0} cy={2} rx={26} ry={7} fill="#ffcc55" opacity="0.16" />}
            {/* base */}
            <rect x={-6} y={-4} width={12} height={5} fill="var(--wood-darkest)" />
            <rect x={-4} y={-7} width={8} height={4} fill="var(--wood-dark)" />
            {/* post */}
            <rect x={-2.5} y={-72} width={5} height={66} fill="var(--wood-dark)" />
            <rect x={-2.5} y={-72} width={2} height={66} fill="var(--wood-darkest)" />
            {/* lantern housing (centred on post — symmetric) */}
            <rect x={-9} y={-74} width={18} height={4} fill="var(--wood-darkest)" />   {/* base plate */}
            {/* radial glow centred on the bulb */}
            {isNight && <circle cx={0} cy={-84} r={20} fill="#ffcc55" opacity="0.22" className="lamp-glow" />}
            {/* glass + bulb */}
            <rect x={-7} y={-94} width={14} height={20}
              fill={isNight ? '#3a2e10' : '#2a2418'} />
            <rect x={-5} y={-92} width={10} height={16}
              fill={isNight ? '#ffd866' : '#9a8a55'} opacity={isNight ? 1 : 0.45} />
            {isNight && <circle cx={0} cy={-84} r={4} fill="#fff6cc" />}
            {/* corner frame bars */}
            <rect x={-7} y={-94} width={2} height={20} fill="var(--wood-darkest)" />
            <rect x={5} y={-94} width={2} height={20} fill="var(--wood-darkest)" />
            <rect x={-0.75} y={-94} width={1.5} height={20} fill="var(--wood-darkest)" opacity="0.6" />
            {/* peaked cap */}
            <polygon points="-9,-94 9,-94 5,-101 -5,-101" fill="var(--wood-darkest)" />
            <rect x={-1} y={-104} width={2} height={4} fill="var(--wood-darkest)" />
          </g>
        ))}

        {/* ── Watchtower torch — beacon brazier crowning the roof; flickers in place ── */}
        {(() => {
          // Tower finial top ≈ scene (800, 112). Scale the beacon up so it reads.
          const tx = 800, ty = 104;
          return (
            <g transform={`translate(${tx},${ty}) scale(1.5)`}>
              {/* metal brazier cup */}
              <polygon points="-5,8 5,8 4,15 -4,15" fill="var(--metal)" />
              <polygon points="-5,8 5,8 4,11 -4,11" fill="var(--metal-shine)" opacity="0.7" />
              <rect x={-5} y={7} width={10} height={2} fill="var(--wood-darkest)" />
              {/* glow halo behind flame (night only, pulsing) */}
              {isNight && <circle cx={0} cy={2} r={20} fill="#ff8a1e" opacity="0.16" className="torch-glow" />}
              {/* flame: outer + inner core, anchored at the cup, flickers in place */}
              <g className={isNight ? 'torch-flame' : 'torch-flame torch-dim'}>
                <path d="M0,-14 C5,-6 5,0 0,7 C-5,0 -5,-6 0,-14 Z" fill="#ff7a18" />
                <path d="M0,-9 C3,-3 3,1 0,6 C-3,1 -3,-3 0,-9 Z" fill="#ffc23d" className="torch-core" />
                <path d="M0,-4 C1.4,-1 1.4,2 0,5 C-1.4,2 -1.4,-1 0,-4 Z" fill="#fff6cc" />
              </g>
            </g>
          );
        })()}

        {/* Billboard (foreground, front of all houses) */}
        <g onMouseEnter={() => setHover('billboard')}>
          <PixelBillboard
            {...L.billboard}
            onClick={() => onOpen('billboard')}
            hoverLabel="billboard"
            scams={BILLBOARD_PREVIEW}
          />
        </g>
      </svg>

      <div className="scene-banner">
        KampongWatch
        <small>WATCH · WARN · PROTECT THE VILLAGE</small>
      </div>

      {/* Hover label DOM overlay */}
      {labelInfo && (
        <HoverLabel
          x={labelInfo.left}
          y={labelInfo.top}
          title={labelInfo.text}
          description={labelInfo.desc}
          visible={true}
        />
      )}

      <VillageGuide
        onOpen={onOpen}
        open={guideOpen}
        setOpen={setGuideOpen}
        onReplayTour={onReplayTour}
      />
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────
   VillageGuide — the landing-page tour + workflow + backend doc
   ──────────────────────────────────────────────────────────────────*/
function VillageGuide({ onOpen, open, setOpen, onReplayTour }) {
  const [tab, setTab] = useState('tour');

  if (!open) {
    return (
      <button className="guide-fab" onClick={() => setOpen(true)}>
        <span className="gfb-icon">?</span>
        VILLAGE GUIDE
      </button>
    );
  }

  return (
    <div className="village-guide">
      <div className="vg-head">
        <span className="vg-head-title">VILLAGE GUIDE</span>
        <button className="vg-collapse" onClick={() => setOpen(false)} aria-label="Hide guide">—</button>
      </div>
      <div className="vg-sub">A 60-second tour of the prototype</div>

      <div className="vg-tabs">
        <button className={`vg-tab ${tab === 'tour' ? 'active' : ''}`}     onClick={() => setTab('tour')}>1 · TOUR</button>
        <button className={`vg-tab ${tab === 'workflow' ? 'active' : ''}`} onClick={() => setTab('workflow')}>2 · WORKFLOW</button>
        <button className={`vg-tab ${tab === 'backend' ? 'active' : ''}`}  onClick={() => setTab('backend')}>3 · BEHIND THE SCENES</button>
      </div>

      <div className="vg-body">
        {tab === 'tour' && (
          <div className="vg-list">
            <button className="vg-replay" onClick={onReplayTour}>
              ▶ TAKE THE INTERACTIVE TOUR
            </button>
            <div className="vg-row">
              <span className="vg-dot" style={{ background: 'var(--accent-red)' }} />
              <div>
                <b>THE WATCHTOWER</b> &nbsp;<i>(centre, on the hill)</i><br />
                Paste a URL, screenshot or SMS — the watchman returns a verdict in &lt;1s.
                <button className="vg-go" onClick={() => onOpen('watchtower')}>Open ›</button>
              </div>
            </div>
            <div className="vg-row">
              <span className="vg-dot" style={{ background: 'var(--roof-mid)' }} />
              <div>
                <b>COMMUNITY BOARD</b> &nbsp;<i>(big sign, foreground)</i><br />
                Trending scams + recently flagged. Tap <b>APPROVE AS SCAM</b> on any row to add your vote.
                <button className="vg-go" onClick={() => onOpen('billboard')}>Open ›</button>
              </div>
            </div>
            <div className="vg-row">
              <span className="vg-dot" style={{ background: '#9b3a2c' }} />
              <div><b>REPORT, LEARN, MY LOGS, SETTINGS</b> &nbsp;<i>(the four houses)</i><br />
                Submit sightings, read up on scam types, see your check history, and tune notifications / language.
              </div>
            </div>
            <div className="vg-row">
              <span className="vg-dot" style={{ background: 'var(--wood-mid)' }} />
              <div><b>TWEAKS PANEL</b> &nbsp;<i>(bottom-right toggle)</i><br />
                Switch day/night, village layout, billboard style, and watchtower verdict style.
              </div>
            </div>
          </div>
        )}

        {tab === 'workflow' && (
          <ol className="vg-steps">
            <li><b>You receive a sus link</b> — WhatsApp from "DBS", parcel SMS, or a Telegram airdrop.</li>
            <li><b>Open THE WATCHTOWER</b> and paste it. Screenshot and message tabs work too.</li>
            <li><b>Read the verdict</b> — risk factors, village consensus bar, and a trust rating.</li>
            <li><b>If it's a scam</b>, head to the <b>COMMUNITY BOARD</b> and tap <b>APPROVE AS SCAM</b> on the row. Your vote nudges it up the leaderboard.</li>
            <li><b>Brand-new sighting?</b> Open the <b>REPORT</b> house to submit it — the watchman reviews and adds it to the board.</li>
            <li><b>Earn karma</b>, get notified when a link you checked sees a spike, and protect the kampong.</li>
          </ol>
        )}

        {tab === 'backend' && (
          <div className="vg-back">
            <div className="vg-back-row">
              <span className="vg-pill">WATCHTOWER</span>
              <p>Runs the input through <b>~50 scam fingerprints</b> (look-alike domains, free TLDs, urgency phrasing, shortener wrappers, bank/gov impersonation). Screenshots run through OCR first to extract the URL.</p>
            </div>
            <div className="vg-back-row">
              <span className="vg-pill">COMMUNITY BOARD</span>
              <p>Reads from the <code>scam_reports</code> table — leaderboards are aggregated live. <b>APPROVE AS SCAM</b> hits <code>POST /api/flag</code>, which increments the red counter and re-ranks the board.</p>
            </div>
            <div className="vg-back-row">
              <span className="vg-pill">PATTERN SET</span>
              <p>Updates weekly from <b>ScamShield</b>, <b>IRAS</b> and the police anti-scam feed. New community-confirmed scams promote into the fingerprint set after N flags from high-karma users.</p>
            </div>
            <div className="vg-back-row">
              <span className="vg-pill">NOTIFY</span>
              <p>Push via FCM when a link you've checked gets a new spike, or when something trending in your kampong matches an earlier report.</p>
            </div>
            <div className="vg-back-row">
              <span className="vg-pill">KARMA</span>
              <p>Reputation score earned by accurate reports & verified flags — high karma flags carry more weight in consensus.</p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/* ──────────────────────────────────────────────────────────────────
   App
   ──────────────────────────────────────────────────────────────────*/

const STUB_COPY = {
  report:   { title: "REPORT A SCAM",       blurb: "Saw something fishy? Drop a sighting here — the village watchman will review and add it to the board." },
  learn:    { title: "THE LEARNING HUT",    blurb: "Short reads on spotting phishing, fake bank logins, parcel-fee tricks, and crypto-airdrop drainers." },
  reports:  { title: "MY VERIFIED LOGS",    blurb: "Every link you've checked, every scam you've reported, and the karma points you've earned protecting your neighbours." },
  settings: { title: "ACCOUNT & SETTINGS",  blurb: "Notification preferences, language (EN / 中文 / BM / Tamil), and which kampongs you watch." },
};

function App() {
  const [t, setTweak] = useTweaks(TWEAK_DEFAULTS);
  const { t: tr } = useT();
  const [openPage, setOpenPage] = useState(null);
  const stageRef = useRef(null);

  // The village gate — auth must happen before the kampong loads.
  const [loggedIn, setLoggedIn] = useState(hasLogin());

  // First-launch tour: closed by default; auto-open if user hasn't seen it.
  const firstTime = !hasSeenTour();
  const [tourOpen, setTourOpen] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);

  useEffect(() => {
    if (loggedIn && firstTime) {
      const id = setTimeout(() => setTourOpen(true), 700);
      return () => clearTimeout(id);
    }
  }, [loggedIn, firstTime]);

  useEffect(() => {
    if (!loggedIn) return;
    const h = (e) => {
      if (e.key === 'Escape' && !tourOpen) setOpenPage(null);
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [loggedIn, tourOpen]);

  if (!loggedIn) {
    return <LoginGate onEnter={() => setLoggedIn(true)} />;
  }

  const closeTour = (markSeen) => {
    setTourOpen(false);
    if (markSeen) markTourSeen();
  };

  const replayTour = () => {
    setGuideOpen(false);
    setTourOpen(true);
  };

  const isNight = t.time === 'night';

  return (
    <div className={isNight ? 'theme-night' : 'theme-day'}>
      <KampongScene
        onOpen={setOpenPage}
        isNight={isNight}
        layout={t.layout}
        stageRef={stageRef}
        guideOpen={guideOpen}
        setGuideOpen={setGuideOpen}
        onReplayTour={replayTour}
      />

      <KampongTour
        open={tourOpen}
        stageRef={stageRef}
        layout={LAYOUTS[t.layout] || LAYOUTS.linear}
        onClose={closeTour}
      />

      {openPage === 'watchtower' && (
        <WatchtowerPage onClose={() => setOpenPage(null)} verdictStyle={t.verdictStyle} />
      )}
      {openPage === 'billboard' && (
        <BoardPage onClose={() => setOpenPage(null)} vintage={t.billboardStyle === 'vintage'} />
      )}
      {openPage === 'report'   && <ReportPage  onClose={() => setOpenPage(null)} />}
      {openPage === 'learn'    && <LearnPage   onClose={() => setOpenPage(null)} />}
      {openPage === 'reports'  && <MyLogsPage  onClose={() => setOpenPage(null)} />}
      {openPage === 'settings' && <OptionsPage onClose={() => setOpenPage(null)} onOpen={setOpenPage} />}
      {openPage === 'profile'  && <ProfilePage onClose={() => setOpenPage(null)} onOpen={setOpenPage} />}

      {/* Permanent day/night toggle — bottom-right, always visible */}
      <button
        className={`daynight-toggle ${isNight ? 'is-night' : 'is-day'}`}
        onClick={() => setTweak('time', isNight ? 'day' : 'night')}
        aria-label={isNight ? 'Switch to day' : 'Switch to night'}
      >
        <span className="dnt-sun">☀️</span>
        <span className="dnt-moon">🌙</span>
      </button>

      {/* Mobile-only quick-access dock. On small/portrait screens the village
          SVG is sliced and the side buildings (Report, Options) crop off-screen
          and can't be tapped — this keeps every destination reachable.
          Hidden on desktop via CSS (display:none until @media max-width:768px). */}
      <nav className="mobile-dock" aria-label="Village quick access">
        {MOBILE_DOCK_ITEMS.map(({ key, icon }) => {
          const label = tr(`dock.${key}`);
          return (
            <button
              key={key}
              className={`md-item ${openPage === key ? 'active' : ''}`}
              onClick={() => setOpenPage(key)}
              aria-label={label}
              aria-current={openPage === key ? 'page' : undefined}
            >
              <span className="md-icon" aria-hidden="true">{icon}</span>
              <span className="md-label">{label}</span>
            </button>
          );
        })}
      </nav>

      <TweaksPanel title="Tweaks">
        <TweakSection label="Scene" />
        <TweakRadio
          label="Time of day"
          value={t.time}
          options={['day', 'night']}
          onChange={(v) => setTweak('time', v)}
        />
        <TweakRadio
          label="Village layout"
          value={t.layout}
          options={['linear', 'clustered']}
          onChange={(v) => setTweak('layout', v)}
        />

        <TweakSection label="Community Board" />
        <TweakRadio
          label="Billboard style"
          value={t.billboardStyle}
          options={['rustic', 'vintage']}
          onChange={(v) => setTweak('billboardStyle', v)}
        />
        <TweakButton onClick={() => setOpenPage('billboard')}>
          Open Community Board
        </TweakButton>

        <TweakSection label="Watchtower" />
        <TweakRadio
          label="Verdict style"
          value={t.verdictStyle}
          options={['card', 'score', 'stamp']}
          onChange={(v) => setTweak('verdictStyle', v)}
        />
        <TweakButton onClick={() => setOpenPage('watchtower')}>
          Open Watchtower
        </TweakButton>
      </TweaksPanel>
    </div>
  );
}

export default App;
