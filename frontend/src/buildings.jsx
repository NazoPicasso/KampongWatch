// buildings.jsx
import React from 'react';
// Pixel-art SVG building components for the kampong scene.
// All components return SVG fragments — use within an outer <svg>.

/* ──────────────────────────────────────────────────────────────────
   PixelReportHouse — narrow, tall townhouse with steep roof.
   Has a wall-mounted bulletin board and a red letterbox post.
   ──────────────────────────────────────────────────────────────────*/
function PixelReportHouse({ x, y, w = 180, scale = 1, idle = false, onClick, hoverLabel }) {
  const W = w * scale;
  const H = W * 1.32;
  const stiltH = H * 0.17;
  const bodyH  = H * 0.34;
  const roofH  = H - stiltH - bodyH;   // very tall roof

  const pad       = Math.round(W * 0.1);
  const wallLeft  = pad * 1.2;
  const wallRight = W - pad * 1.2;
  const wallW     = wallRight - wallLeft;
  const bodyTop   = roofH;
  const bodyBot   = roofH + bodyH;
  const peakX     = W / 2;
  const peakY     = 0;
  const eaveY     = roofH * 0.88;       // steep eave
  const eaveOver  = pad * 0.45;

  const doorW = wallW * 0.28;
  const doorH = bodyH * 0.70;
  const doorX = peakX - doorW / 2;
  const doorY = bodyBot - doorH;

  const winW = wallW * 0.18;
  const winH = bodyH * 0.28;
  const winY = bodyTop + bodyH * 0.18;

  const stiltY = bodyBot;
  const stiltW = pad * 0.6;
  const stilts = [wallLeft + pad * 0.2, wallRight - pad * 0.2 - stiltW];
  const shadowY = stiltY + stiltH + 2;

  return (
    <g transform={`translate(${x},${y})`} className={onClick ? 'hotspot' : ''} onClick={onClick} data-comment-anchor={hoverLabel}>
      <rect x={-10} y={-15} width={W + 20} height={H + stiltH + 30} fill="transparent" />
      <g className="hotspot-inner">
        {/* Shadow */}
        <ellipse cx={W/2} cy={shadowY} rx={W*0.36} ry={pad*0.38} fill="rgba(0,0,0,0.25)" />

        {/* Stilts */}
        {stilts.map((sx, i) => (
          <g key={i}>
            <rect x={sx} y={stiltY} width={stiltW} height={stiltH*0.85} fill="var(--wood-dark)" />
            <rect x={sx} y={stiltY} width={stiltW*0.35} height={stiltH*0.85} fill="var(--wood-darkest)" />
            <rect x={sx-2} y={stiltY+stiltH*0.85} width={stiltW+4} height={stiltH*0.15} fill="var(--stone)" />
          </g>
        ))}

        {/* Floor */}
        <rect x={wallLeft-pad*0.3} y={bodyBot} width={wallW+pad*0.6} height={pad*0.45} fill="var(--wood-darkest)" />
        <rect x={wallLeft-pad*0.3} y={bodyBot-pad*0.15} width={wallW+pad*0.6} height={pad*0.18} fill="var(--wood-mid)" />

        {/* Walls */}
        <rect x={wallLeft} y={bodyTop} width={wallW} height={bodyH} fill="var(--wood-light)" />
        <rect x={wallRight-pad*0.55} y={bodyTop} width={pad*0.55} height={bodyH} fill="var(--wood-mid)" />
        {[0.33, 0.66].map((p,i) => (
          <rect key={i} x={wallLeft} y={bodyTop+bodyH*p} width={wallW} height={1.5} fill="var(--wood-dark)" opacity="0.5" />
        ))}

        {/* Door — arched top style: rect + round-top */}
        <rect x={doorX-4} y={doorY-4} width={doorW+8} height={doorH+4} fill="var(--wood-darkest)" />
        <rect x={doorX} y={doorY} width={doorW} height={doorH} fill="#9b3a2c" />
        {/* arch cap */}
        <rect x={doorX} y={doorY} width={doorW} height={doorW*0.4} fill="#7a2d22" />
        {/* door plank */}
        <rect x={doorX+doorW/2-0.75} y={doorY+doorW*0.4} width={1.5} height={doorH-doorW*0.4} fill="var(--wood-darkest)" opacity="0.5" />
        <rect x={doorX+doorW-5} y={doorY+doorH/2-1} width={3} height={3} fill="var(--metal-shine)" />
        <rect x={doorX-3} y={doorY+doorH} width={doorW+6} height={4} fill="var(--wood-mid)" />
        <rect x={doorX-6} y={doorY+doorH+4} width={doorW+12} height={4} fill="var(--wood-dark)" />

        {/* Windows — narrow and tall */}
        {[wallLeft+wallW*0.06, wallRight-wallW*0.06-winW].map((wx, i) => (
          <g key={i}>
            <rect x={wx-2} y={winY-2} width={winW+4} height={winH+4} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY} width={winW} height={winH} fill={idle ? "var(--window-glow)" : "var(--window)"} />
            <rect x={wx+winW/2-0.5} y={winY} width={1.5} height={winH} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY+winH/2-0.5} width={winW} height={1.5} fill="var(--wood-darkest)" />
          </g>
        ))}

        {/* STEEP ROOF */}
        <polygon points={`${wallLeft-eaveOver},${eaveY} ${peakX},${peakY} ${wallRight+eaveOver},${eaveY}`} fill="var(--roof-mid)" />
        <polygon points={`${wallLeft-eaveOver},${eaveY} ${wallRight+eaveOver},${eaveY} ${wallRight+eaveOver*0.5},${bodyTop} ${wallLeft-eaveOver*0.5},${bodyTop}`} fill="var(--roof-dark)" />
        <polygon points={`${wallLeft-eaveOver+4},${eaveY-3} ${peakX-5},${peakY+8} ${peakX-9},${peakY+18} ${wallLeft-eaveOver+7},${eaveY}`} fill="var(--roof-light)" />
        {/* Tall finial */}
        <rect x={peakX-2} y={peakY-10} width={4} height={14} fill="var(--roof-dark)" />
        <rect x={peakX-5} y={peakY-5} width={10} height={3} fill="var(--roof-dark)" />

        {/* COMMUNITY NOTICE BOARD — free-standing on posts planted in the
            ground beside the house (was previously floating off the wall). */}
        {(() => {
          const nbX = wallRight + pad * 0.7;
          const nbW = pad * 2.4;
          const panelTop = bodyBot - bodyH * 0.35;
          const panelH = pad * 1.9;
          const groundY = stiltY + stiltH;
          const postTop = panelTop + panelH * 0.5;
          return (
            <g>
              {/* posts planted in the ground */}
              <rect x={nbX + 3} y={postTop} width={pad * 0.26} height={groundY - postTop} fill="var(--wood-dark)" />
              <rect x={nbX + nbW - 3 - pad * 0.26} y={postTop} width={pad * 0.26} height={groundY - postTop} fill="var(--wood-dark)" />
              <ellipse cx={nbX + nbW / 2} cy={groundY} rx={nbW * 0.45} ry={pad * 0.18} fill="rgba(0,0,0,0.2)" />
              {/* board panel */}
              <rect x={nbX} y={panelTop} width={nbW} height={panelH} fill="var(--wood-mid)" />
              <rect x={nbX + 2} y={panelTop + 2} width={nbW - 4} height={panelH - 4} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="1.5" />
              {[0.24, 0.44, 0.64, 0.82].map((p, i) => (
                <rect key={i} x={nbX + 5} y={panelTop + panelH * p} width={nbW - 12} height={2} fill="var(--wood-mid)" opacity="0.7" />
              ))}
              <circle cx={nbX + nbW * 0.5} cy={panelTop + panelH * 0.13} r={3} fill="#9b3a2c" />
            </g>
          );
        })()}

        {/* LETTERBOX POST — left of building, planted on the ground (was floating
            at floor level; now the post reaches groundY = bodyBot + stiltH) */}
        <ellipse cx={wallLeft-pad*1.9+pad*0.175} cy={bodyBot+stiltH} rx={pad*0.55} ry={pad*0.16} fill="rgba(0,0,0,0.2)" />
        <rect x={wallLeft-pad*1.9} y={bodyBot-stiltH*1.6} width={pad*0.35} height={stiltH*2.6} fill="var(--wood-dark)" />
        <rect x={wallLeft-pad*1.9} y={bodyBot-stiltH*1.6} width={pad*0.12} height={stiltH*2.6} fill="var(--wood-darkest)" />
        <rect x={wallLeft-pad*2.1} y={bodyBot+stiltH-pad*0.12} width={pad*0.75} height={pad*0.18} fill="var(--stone)" />
        <rect x={wallLeft-pad*2.5} y={bodyBot-stiltH*1.6-pad*0.65} width={pad*1.3} height={pad*0.65} fill="var(--wood-mid)" />
        <rect x={wallLeft-pad*2.5} y={bodyBot-stiltH*1.6-pad*0.78} width={pad*1.3} height={pad*0.18} fill="#9b3a2c" />
        <rect x={wallLeft-pad*2.3} y={bodyBot-stiltH*1.6-pad*0.42} width={pad*0.9} height={pad*0.14} fill="var(--wood-darkest)" />

        {/* Hanging sign */}
        <rect x={peakX-5} y={eaveY+2} width={1.5} height={7} fill="var(--metal)" />
        <rect x={peakX+3.5} y={eaveY+2} width={1.5} height={7} fill="var(--metal)" />
        <rect x={peakX-28} y={eaveY+9} width={56} height={16} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="2" />
        <text x={peakX} y={eaveY+20} textAnchor="middle" fontFamily="'Press Start 2P',monospace" fontSize="7" fill="var(--roof-mid)" style={{letterSpacing:"0.04em"}}>REPORT</text>
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelLearnHut — wide, low pagoda-style hut.
   Double-eave roof with upturned corners and a hanging lantern.
   ──────────────────────────────────────────────────────────────────*/
function PixelLearnHut({ x, y, w = 220, scale = 1, idle = false, onClick, hoverLabel }) {
  const W = w * scale;
  const H = W * 0.92;
  const stiltH = H * 0.16;
  const bodyH  = H * 0.38;
  const roofH  = H - stiltH - bodyH;

  const pad       = Math.round(W * 0.07);
  const wallLeft  = pad;
  const wallRight = W - pad;
  const wallW     = wallRight - wallLeft;
  const bodyTop   = roofH;
  const bodyBot   = roofH + bodyH;
  const peakX     = W / 2;
  const peakY     = 0;
  const eaveY     = roofH * 0.62;
  const eaveOver  = pad * 1.4;          // wide overhanging pagoda eave

  const doorW = wallW * 0.22;
  const doorH = bodyH * 0.68;
  const doorX = peakX - doorW / 2;
  const doorY = bodyBot - doorH;

  const winW = wallW * 0.14;
  const winH = bodyH * 0.32;
  const winY = bodyTop + bodyH * 0.22;

  const stiltY = bodyBot;
  const stiltW = pad * 0.65;
  const stilts = [wallLeft+pad*0.3, peakX-stiltW/2, wallRight-pad*0.3-stiltW];
  const shadowY = stiltY + stiltH + 2;

  // Lower second eave strip
  const eave2Y = roofH * 0.88;
  const eave2Over = pad * 0.55;

  return (
    <g transform={`translate(${x},${y})`} className={onClick ? 'hotspot' : ''} onClick={onClick} data-comment-anchor={hoverLabel}>
      <rect x={-10} y={-15} width={W+20} height={H+stiltH+30} fill="transparent" />
      <g className="hotspot-inner">
        {/* Shadow */}
        <ellipse cx={W/2} cy={shadowY} rx={W*0.46} ry={pad*0.42} fill="rgba(0,0,0,0.25)" />

        {/* Stilts */}
        {stilts.map((sx, i) => (
          <g key={i}>
            <rect x={sx} y={stiltY} width={stiltW} height={stiltH*0.85} fill="var(--wood-dark)" />
            <rect x={sx} y={stiltY} width={stiltW*0.35} height={stiltH*0.85} fill="var(--wood-darkest)" />
            <rect x={sx-2} y={stiltY+stiltH*0.85} width={stiltW+4} height={stiltH*0.15} fill="var(--stone)" />
          </g>
        ))}

        {/* Floor */}
        <rect x={wallLeft-pad*0.3} y={bodyBot} width={wallW+pad*0.6} height={pad*0.4} fill="var(--wood-darkest)" />
        <rect x={wallLeft-pad*0.3} y={bodyBot-pad*0.14} width={wallW+pad*0.6} height={pad*0.16} fill="var(--wood-mid)" />

        {/* Walls */}
        <rect x={wallLeft} y={bodyTop} width={wallW} height={bodyH} fill="var(--wood-light)" />
        <rect x={wallRight-pad*0.5} y={bodyTop} width={pad*0.5} height={bodyH} fill="var(--wood-mid)" />
        {[0.4,0.75].map((p,i) => (
          <rect key={i} x={wallLeft} y={bodyTop+bodyH*p} width={wallW} height={1.5} fill="var(--wood-dark)" opacity="0.45" />
        ))}

        {/* Door */}
        <rect x={doorX-4} y={doorY-4} width={doorW+8} height={doorH+4} fill="var(--wood-darkest)" />
        <rect x={doorX} y={doorY} width={doorW} height={doorH} fill="#3d6e8a" />
        <rect x={doorX+doorW/3-0.5} y={doorY} width={1.5} height={doorH} fill="var(--wood-darkest)" opacity="0.5" />
        <rect x={doorX+(doorW*2)/3-0.5} y={doorY} width={1.5} height={doorH} fill="var(--wood-darkest)" opacity="0.5" />
        <rect x={doorX+doorW-5} y={doorY+doorH/2-1} width={3} height={3} fill="var(--metal-shine)" />
        <rect x={doorX-3} y={doorY+doorH} width={doorW+6} height={4} fill="var(--wood-mid)" />

        {/* Windows with BOOK ICON on right */}
        {[wallLeft+wallW*0.1, wallRight-wallW*0.1-winW].map((wx, i) => (
          <g key={i}>
            <rect x={wx-2} y={winY-2} width={winW+4} height={winH+4} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY} width={winW} height={winH} fill={idle ? "var(--window-glow)" : "var(--window)"} />
            <rect x={wx+winW/2-0.5} y={winY} width={1.5} height={winH} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY+winH/2-0.5} width={winW} height={1.5} fill="var(--wood-darkest)" />
          </g>
        ))}

        {/* Book stack on left wall below window */}
        {[0,1,2].map((i) => (
          <rect key={i} x={wallLeft+4} y={winY+winH+6+i*6} width={winW*1.1} height={5} fill={["#9b3a2c","#3d6e8a","var(--wood-mid)"][i]} stroke="var(--wood-darkest)" strokeWidth="1" />
        ))}

        {/* PAGODA ROOF — main upper triangle */}
        <polygon points={`${wallLeft-eaveOver},${eaveY} ${peakX},${peakY} ${wallRight+eaveOver},${eaveY}`} fill="var(--roof-mid)" />
        {/* Upper eave overhang strip */}
        <rect x={wallLeft-eaveOver} y={eaveY-2} width={wallW+eaveOver*2} height={6} fill="var(--roof-dark)" />
        {/* Upturned corner kicks on upper eave */}
        <polygon points={`${wallLeft-eaveOver-6},${eaveY+4} ${wallLeft-eaveOver},${eaveY-2} ${wallLeft-eaveOver+8},${eaveY+6}`} fill="var(--roof-mid)" />
        <polygon points={`${wallRight+eaveOver+6},${eaveY+4} ${wallRight+eaveOver},${eaveY-2} ${wallRight+eaveOver-8},${eaveY+6}`} fill="var(--roof-mid)" />

        {/* Gap fill — bridges the visible sky gap between upper and lower eave levels */}
        <polygon points={`${wallLeft-eaveOver},${eaveY} ${wallRight+eaveOver},${eaveY} ${wallRight+eave2Over},${eave2Y} ${wallLeft-eave2Over},${eave2Y}`} fill="var(--roof-mid)" />

        {/* SECOND LOWER EAVE */}
        <polygon points={`${wallLeft-eave2Over},${eave2Y} ${wallRight+eave2Over},${eave2Y} ${wallRight+eave2Over*0.5},${bodyTop} ${wallLeft-eave2Over*0.5},${bodyTop}`} fill="var(--roof-dark)" />
        <rect x={wallLeft-eave2Over} y={eave2Y-2} width={wallW+eave2Over*2} height={5} fill="var(--roof-mid)" opacity="0.85" />
        {/* Upturned corner kicks on lower eave */}
        <polygon points={`${wallLeft-eave2Over-5},${eave2Y+3} ${wallLeft-eave2Over},${eave2Y-2} ${wallLeft-eave2Over+7},${eave2Y+5}`} fill="var(--roof-light)" />
        <polygon points={`${wallRight+eave2Over+5},${eave2Y+3} ${wallRight+eave2Over},${eave2Y-2} ${wallRight+eave2Over-7},${eave2Y+5}`} fill="var(--roof-light)" />
        {/* Roof highlight */}
        <polygon points={`${wallLeft-eaveOver+4},${eaveY-3} ${peakX-6},${peakY+7} ${peakX-10},${peakY+16} ${wallLeft-eaveOver+7},${eaveY}`} fill="var(--roof-light)" />
        {/* Finial orb */}
        <rect x={peakX-1} y={peakY-7} width={2} height={8} fill="var(--roof-dark)" />
        <circle cx={peakX} cy={peakY-8} r={4} fill="var(--roof-mid)" />
        <circle cx={peakX-1} cy={peakY-9} r={1.5} fill="var(--roof-light)" />

        {/* PAPER LANTERN hanging from peak */}
        <rect x={peakX-0.75} y={eaveY+2} width={1.5} height={10} fill="var(--metal)" />
        {/* lantern body */}
        <ellipse cx={peakX} cy={eaveY+18} rx={7} ry={10} fill="#FFD56B" stroke="var(--wood-darkest)" strokeWidth="1.5" />
        {/* lantern ribs */}
        {[-5,0,5].map((dy,i) => (
          <line key={i} x1={peakX-7} y1={eaveY+18+dy} x2={peakX+7} y2={eaveY+18+dy} stroke="var(--wood-darkest)" strokeWidth="0.8" opacity="0.5" />
        ))}
        {/* lantern cap/base */}
        <rect x={peakX-4} y={eaveY+10} width={8} height={3} fill="var(--roof-mid)" />
        <rect x={peakX-4} y={eaveY+25} width={8} height={3} fill="var(--roof-mid)" />
        {/* glow */}
        {idle && <ellipse cx={peakX} cy={eaveY+18} rx={10} ry={14} fill="#FFD56B" opacity="0.25" />}

        {/* Hanging sign */}
        <rect x={peakX-5} y={eaveY+30} width={1.5} height={6} fill="var(--metal)" />
        <rect x={peakX+3.5} y={eaveY+30} width={1.5} height={6} fill="var(--metal)" />
        <rect x={peakX-28} y={eaveY+36} width={56} height={16} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="2" />
        <text x={peakX} y={eaveY+47} textAnchor="middle" fontFamily="'Press Start 2P',monospace" fontSize="7" fill="var(--roof-mid)" style={{letterSpacing:"0.04em"}}>LEARN</text>
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelLogsHouse — two-story with balcony and dormer window.
   ──────────────────────────────────────────────────────────────────*/
function PixelLogsHouse({ x, y, w = 200, scale = 1, idle = false, onClick, hoverLabel }) {
  const W = w * scale;
  const H = W * 1.45;
  const stiltH  = H * 0.14;
  const floor1H = H * 0.28;   // ground floor
  const floor2H = H * 0.22;   // upper floor (narrower)
  const roofH   = H - stiltH - floor1H - floor2H;

  const pad        = Math.round(W * 0.09);
  const wall1L     = pad;
  const wall1R     = W - pad;
  const wall1W     = wall1R - wall1L;
  // upper floor slightly narrower
  const wall2L     = pad * 1.5;
  const wall2R     = W - pad * 1.5;
  const wall2W     = wall2R - wall2L;

  const floor1Bot = roofH + floor2H + floor1H;
  const floor2Bot = roofH + floor2H;
  const floor2Top = roofH;
  const peakX     = W / 2;
  const peakY     = 0;
  const eaveY     = roofH * 0.80;
  const eaveOver  = pad * 0.75;

  const stiltY  = floor1Bot;
  const stiltW  = pad * 0.6;
  const stilts  = [wall1L+pad*0.2, peakX-stiltW/2, wall1R-pad*0.2-stiltW];
  const shadowY = stiltY + stiltH + 2;

  const doorW = wall1W * 0.24;
  const doorH = floor1H * 0.72;
  const doorX = peakX - doorW / 2;
  const doorY = floor1Bot - doorH;

  const win1W = wall1W * 0.15;
  const win1H = floor1H * 0.38;
  const win1Y = floor1Bot - floor1H + floor1H * 0.2;

  const win2W = wall2W * 0.24;
  const win2H = floor2H * 0.48;
  const win2Y = floor2Top + floor2H * 0.2;

  return (
    <g transform={`translate(${x},${y})`} className={onClick ? 'hotspot' : ''} onClick={onClick} data-comment-anchor={hoverLabel}>
      <rect x={-10} y={-15} width={W+20} height={H+stiltH+30} fill="transparent" />
      <g className="hotspot-inner">
        {/* Shadow */}
        <ellipse cx={W/2} cy={shadowY} rx={W*0.42} ry={pad*0.4} fill="rgba(0,0,0,0.25)" />

        {/* Stilts */}
        {stilts.map((sx, i) => (
          <g key={i}>
            <rect x={sx} y={stiltY} width={stiltW} height={stiltH*0.85} fill="var(--wood-dark)" />
            <rect x={sx} y={stiltY} width={stiltW*0.35} height={stiltH*0.85} fill="var(--wood-darkest)" />
            <rect x={sx-2} y={stiltY+stiltH*0.85} width={stiltW+4} height={stiltH*0.15} fill="var(--stone)" />
          </g>
        ))}

        {/* Floor 1 platform */}
        <rect x={wall1L-pad*0.3} y={floor1Bot} width={wall1W+pad*0.6} height={pad*0.42} fill="var(--wood-darkest)" />
        <rect x={wall1L-pad*0.3} y={floor1Bot-pad*0.14} width={wall1W+pad*0.6} height={pad*0.16} fill="var(--wood-mid)" />

        {/* GROUND FLOOR walls */}
        <rect x={wall1L} y={floor1Bot-floor1H} width={wall1W} height={floor1H} fill="var(--wood-light)" />
        <rect x={wall1R-pad*0.55} y={floor1Bot-floor1H} width={pad*0.55} height={floor1H} fill="var(--wood-mid)" />

        {/* Door */}
        <rect x={doorX-4} y={doorY-4} width={doorW+8} height={doorH+4} fill="var(--wood-darkest)" />
        <rect x={doorX} y={doorY} width={doorW} height={doorH} fill="#5a3a86" />
        <rect x={doorX+doorW/2-0.75} y={doorY} width={1.5} height={doorH} fill="var(--wood-darkest)" opacity="0.5" />
        <rect x={doorX+doorW-5} y={doorY+doorH/2-1} width={3} height={3} fill="var(--metal-shine)" />
        <rect x={doorX-3} y={doorY+doorH} width={doorW+6} height={4} fill="var(--wood-mid)" />

        {/* Ground floor windows */}
        {[wall1L+wall1W*0.06, wall1R-wall1W*0.06-win1W].map((wx, i) => (
          <g key={i}>
            <rect x={wx-2} y={win1Y-2} width={win1W+4} height={win1H+4} fill="var(--wood-darkest)" />
            <rect x={wx} y={win1Y} width={win1W} height={win1H} fill={idle ? "var(--window-glow)" : "var(--window)"} />
            <rect x={wx+win1W/2-0.5} y={win1Y} width={1.5} height={win1H} fill="var(--wood-darkest)" />
            <rect x={wx} y={win1Y+win1H/2-0.5} width={win1W} height={1.5} fill="var(--wood-darkest)" />
          </g>
        ))}

        {/* BALCONY — between floors */}
        <rect x={wall1L-pad*0.4} y={floor2Bot} width={wall1W+pad*0.8} height={pad*0.5} fill="var(--wood-darkest)" />
        {/* Balcony rail posts */}
        {[0, 0.2, 0.4, 0.6, 0.8, 1].map((p,i) => (
          <rect key={i} x={wall1L-pad*0.4+(wall1W+pad*0.8)*p-1} y={floor2Bot-pad*0.9} width={2.5} height={pad*0.95} fill="var(--wood-darkest)" />
        ))}
        <rect x={wall1L-pad*0.4} y={floor2Bot-pad*0.95} width={wall1W+pad*0.8} height={2} fill="var(--wood-mid)" />

        {/* UPPER FLOOR walls */}
        <rect x={wall2L} y={floor2Top} width={wall2W} height={floor2H} fill="var(--wood-light)" />
        <rect x={wall2R-pad*0.45} y={floor2Top} width={pad*0.45} height={floor2H} fill="var(--wood-mid)" />

        {/* Scroll icon above door (on upper floor wall) */}
        <rect x={peakX-win2W*0.9} y={floor2Top+floor2H*0.12} width={win2W*1.8} height={win2H*1.1} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="1.5" />
        {/* Scroll curl top */}
        <ellipse cx={peakX-win2W*0.9+3} cy={floor2Top+floor2H*0.12+3} rx={4} ry={4} fill="var(--paper-shade)" stroke="var(--wood-darkest)" strokeWidth="1" />
        <ellipse cx={peakX+win2W*0.9-3} cy={floor2Top+floor2H*0.12+3} rx={4} ry={4} fill="var(--paper-shade)" stroke="var(--wood-darkest)" strokeWidth="1" />
        {/* Lines on scroll */}
        {[0.35, 0.58, 0.80].map((p,i) => (
          <rect key={i} x={peakX-win2W*0.7} y={floor2Top+floor2H*(0.12+p*0.6)} width={win2W*1.4} height={1.5} fill="var(--wood-mid)" opacity="0.7" />
        ))}

        {/* Upper floor side windows */}
        {[wall2L+wall2W*0.04, wall2R-wall2W*0.04-win2W*0.5].map((wx, i) => (
          <g key={i}>
            <rect x={wx-2} y={win2Y-2} width={win2W*0.5+4} height={win2H+4} fill="var(--wood-darkest)" />
            <rect x={wx} y={win2Y} width={win2W*0.5} height={win2H} fill={idle ? "var(--window-glow)" : "var(--window)"} />
            <rect x={wx} y={win2Y+win2H/2-0.5} width={win2W*0.5} height={1.5} fill="var(--wood-darkest)" />
          </g>
        ))}

        {/* ROOF */}
        <polygon points={`${wall2L-eaveOver},${eaveY} ${peakX},${peakY} ${wall2R+eaveOver},${eaveY}`} fill="var(--roof-mid)" />
        <polygon points={`${wall2L-eaveOver},${eaveY} ${wall2R+eaveOver},${eaveY} ${wall2R+eaveOver*0.5},${floor2Top} ${wall2L-eaveOver*0.5},${floor2Top}`} fill="var(--roof-dark)" />
        <polygon points={`${wall2L-eaveOver+4},${eaveY-3} ${peakX-6},${peakY+8} ${peakX-10},${peakY+16} ${wall2L-eaveOver+8},${eaveY}`} fill="var(--roof-light)" />
        {/* DORMER WINDOW in roof */}
        {(() => {
          const dormW = wall2W * 0.3;
          const dormH = roofH * 0.32;
          const dormX = peakX - dormW / 2;
          const dormTop = eaveY * 0.42;
          return (
            <g>
              {/* dormer walls */}
              <rect x={dormX} y={dormTop} width={dormW} height={dormH} fill="var(--wood-mid)" />
              {/* dormer window */}
              <rect x={dormX+2} y={dormTop+3} width={dormW-4} height={dormH-6} fill={idle ? "var(--window-glow)" : "var(--window)"} />
              <rect x={dormX+dormW/2-0.75} y={dormTop+3} width={1.5} height={dormH-6} fill="var(--wood-darkest)" />
              {/* dormer mini roof */}
              <polygon points={`${dormX-4},${dormTop} ${peakX},${dormTop-8} ${dormX+dormW+4},${dormTop}`} fill="var(--roof-mid)" />
            </g>
          );
        })()}

        {/* Finial */}
        <rect x={peakX-2} y={peakY-7} width={4} height={9} fill="var(--roof-dark)" />
        <rect x={peakX-5} y={peakY-4} width={10} height={3} fill="var(--roof-dark)" />

        {/* Hanging sign */}
        <rect x={peakX-6} y={eaveY+2} width={1.5} height={7} fill="var(--metal)" />
        <rect x={peakX+4.5} y={eaveY+2} width={1.5} height={7} fill="var(--metal)" />
        <rect x={peakX-38} y={eaveY+9} width={76} height={16} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="2" />
        <text x={peakX} y={eaveY+20} textAnchor="middle" fontFamily="'Press Start 2P',monospace" fontSize="7" fill="var(--roof-mid)" style={{letterSpacing:"0.04em"}}>MY LOGS</text>
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelSettingsHouse — wide, low bungalow with gear icon + chimney.
   ──────────────────────────────────────────────────────────────────*/
function PixelSettingsHouse({ x, y, w = 240, scale = 1, idle = false, onClick, hoverLabel }) {
  const W = w * scale;
  const H = W * 0.80;
  const stiltH = H * 0.16;
  const bodyH  = H * 0.42;
  const roofH  = H - stiltH - bodyH;

  const pad       = Math.round(W * 0.07);
  const wallLeft  = pad * 0.7;
  const wallRight = W - pad * 0.7;
  const wallW     = wallRight - wallLeft;
  const bodyTop   = roofH;
  const bodyBot   = roofH + bodyH;
  const peakX     = W / 2;
  const peakY     = 0;
  const eaveY     = roofH * 0.70;       // low-pitch wide roof
  const eaveOver  = pad * 1.3;

  const stiltY  = bodyBot;
  const stiltW  = pad * 0.6;
  const stilts  = [wallLeft+pad*0.2, wallLeft+wallW*0.33, wallLeft+wallW*0.64, wallRight-pad*0.2-stiltW];
  const shadowY = stiltY + stiltH + 2;

  const doorW = wallW * 0.17;
  const doorH = bodyH * 0.68;
  const doorX = peakX - doorW / 2;
  const doorY = bodyBot - doorH;

  const winW = wallW * 0.12;
  const winH = bodyH * 0.32;
  const winY = bodyTop + bodyH * 0.2;

  // Chimney position (right side of roof)
  const chimneyX = wallRight - wallW * 0.18;
  const chimneyW = pad * 0.9;
  const chimneyTop = peakY - pad * 0.6;

  return (
    <g transform={`translate(${x},${y})`} className={onClick ? 'hotspot' : ''} onClick={onClick} data-comment-anchor={hoverLabel}>
      <rect x={-10} y={-15} width={W+20} height={H+stiltH+30} fill="transparent" />
      <g className="hotspot-inner">
        {/* Shadow */}
        <ellipse cx={W/2} cy={shadowY} rx={W*0.48} ry={pad*0.42} fill="rgba(0,0,0,0.25)" />

        {/* Stilts */}
        {stilts.map((sx, i) => (
          <g key={i}>
            <rect x={sx} y={stiltY} width={stiltW} height={stiltH*0.85} fill="var(--wood-dark)" />
            <rect x={sx} y={stiltY} width={stiltW*0.35} height={stiltH*0.85} fill="var(--wood-darkest)" />
            <rect x={sx-2} y={stiltY+stiltH*0.85} width={stiltW+4} height={stiltH*0.15} fill="var(--stone)" />
          </g>
        ))}
        {/* cross brace */}
        <polygon points={`${stilts[0]},${stiltY+stiltH*0.18} ${stilts[3]+stiltW},${stiltY+stiltH*0.65} ${stilts[3]+stiltW},${stiltY+stiltH*0.72} ${stilts[0]},${stiltY+stiltH*0.25}`} fill="var(--wood-dark)" />

        {/* Floor */}
        <rect x={wallLeft-pad*0.3} y={bodyBot} width={wallW+pad*0.6} height={pad*0.42} fill="var(--wood-darkest)" />
        <rect x={wallLeft-pad*0.3} y={bodyBot-pad*0.14} width={wallW+pad*0.6} height={pad*0.16} fill="var(--wood-mid)" />

        {/* Walls */}
        <rect x={wallLeft} y={bodyTop} width={wallW} height={bodyH} fill="var(--wood-light)" />
        <rect x={wallRight-pad*0.5} y={bodyTop} width={pad*0.5} height={bodyH} fill="var(--wood-mid)" />
        {[0.35, 0.65].map((p,i) => (
          <rect key={i} x={wallLeft} y={bodyTop+bodyH*p} width={wallW} height={1.5} fill="var(--wood-dark)" opacity="0.45" />
        ))}

        {/* Door */}
        <rect x={doorX-4} y={doorY-4} width={doorW+8} height={doorH+4} fill="var(--wood-darkest)" />
        <rect x={doorX} y={doorY} width={doorW} height={doorH} fill="#6b4f1f" />
        <rect x={doorX+doorW/2-0.75} y={doorY} width={1.5} height={doorH} fill="var(--wood-darkest)" opacity="0.5" />
        <rect x={doorX+doorW-5} y={doorY+doorH/2-1} width={3} height={3} fill="var(--metal-shine)" />
        <rect x={doorX-3} y={doorY+doorH} width={doorW+6} height={4} fill="var(--wood-mid)" />

        {/* THREE windows across */}
        {[wallLeft+wallW*0.07, peakX-winW/2, wallRight-wallW*0.07-winW].map((wx, i) => (
          <g key={i}>
            <rect x={wx-2} y={winY-2} width={winW+4} height={winH+4} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY} width={winW} height={winH} fill={idle ? "var(--window-glow)" : "var(--window)"} />
            <rect x={wx+winW/2-0.5} y={winY} width={1.5} height={winH} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY+winH/2-0.5} width={winW} height={1.5} fill="var(--wood-darkest)" />
            <rect x={wx-3} y={winY-2} width={3} height={winH+4} fill="var(--wood-mid)" />
            <rect x={wx+winW+1} y={winY-2} width={3} height={winH+4} fill="var(--wood-mid)" />
          </g>
        ))}

        {/* GEAR ICON above door — clean pixel-art gear using a clipped polygon star */}
        {(() => {
          const gx = peakX;
          const gy = bodyTop + bodyH * 0.12;
          const outerR = 11;
          const innerR = 7;
          const teeth  = 8;
          // Build a gear polygon: alternating outer/inner radius points
          const pts = [];
          for (let i = 0; i < teeth * 2; i++) {
            const angle = (i / (teeth * 2)) * Math.PI * 2 - Math.PI / 2;
            const r = i % 2 === 0 ? outerR : innerR;
            pts.push(`${gx + r * Math.cos(angle)},${gy + r * Math.sin(angle)}`);
          }
          return (
            <g>
              <polygon points={pts.join(' ')} fill="var(--metal)" />
              <polygon points={pts.join(' ')} fill="var(--metal-shine)" opacity="0.25" />
              {/* hub */}
              <circle cx={gx} cy={gy} r={4.5} fill="var(--wood-darkest)" />
              <circle cx={gx} cy={gy} r={2}   fill="var(--metal-shine)" />
            </g>
          );
        })()}

        {/* CHIMNEY — right side */}
        <rect x={chimneyX} y={chimneyTop} width={chimneyW} height={eaveY*0.6+6} fill="var(--stone)" />
        <rect x={chimneyX} y={chimneyTop} width={chimneyW*0.4} height={eaveY*0.6+6} fill="var(--stone-dark)" opacity="0.5" />
        <rect x={chimneyX-2} y={chimneyTop} width={chimneyW+4} height={4} fill="var(--stone-dark)" />
        {/* smoke puffs (day) */}
        {!idle && (
          <>
            <circle cx={chimneyX+chimneyW/2} cy={chimneyTop-5} r={4} fill="var(--cloud)" opacity="0.5" />
            <circle cx={chimneyX+chimneyW/2+3} cy={chimneyTop-11} r={3} fill="var(--cloud)" opacity="0.35" />
          </>
        )}

        {/* WIDE LOW-PITCH ROOF */}
        <polygon points={`${wallLeft-eaveOver},${eaveY} ${peakX},${peakY} ${wallRight+eaveOver},${eaveY}`} fill="var(--roof-mid)" />
        <polygon points={`${wallLeft-eaveOver},${eaveY} ${wallRight+eaveOver},${eaveY} ${wallRight+eaveOver*0.5},${bodyTop} ${wallLeft-eaveOver*0.5},${bodyTop}`} fill="var(--roof-dark)" />
        <polygon points={`${wallLeft-eaveOver+5},${eaveY-3} ${peakX-7},${peakY+6} ${peakX-12},${peakY+14} ${wallLeft-eaveOver+9},${eaveY}`} fill="var(--roof-light)" />
        {[0.35,0.7].map((p,i) => (
          <line key={i} x1={wallLeft-eaveOver*(1-p)} y1={eaveY*p} x2={wallRight+eaveOver*(1-p)} y2={eaveY*p} stroke="var(--roof-dark)" strokeWidth="1.5" opacity="0.55" />
        ))}
        {/* Finial */}
        <rect x={peakX-2} y={peakY-5} width={4} height={7} fill="var(--roof-dark)" />
        <rect x={peakX-5} y={peakY-2} width={10} height={3} fill="var(--roof-dark)" />

        {/* Hanging sign */}
        <rect x={peakX-5} y={eaveY+2} width={1.5} height={7} fill="var(--metal)" />
        <rect x={peakX+3.5} y={eaveY+2} width={1.5} height={7} fill="var(--metal)" />
        <rect x={peakX-36} y={eaveY+9} width={72} height={16} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="2" />
        <text x={peakX} y={eaveY+20} textAnchor="middle" fontFamily="'Press Start 2P',monospace" fontSize="7" fill="var(--roof-mid)" style={{letterSpacing:"0.04em"}}>OPTIONS</text>
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelHouse — generic kampong house on stilts (fallback).
   ──────────────────────────────────────────────────────────────────*/
function PixelHouse({ x, y, w = 220, scale = 1, accent, label, idle = false, onClick, hoverLabel }) {
  const W = w * scale;
  const H = W * 1.0;
  const stiltH = H * 0.18;
  const bodyH = H * 0.42;
  const roofH = H - stiltH - bodyH;

  const pad = Math.round(W * 0.08);
  const wallLeft  = pad;
  const wallRight = W - pad;
  const wallW = wallRight - wallLeft;
  const bodyTop = roofH;
  const bodyBot = roofH + bodyH;

  const eaveOver = pad * 0.8;
  const peakX = W / 2;
  const peakY = 0;
  const eaveY = roofH * 0.78;

  const doorW = wallW * 0.22;
  const doorH = bodyH * 0.72;
  const doorX = peakX - doorW / 2;
  const doorY = bodyBot - doorH;

  const winW = wallW * 0.13;
  const winH = bodyH * 0.32;
  const winY = bodyTop + bodyH * 0.25;

  const stiltY = bodyBot;
  const stiltW = pad * 0.7;
  const stilts = [wallLeft + pad * 0.3, peakX - stiltW / 2, wallRight - pad * 0.3 - stiltW];

  const planks = [];
  const plankCount = 5;
  for (let i = 1; i < plankCount; i++) planks.push(bodyTop + (bodyH / plankCount) * i);

  const shingles = [];
  for (let i = 1; i < 5; i++) shingles.push(roofH * (i / 5));

  const shadowY = stiltY + stiltH + 2;

  return (
    <g transform={`translate(${x},${y})`} className={onClick ? 'hotspot' : ''} onClick={onClick} data-comment-anchor={hoverLabel}>
      <rect x={-10} y={-15} width={W + 20} height={H + stiltH + 30} fill="transparent" />
      <g className="hotspot-inner">
        <ellipse cx={W / 2} cy={shadowY} rx={W * 0.42} ry={pad * 0.45} fill="rgba(0,0,0,0.25)" />
        {stilts.map((sx, i) => (
          <g key={i}>
            <rect x={sx} y={stiltY} width={stiltW} height={stiltH * 0.85} fill="var(--wood-dark)" />
            <rect x={sx} y={stiltY} width={stiltW * 0.35} height={stiltH * 0.85} fill="var(--wood-darkest)" />
            <rect x={sx - 2} y={stiltY + stiltH * 0.85} width={stiltW + 4} height={stiltH * 0.18} fill="var(--stone)" />
            <rect x={sx - 2} y={stiltY + stiltH * 0.99} width={stiltW + 4} height={2} fill="var(--stone-dark)" />
          </g>
        ))}
        <rect x={wallLeft - pad * 0.3} y={bodyBot} width={wallW + pad * 0.6} height={pad * 0.45} fill="var(--wood-darkest)" />
        <rect x={wallLeft - pad * 0.3} y={bodyBot - pad * 0.15} width={wallW + pad * 0.6} height={pad * 0.18} fill="var(--wood-mid)" />
        <rect x={wallLeft} y={bodyTop} width={wallW} height={bodyH} fill="var(--wood-light)" />
        <rect x={wallRight - pad * 0.6} y={bodyTop} width={pad * 0.6} height={bodyH} fill="var(--wood-mid)" />
        {planks.map((py, i) => (
          <rect key={i} x={wallLeft} y={py} width={wallW} height={1.5} fill="var(--wood-dark)" opacity="0.55" />
        ))}
        <rect x={doorX - 4} y={doorY - 4} width={doorW + 8} height={doorH + 4} fill="var(--wood-darkest)" />
        <rect x={doorX} y={doorY} width={doorW} height={doorH} fill={accent || "var(--door)"} />
        <rect x={doorX + doorW / 3 - 0.5} y={doorY} width={1.5} height={doorH} fill="var(--wood-darkest)" opacity="0.55" />
        <rect x={doorX + (doorW * 2) / 3 - 0.5} y={doorY} width={1.5} height={doorH} fill="var(--wood-darkest)" opacity="0.55" />
        <rect x={doorX + doorW - 6} y={doorY + doorH / 2 - 1} width={3} height={3} fill="var(--metal-shine)" />
        <rect x={doorX - 3} y={doorY + doorH} width={doorW + 6} height={4} fill="var(--wood-mid)" />
        <rect x={doorX - 6} y={doorY + doorH + 4} width={doorW + 12} height={4} fill="var(--wood-dark)" />
        {[wallLeft + wallW * 0.13, wallRight - wallW * 0.13 - winW].map((wx, i) => (
          <g key={i}>
            <rect x={wx - 2} y={winY - 2} width={winW + 4} height={winH + 4} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY} width={winW} height={winH} fill={idle ? "var(--window-glow)" : "var(--window)"} />
            <rect x={wx + winW / 2 - 0.5} y={winY} width={1.5} height={winH} fill="var(--wood-darkest)" />
            <rect x={wx} y={winY + winH / 2 - 0.5} width={winW} height={1.5} fill="var(--wood-darkest)" />
            <rect x={wx - 4} y={winY - 2} width={3} height={winH + 4} fill="var(--wood-mid)" />
            <rect x={wx + winW + 1} y={winY - 2} width={3} height={winH + 4} fill="var(--wood-mid)" />
          </g>
        ))}
        <polygon points={`${wallLeft - eaveOver},${eaveY} ${peakX},${peakY} ${wallRight + eaveOver},${eaveY}`} fill="var(--roof-mid)" />
        <polygon points={`${wallLeft - eaveOver},${eaveY} ${wallRight + eaveOver},${eaveY} ${wallRight + eaveOver * 0.6},${bodyTop} ${wallLeft - eaveOver * 0.6},${bodyTop}`} fill="var(--roof-dark)" />
        <polygon points={`${wallLeft - eaveOver + 6},${eaveY - 4} ${peakX - 8},${peakY + 8} ${peakX - 12},${peakY + 18} ${wallLeft - eaveOver + 10},${eaveY}`} fill="var(--roof-light)" />
        <rect x={peakX - 2} y={peakY - 8} width={4} height={10} fill="var(--roof-dark)" />
        <rect x={peakX - 6} y={peakY - 4} width={12} height={3} fill="var(--roof-dark)" />
        {label && (
          <g>
            <rect x={peakX - 18} y={eaveY + 2} width={1.5} height={8} fill="var(--metal)" />
            <rect x={peakX + 16.5} y={eaveY + 2} width={1.5} height={8} fill="var(--metal)" />
            <rect x={peakX - 28} y={eaveY + 10} width={56} height={16} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="2" />
            <text x={peakX} y={eaveY + 21} textAnchor="middle" fontFamily="'Press Start 2P', monospace" fontSize={W < 200 ? "6.5" : "7"} fill="var(--wood-darkest)" style={{ letterSpacing: "0.04em" }}>{label}</text>
          </g>
        )}
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelWatchtower — tall, prominent, with eye / spyglass sign
   ──────────────────────────────────────────────────────────────────*/
function PixelWatchtower({ x, y, w = 240, scale = 1, onClick, hoverLabel }) {
  const W = w * scale;
  const H = W * 2.0;
  const stiltH = H * 0.32;
  const bodyH = H * 0.34;
  const roofH = H * 0.20;
  const deckH = H * 0.14;

  const pad = Math.round(W * 0.10);
  const wallLeft = pad;
  const wallRight = W - pad;
  const wallW = wallRight - wallLeft;
  const peakX = W / 2;

  const deckTop = roofH;
  const bodyTop = deckTop + deckH;
  const bodyBot = bodyTop + bodyH;

  const shadowY = bodyBot + stiltH + 2;

  const eaveOver = pad * 0.6;
  const peakY = 0;
  const eaveY = roofH * 0.82;

  const winW = wallW * 0.4;
  const winH = bodyH * 0.45;
  const winX = peakX - winW / 2;
  const winY = bodyTop + bodyH * 0.18;

  const stiltY = bodyBot;

  return (
    <g transform={`translate(${x},${y})`} className="hotspot" onClick={onClick} data-comment-anchor={hoverLabel}>
      <rect x={-10} y={-35} width={W + 20} height={H + 50} fill="transparent" />
      <g className="hotspot-inner">
        <ellipse cx={W / 2} cy={shadowY} rx={W * 0.5} ry={pad * 0.4} fill="rgba(0,0,0,0.3)" />
        {[wallLeft + 4, wallLeft + wallW * 0.32, wallLeft + wallW * 0.62, wallRight - pad].map((sx, i) => (
          <g key={i}>
            <rect x={sx} y={stiltY} width={pad * 0.55} height={stiltH * 0.9} fill="var(--wood-dark)" />
            <rect x={sx} y={stiltY} width={pad * 0.2} height={stiltH * 0.9} fill="var(--wood-darkest)" />
            <rect x={sx - 1} y={stiltY + stiltH * 0.9} width={pad * 0.55 + 2} height={stiltH * 0.13} fill="var(--stone)" />
          </g>
        ))}
        <polygon points={`${wallLeft + 4},${stiltY + stiltH * 0.15} ${wallRight - pad + pad * 0.5},${stiltY + stiltH * 0.65} ${wallRight - pad + pad * 0.5},${stiltY + stiltH * 0.72} ${wallLeft + 4},${stiltY + stiltH * 0.22}`} fill="var(--wood-dark)" />
        <polygon points={`${wallRight - pad + pad * 0.5},${stiltY + stiltH * 0.15} ${wallLeft + 4},${stiltY + stiltH * 0.65} ${wallLeft + 4},${stiltY + stiltH * 0.72} ${wallRight - pad + pad * 0.5},${stiltY + stiltH * 0.22}`} fill="var(--wood-dark)" />
        <rect x={wallLeft - pad * 0.3} y={bodyBot} width={wallW + pad * 0.6} height={pad * 0.45} fill="var(--wood-darkest)" />
        <rect x={wallLeft - pad * 0.3} y={bodyBot - pad * 0.18} width={wallW + pad * 0.6} height={pad * 0.22} fill="var(--wood-mid)" />
        <rect x={wallLeft} y={bodyTop} width={wallW} height={bodyH} fill="var(--wood-light)" />
        <rect x={wallRight - pad * 0.7} y={bodyTop} width={pad * 0.7} height={bodyH} fill="var(--wood-mid)" />
        {[0.25, 0.5, 0.75].map((p, i) => (
          <rect key={i} x={wallLeft} y={bodyTop + bodyH * p} width={wallW} height={1.5} fill="var(--wood-dark)" opacity="0.55" />
        ))}
        <rect x={winX - 3} y={winY - 3} width={winW + 6} height={winH + 6} fill="var(--wood-darkest)" />
        <rect x={winX} y={winY} width={winW} height={winH} fill="var(--window)" />
        <rect x={winX + winW / 2 - 0.7} y={winY} width={1.5} height={winH} fill="var(--wood-darkest)" />
        <rect x={winX} y={winY + winH / 2 - 0.7} width={winW} height={1.5} fill="var(--wood-darkest)" />
        <circle cx={winX + winW / 2} cy={winY + winH * 0.55} r={winW * 0.18} fill="var(--window-glow)" opacity="0.85" />
        <circle cx={winX + winW / 2} cy={winY + winH * 0.55} r={winW * 0.08} fill="var(--wood-darkest)" />
        {/* Front door at the floor — where the staircase lands */}
        {(() => {
          const dW = wallW * 0.26, dH = bodyH * 0.34;
          const dX = peakX - dW / 2, dY = bodyBot - dH;
          return (
            <g>
              {/* frame */}
              <rect x={dX - 3} y={dY - 3} width={dW + 6} height={dH + 3} fill="var(--wood-darkest)" />
              {/* door slab */}
              <rect x={dX} y={dY} width={dW} height={dH} fill="var(--roof-mid)" />
              {/* arched top */}
              <rect x={dX} y={dY} width={dW} height={dW * 0.45} fill="var(--roof-dark)" />
              {/* vertical plank seams */}
              {[0.33, 0.66].map((p, i) => (
                <rect key={i} x={dX + dW * p} y={dY + 2} width={1.5} height={dH - 2} fill="var(--wood-darkest)" opacity="0.5" />
              ))}
              {/* handle */}
              <circle cx={dX + dW * 0.8} cy={dY + dH * 0.55} r={2} fill="var(--metal-shine)" />
              {/* threshold */}
              <rect x={dX - 4} y={dY + dH} width={dW + 8} height={3} fill="var(--wood-dark)" />
            </g>
          );
        })()}
        <rect x={wallLeft - pad * 0.5} y={deckTop} width={wallW + pad} height={deckH} fill="var(--wood-mid)" />
        <rect x={wallLeft - pad * 0.5} y={deckTop} width={wallW + pad} height={deckH * 0.35} fill="var(--wood-darkest)" />
        {[0, 0.2, 0.4, 0.6, 0.8, 1].map((p, i) => (
          <rect key={i} x={wallLeft - pad * 0.5 + (wallW + pad) * p - 1} y={deckTop + deckH * 0.35} width={2.5} height={deckH * 0.65} fill="var(--wood-darkest)" />
        ))}
        <rect x={wallLeft - pad * 0.6} y={deckTop + deckH} width={wallW + pad * 1.2} height={pad * 0.35} fill="var(--wood-darkest)" />
        <polygon points={`${wallLeft - eaveOver - pad * 0.3},${eaveY} ${peakX},${peakY} ${wallRight + eaveOver + pad * 0.3},${eaveY}`} fill="var(--roof-mid)" />
        <polygon points={`${wallLeft - eaveOver - pad * 0.3},${eaveY} ${wallRight + eaveOver + pad * 0.3},${eaveY} ${wallRight + eaveOver * 0.4},${deckTop} ${wallLeft - eaveOver * 0.4},${deckTop}`} fill="var(--roof-dark)" />
        <polygon points={`${wallLeft - eaveOver - pad * 0.3 + 4},${eaveY - 3} ${peakX - 8},${peakY + 8} ${peakX - 14},${peakY + 18} ${wallLeft - eaveOver + 10},${eaveY}`} fill="var(--roof-light)" />
        <rect x={peakX - 1} y={peakY - 28} width={2} height={32} fill="var(--wood-darkest)" />
        <polygon points={`${peakX + 1},${peakY - 26} ${peakX + 18},${peakY - 22} ${peakX + 1},${peakY - 18}`} fill="var(--accent-red)" />
        <g>
          <rect x={peakX - 6} y={eaveY + 2} width={1.5} height={8} fill="var(--metal)" />
          <rect x={peakX + 4.5} y={eaveY + 2} width={1.5} height={8} fill="var(--metal)" />
          <rect x={peakX - 50} y={eaveY + 10} width={100} height={20} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="2.5" />
          <rect x={peakX - 47} y={eaveY + 13} width={94} height={14} fill="none" stroke="var(--wood-darkest)" strokeWidth="0.7" opacity="0.45" />
          <text x={peakX} y={eaveY + 24} textAnchor="middle" fontFamily="'Press Start 2P', monospace" fontSize="9" fill="var(--roof-mid)" style={{ letterSpacing: "0.06em" }}>WATCHTOWER</text>
        </g>
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelBillboard — community board
   ──────────────────────────────────────────────────────────────────*/
function PixelBillboard({ x, y, w = 380, scale = 1, onClick, hoverLabel, scams = [] }) {
  const W = w * scale;
  const H = W * 0.82;
  const postW = W * 0.05;
  const postLeft = postW * 0.6;
  const postRight = W - postW * 1.6;
  const topRailY = H * 0.13;
  const botRailY = H * 0.92;
  const railH = postW * 0.85;
  const signW = W * 0.78;
  const signH = H * 0.6;
  const signX = (W - signW) / 2;
  const signY = topRailY + railH * 1.6;

  return (
    <g transform={`translate(${x},${y})`} className="hotspot" onClick={onClick} data-comment-anchor={hoverLabel}>
      <rect x={-postW} y={-postW * 1.5} width={W + postW * 2} height={H + postW * 3} fill="transparent" />
      <g className="hotspot-inner">
        <ellipse cx={W / 2} cy={H + 6} rx={W * 0.42} ry={postW * 0.45} fill="rgba(0,0,0,0.3)" />
        <polygon points={`${postLeft},${0} ${postLeft + postW},${0} ${postLeft + postW},${H} ${postLeft},${H}`} fill="var(--wood-mid)" />
        <polygon points={`${postLeft},${0} ${postLeft + postW * 0.6},${-postW * 0.6} ${postLeft + postW},${0}`} fill="var(--wood-dark)" />
        <rect x={postLeft} y={0} width={postW * 0.35} height={H} fill="var(--wood-dark)" />
        <polygon points={`${postRight},${0} ${postRight + postW},${0} ${postRight + postW},${H} ${postRight},${H}`} fill="var(--wood-mid)" />
        <polygon points={`${postRight},${0} ${postRight + postW * 0.4},${-postW * 0.6} ${postRight + postW},${0}`} fill="var(--wood-dark)" />
        <rect x={postRight + postW * 0.65} y={0} width={postW * 0.35} height={H} fill="var(--wood-darkest)" opacity="0.35" />
        <rect x={postLeft - postW * 0.5} y={topRailY} width={postRight - postLeft + postW * 2} height={railH} fill="var(--wood-mid)" />
        <rect x={postLeft - postW * 0.5} y={topRailY} width={postRight - postLeft + postW * 2} height={railH * 0.25} fill="var(--wood-light)" />
        <rect x={postLeft - postW * 0.5} y={topRailY + railH * 0.75} width={postRight - postLeft + postW * 2} height={railH * 0.25} fill="var(--wood-dark)" />
        <circle cx={postLeft + postW * 1.4} cy={topRailY + railH / 2} r={1.5} fill="var(--metal)" />
        <circle cx={postRight - postW * 0.4} cy={topRailY + railH / 2} r={1.5} fill="var(--metal)" />
        <rect x={postLeft - postW * 0.5} y={botRailY} width={postRight - postLeft + postW * 2} height={railH * 0.7} fill="var(--wood-mid)" />
        <rect x={postLeft - postW * 0.5} y={botRailY + railH * 0.4} width={postRight - postLeft + postW * 2} height={railH * 0.3} fill="var(--wood-dark)" />
        <rect x={signX + signW * 0.18 - 1} y={topRailY + railH} width={2} height={signY - topRailY - railH} fill="var(--metal)" />
        <rect x={signX + signW * 0.82 - 1} y={topRailY + railH} width={2} height={signY - topRailY - railH} fill="var(--metal)" />
        <rect x={signX + signW * 0.18 - 3} y={signY - 2} width={6} height={4} fill="var(--metal-shine)" />
        <rect x={signX + signW * 0.82 - 3} y={signY - 2} width={6} height={4} fill="var(--metal-shine)" />
        {(() => {
          const zigStep = signW / 22;
          let pts = "";
          for (let i = 0; i <= 22; i++) { const px = signX + i * zigStep; const py = signY + (i % 2 === 0 ? 0 : -4); pts += `${px},${py} `; }
          pts += `${signX + signW},${signY + signH} `;
          for (let i = 22; i >= 0; i--) { const px = signX + i * zigStep; const py = signY + signH + (i % 2 === 0 ? 0 : 4); pts += `${px},${py} `; }
          pts += `${signX},${signY + signH}`;
          return <polygon points={pts} fill="var(--roof-light)" />;
        })()}
        {[0.18, 0.36, 0.54, 0.72].map((p, i) => (
          <rect key={i} x={signX} y={signY + signH * p} width={signW} height={1.5} fill="var(--roof-dark)" opacity="0.65" />
        ))}
        <rect x={signX} y={signY} width={signW} height={2} fill="var(--paper-shade)" opacity="0.5" />
        <rect x={signX + signW * 0.06} y={signY + signH * 0.08} width={signW * 0.88} height={signH * 0.18} fill="var(--paper)" stroke="var(--wood-darkest)" strokeWidth="2" />
        <text x={signX + signW / 2} y={signY + signH * 0.205} textAnchor="middle" fontFamily="'Press Start 2P', monospace" fontSize={Math.max(7, W * 0.024)} fill="var(--roof-mid)" style={{ letterSpacing: "0.08em" }}>COMMUNITY BOARD</text>
        {scams.slice(0, 3).map((s, i) => {
          const rowY = signY + signH * (0.32 + i * 0.18);
          const rowH = signH * 0.13;
          const total = s.red + s.green;
          const redFrac = total ? s.red / total : 0.5;
          return (
            <g key={i}>
              <rect x={signX + signW * 0.08} y={rowY} width={signW * 0.84} height={rowH} fill="var(--paper)" opacity="0.92" stroke="var(--wood-darkest)" strokeWidth="1" />
              <text x={signX + signW * 0.11} y={rowY + rowH * 0.7} fontFamily="'Press Start 2P', monospace" fontSize={Math.max(4.8, W * 0.014)} fill="var(--wood-darkest)" style={{ letterSpacing: "0.02em" }}>{s.label || s.name}</text>
              <rect x={signX + signW * 0.56} y={rowY + rowH * 0.25} width={signW * 0.32} height={rowH * 0.5} fill="var(--paper-shade)" />
              <rect x={signX + signW * 0.56} y={rowY + rowH * 0.25} width={signW * 0.32 * redFrac} height={rowH * 0.5} fill="#c8473e" />
              <rect x={signX + signW * 0.56 + signW * 0.32 * redFrac} y={rowY + rowH * 0.25} width={signW * 0.32 * (1 - redFrac)} height={rowH * 0.5} fill="#4a8a3a" />
              <rect x={signX + signW * 0.56} y={rowY + rowH * 0.25} width={signW * 0.32} height={rowH * 0.5} fill="none" stroke="var(--wood-darkest)" strokeWidth="1" />
            </g>
          );
        })}
        <text x={signX + signW / 2} y={signY + signH * 0.97} textAnchor="middle" fontFamily="'Press Start 2P', monospace" fontSize={Math.max(5, W * 0.016)} fill="var(--wood-darkest)" opacity="0.65">▸ click to read more ◂</text>
      </g>
    </g>
  );
}

export { PixelHouse, PixelReportHouse, PixelLearnHut, PixelLogsHouse, PixelSettingsHouse, PixelWatchtower, PixelBillboard };
