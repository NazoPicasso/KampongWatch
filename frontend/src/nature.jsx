// nature.jsx
import React from 'react';
// Pixel-art SVG components for the kampong scenery backdrop.
//
// Design goal (per DESIGN_SYSTEM.md): a warm, living 16-bit RPG village with
// atmospheric depth — hazy distant ranges, a mid-ground lake, layered foliage,
// a winding path. Everything stays flat-fill, crispEdges, hard-shadow pixel art.

/* ──────────────────────────────────────────────────────────────────
   Small shared helpers
   ──────────────────────────────────────────────────────────────────*/

// Pick a colour by theme (SVG fills can't read CSS vars for new tones).
function npick(isNight, day, night) { return isNight ? night : day; }

// A blocky "pixel circle" canopy/cloud puff — rows of rects snapped to a grid.
// Returns an array of <rect> elements. Lighter `hi` on the upper-left,
// darker `lo` on the lower-right gives a hand-shaded read.
function pixelBlob(cx, cy, r, fill, hi, lo, unit = 6, keyPrefix = "b") {
  const out = [];
  let k = 0;
  for (let yy = -r; yy < r; yy += unit) {
    const yMid = yy + unit / 2;
    const halfW = Math.sqrt(Math.max(0, r * r - yMid * yMid));
    const wSnap = Math.max(unit, Math.round((halfW * 2) / unit) * unit);
    const x = cx - wSnap / 2;
    const y = cy + yy;
    out.push(<rect key={`${keyPrefix}${k++}`} x={x} y={y} width={wSnap} height={unit} fill={fill} />);
    // upper-left highlight sliver
    if (hi && yy < 0) {
      out.push(<rect key={`${keyPrefix}${k++}`} x={x} y={y} width={Math.max(unit, wSnap * 0.34)} height={unit} fill={hi} />);
    }
    // lower-right shadow sliver
    if (lo && yy >= 0) {
      out.push(<rect key={`${keyPrefix}${k++}`} x={x + wSnap - Math.max(unit, wSnap * 0.3)} y={y} width={Math.max(unit, wSnap * 0.3)} height={unit} fill={lo} />);
    }
  }
  return out;
}

// Build a jagged ridge polygon (mountain silhouette).
function ridgePoints(baseY, heights, stepX, bottomY, startX = -40) {
  let pts = [`${startX},${bottomY}`, `${startX},${baseY}`];
  let cx = startX;
  const peaks = [];
  for (let i = 0; i < heights.length; i++) {
    cx += stepX / 2;
    const px = cx, py = baseY - heights[i];
    pts.push(`${px},${py}`);
    peaks.push({ px, py, h: heights[i] });
    cx += stepX / 2;
    pts.push(`${cx},${baseY}`);
  }
  pts.push(`${cx},${bottomY}`);
  return { points: pts.join(" "), peaks, endX: cx };
}

/* ──────────────────────────────────────────────────────────────────
   PixelCloud — billowy multi-tone pixel cumulus
   ──────────────────────────────────────────────────────────────────*/
function PixelCloud({ x, y, scale = 1, opacity = 1 }) {
  const u = 8 * scale;
  // Puff centres (in units): cx, cy, r — overlapping blobs make a fluffy mass.
  const puffs = [
    [5, 5, 3.4], [9, 4, 4.0], [13.5, 5, 3.2], [3, 6.5, 2.4], [16, 6.2, 2.4], [11, 6.5, 3.0],
  ];
  return (
    <g transform={`translate(${x},${y})`} opacity={opacity}>
      {/* soft under-shadow */}
      {puffs.map((p, i) => (
        <g key={`sh${i}`}>{pixelBlob(p[0] * u, (p[1] + 0.6) * u, p[2] * u, "var(--cloud-shade)", null, null, u, `cs${i}`)}</g>
      ))}
      {/* body + rim highlight */}
      {puffs.map((p, i) => (
        <g key={`bd${i}`}>{pixelBlob(p[0] * u, p[1] * u, p[2] * u, "var(--cloud)", null, "var(--cloud-shade)", u, `cb${i}`)}</g>
      ))}
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelMountains — background shoreline ranges.
   Left: distant purple peaks with snow caps. Right: a large sloping green
   mountain dotted with pine trees. Both bases extend below `y` so the
   water band (drawn afterwards) cuts them off — they read as *behind* the
   water. `y` is the waterline the peaks rise out of.
   ──────────────────────────────────────────────────────────────────*/
function PixelMountains({ y, w, isNight = false }) {
  // ── Cool blue-grey alpine palette (matches the reference) ──
  const hazeFar   = npick(isNight, "#56678a", "#27324b");   // distant back range
  const hazeNear  = npick(isNight, "#4a5a7c", "#212c44");   // second back range
  const rockBody  = npick(isNight, "#46566f", "#33415a");   // hero peak face
  const rockLight = npick(isNight, "#5b6d88", "#41506c");   // sunlit (right) face
  const rockDark  = npick(isNight, "#37445a", "#222d42");   // shaded (left) face
  const snow      = npick(isNight, "#eef2fb", "#cfd6ea");   // snow cap
  const snowShade = npick(isNight, "#c6cfe2", "#aab2cd");   // snow gully shadow

  const pineDeep  = npick(isNight, "#143524", "#0c2417");   // back-row pines (darkest)
  const pineBack  = npick(isNight, "#1d4a2c", "#123420");
  const pineMid   = npick(isNight, "#296035", "#173e25");   // front-row pines
  const pineLight = npick(isNight, "#367a42", "#1f4c2d");   // sunlit pine sliver

  const bottomY = y + 160;            // extends below the waterline so water hides the feet

  // ── Distant haze ranges (snowcapped silhouettes for atmospheric depth) ──
  const farH  = [110, 170, 90, 200, 130, 180, 100, 160, 120, 150];
  const far   = ridgePoints(0, farH, 120, bottomY, -60);
  const nearH = [70, 140, 96, 120, 90, 150, 110, 130];
  const near  = ridgePoints(20, nearH, 150, bottomY, -60);

  // ── Hero peaks: a clustered massif with one tall central summit ──
  // Each: centre x, summit height (px above baseline), half-width.
  const peaks = [
    { cx: w * 0.13, top: 120, hw: 150 },
    { cx: w * 0.29, top: 196, hw: 180 },
    { cx: w * 0.50, top: 320, hw: 250 },   // big central summit
    { cx: w * 0.71, top: 214, hw: 190 },
    { cx: w * 0.88, top: 150, hw: 160 },
  ];

  // Snow cap with a jagged lower edge + finger gullies running down the face.
  const snowCap = (cx, top, hw, height, key) => {
    const capH = height * 0.40;
    const wAt  = hw * (capH / height);
    const segs = 7;
    const pts  = [`${cx},${-top}`, `${cx - wAt},${-top + capH}`];
    for (let i = 1; i < segs; i++) {
      const fx    = cx - wAt + (2 * wAt) * (i / segs);
      const notch = i % 2 === 0 ? capH * 0.22 : 0;   // zig back up into the snow
      pts.push(`${fx},${-top + capH - notch}`);
    }
    pts.push(`${cx + wAt},${-top + capH}`);
    return <polygon key={key} points={pts.join(" ")} fill={snow} />;
  };

  // ── Dense pine treeline hugging the foot of the range (the key detail) ──
  const pineTree = (cx, base, hgt, wdt, c1, c2, key) => (
    <g key={key}>
      {[0, 1, 2].map(t => {
        const ty = base - t * (hgt * 0.30);
        const tw = wdt * (1 - t * 0.24);
        const th = hgt * 0.46;
        return (
          <g key={t}>
            <polygon points={`${cx - tw / 2},${ty} ${cx + tw / 2},${ty} ${cx},${ty - th}`} fill={c1} />
            <polygon points={`${cx - tw / 2},${ty} ${cx - tw / 8},${ty} ${cx},${ty - th}`} fill={c2} />
          </g>
        );
      })}
    </g>
  );

  const forest = [];
  const rows = [
    { base: -26, h: 44, w: 30, step: 23, c1: pineBack, c2: pineDeep, ri: 0 },
    { base: -12, h: 60, w: 40, step: 30, c1: pineMid,  c2: pineDeep, ri: 1 },
  ];
  rows.forEach(row => {
    for (let cx = -16; cx <= w + 24; cx += row.step) {
      const jx = ((cx * 13) % 19) - 9;        // deterministic x jitter
      const jh = (cx * 7) % 16;               // height jitter
      forest.push(pineTree(cx + jx, row.base, row.h + jh, row.w, row.c1, row.c2, `pf${row.ri}_${cx}`));
    }
  });

  return (
    <g transform={`translate(0,${y})`}>
      {/* distant haze ranges */}
      <polygon points={far.points} fill={hazeFar} />
      {far.peaks.filter(p => p.h > 150).map((p, i) => (
        <polygon key={`fs${i}`} points={`${p.px},${p.py} ${p.px - 13},${p.py + 22} ${p.px - 5},${p.py + 17} ${p.px},${p.py + 24} ${p.px + 5},${p.py + 17} ${p.px + 13},${p.py + 22}`} fill={snowShade} opacity="0.8" />
      ))}
      <polygon points={near.points} fill={hazeNear} />

      {/* hero massif — drawn back-to-front so the tall summit sits cleanly in front */}
      {[...peaks].sort((a, b) => a.top - b.top).map((p, i) => {
        const k = `pk${i}`;
        return (
          <g key={k}>
            {/* full body */}
            <polygon points={`${p.cx - p.hw},0 ${p.cx},${-p.top} ${p.cx + p.hw},0`} fill={rockBody} />
            {/* shaded left face */}
            <polygon points={`${p.cx - p.hw},0 ${p.cx},${-p.top} ${p.cx},0`} fill={rockDark} />
            {/* sunlit right sliver */}
            <polygon points={`${p.cx},${-p.top} ${p.cx + p.hw * 0.45},0 ${p.cx},0`} fill={rockLight} opacity="0.6" />
            {/* snow cap */}
            {snowCap(p.cx, p.top, p.hw, p.top, `${k}sc`)}
            {/* two snow gullies streaking down the face */}
            <polygon points={`${p.cx - 6},${-p.top + p.top * 0.34} ${p.cx + 4},${-p.top + p.top * 0.34} ${p.cx - 2},${-p.top + p.top * 0.66}`} fill={snow} opacity="0.7" />
            <polygon points={`${p.cx - p.hw * 0.34},${-p.top + p.top * 0.5} ${p.cx - p.hw * 0.34 + 9},${-p.top + p.top * 0.5} ${p.cx - p.hw * 0.34 + 3},${-p.top + p.top * 0.74}`} fill={snowShade} opacity="0.6" />
          </g>
        );
      })}

      {/* ── Curved treeline hill — organic rolling top instead of a flat rect ── */}
      {(() => {
        // Build a polygon whose top edge rolls like a gentle terrain ridge.
        // Sample across the full width at small steps and apply two sine waves
        // of different frequency for a natural, non-repeating silhouette.
        const step = 18;
        const pts = [];
        for (let x = 0; x <= w; x += step) {
          const hill =
            Math.sin(x * 0.011) * 14 +   // slow broad swell
            Math.sin(x * 0.034 + 1.2) * 7 + // mid frequency
            Math.sin(x * 0.07  + 2.6) * 4;  // fine texture
          pts.push(`${x},${-28 + hill}`);
        }
        // close: bottom-right → bottom-left, well below the waterline
        pts.push(`${w},160`, `0,160`);
        return <polygon key="treehill" points={pts.join(' ')} fill={pineDeep} />;
      })()}
      {/* dense pine forest band */}
      {forest}
      {/* faint sunlit rim along the top of the front treeline */}
      <rect x={0} y={-54} width={w} height={3} fill={pineLight} opacity="0.3" />
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelFarShore — a grassy bank the background treeline stands on.
   MUST be drawn AFTER PixelLake so it paints on top of the water's upper
   edge, leaving a clean strip of land between the tree trunks and the lake.
   `y` is the waterline (same y passed to PixelLake); the band sits just
   above it.
   ──────────────────────────────────────────────────────────────────*/
function PixelFarShore({ y, w, isNight = false }) {
  const grass   = npick(isNight, "#4f9a39", "#1e4a20");   // bright grass bank (tree feet land here)
  const grassLo = npick(isNight, "#3f8030", "#163818");   // tonal depth band
  const soil    = npick(isNight, "#7a5026", "#3e2a12");   // sandy/brown shore edge
  const soilLo  = npick(isNight, "#573818", "#2b1c0b");   // damp soil at the waterline
  const trunk   = npick(isNight, "#3a2614", "#22160a");   // pine trunk
  const trunkHi = npick(isNight, "#4a3320", "#2e1e10");   // lit side of trunk
  const pineA   = npick(isNight, "#296035", "#0e2e17");   // canopy tuft (matches forest)
  const pineB   = npick(isNight, "#1d4a2c", "#0a2210");   // shaded canopy half
  const top = y;                     // exactly at the old waterline

  // ── Each tree = a trunk on the bank + a green canopy tuft that rises UP
  //    across the waterline seam to merge with the clipped pine canopy from
  //    PixelMountains, so the leaves read as growing from the trunk. ──
  const trees = [];
  for (let cx = -16; cx <= w + 24; cx += 30) {
    const jx = ((cx * 13) % 19) - 9;
    const tx = cx + jx;
    const th = 14 + ((cx * 7) % 6);
    const tw = 26 + ((cx * 11) % 8);
    const apex = top - 22 - ((cx * 5) % 8);
    const baseY = top + 4;
    const shadowW = 10 + ((cx * 9) % 8);      // shadow ellipse width
    trees.push(
      <g key={`tk${cx}`}>
        {/* ground shadow — soft dark ellipse cast from trunk base */}
        <ellipse cx={tx} cy={top + th - 2} rx={shadowW} ry={3.5}
          fill="#000" opacity="0.18" />
        {/* trunk */}
        <rect x={tx - 3} y={top - 2} width={6} height={th} fill={trunk} />
        <rect x={tx - 3} y={top - 2} width={2} height={th} fill={trunkHi} />
        {/* canopy tuft bridging the seam */}
        <polygon points={`${tx - tw / 2},${baseY} ${tx + tw / 2},${baseY} ${tx},${apex}`} fill={pineA} />
        <polygon points={`${tx - tw / 2},${baseY} ${tx - tw / 8},${baseY} ${tx},${apex}`} fill={pineB} />
      </g>
    );
  }

  return (
    <g>
      {/* grassy bank the trees stand on */}
      <rect x={0} y={top} width={w} height={34} fill={grass} />
      {/* trees (trunk + canopy tuft) sit on the bank, behind the lower bands */}
      {trees}
      <rect x={0} y={top + 20} width={w} height={10} fill={grassLo} />
      <rect x={0} y={top + 28} width={w} height={6}  fill={soil} />
      <rect x={0} y={top + 33} width={w} height={3}  fill={soilLo} />
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelLake — wide horizontal water band spanning the whole scene.
   Three depth bands (darker far → lighter near), horizontal ripple
   streaks, and a vertical sun-reflection column under `sunX`.
   ──────────────────────────────────────────────────────────────────*/
function PixelLake({ x, y, w, h, isNight = false, sunX = null }) {
  const back   = npick(isNight, "#5fa9d6", "#143a5e");   // far water (top)
  const mid    = npick(isNight, "#7cc3e8", "#1b4a72");
  const front  = npick(isNight, "#a3d8f0", "#236089");   // near water (bottom)
  const streak = npick(isNight, "#ffffff", "#9fd6f0");

  const bands = [
    { yy: 0,        hh: h * 0.30, fill: back },
    { yy: h * 0.30, hh: h * 0.30, fill: mid },
    { yy: h * 0.60, hh: h * 0.42, fill: front },
  ];

  // Horizontal ripple streaks — deterministic broken dashes across the band.
  const rows = [];
  const nRows = 9;
  for (let i = 0; i < nRows; i++) {
    const ry = y + (i + 0.6) * (h / nRows);
    const seed = i * 53 + 11;
    const segs = 2 + (i % 2);
    for (let j = 0; j < segs; j++) {
      const sx = x + ((seed * (j + 1) * 37) % (w - 220));
      const sw = 70 + ((seed * (j + 2)) % 130);
      rows.push({ x: sx, y: ry, w: sw, op: 0.2 + (i % 3) * 0.12, key: `${i}_${j}` });
    }
  }

  // Sun reflection — narrowing bright column under the sun.
  const refl = [];
  if (sunX != null) {
    const reflRows = 8;
    for (let i = 0; i < reflRows; i++) {
      const ry = y + 8 + i * (h / reflRows);
      const rw = Math.max(14, 56 - i * 5);
      refl.push({ x: sunX - rw / 2 + (i % 2 ? 7 : -7), y: ry, w: rw, op: 0.7 - i * 0.07, key: i });
    }
  }

  // Rocks sitting in the water — pixel lumps at deterministic positions.
  const rockFill  = npick(isNight, "#6b7280", "#4a515e");
  const rockLight = npick(isNight, "#868d9a", "#5c6472");
  const rockData = [
    { rx: w * 0.08, ry: y + h * 0.42, rw: 22, rh: 10 },
    { rx: w * 0.13, ry: y + h * 0.50, rw: 14, rh:  7 },
    { rx: w * 0.72, ry: y + h * 0.36, rw: 18, rh:  9 },
    { rx: w * 0.78, ry: y + h * 0.48, rw: 12, rh:  6 },
    { rx: w * 0.85, ry: y + h * 0.40, rw: 16, rh:  8 },
  ];

  return (
    <g>
      {bands.map((b, i) => (
        <rect key={`b${i}`} x={x} y={y + b.yy} width={w} height={b.hh + 1} fill={b.fill} />
      ))}
      {rows.map(r => (
        <rect key={`s${r.key}`} x={r.x} y={r.y} width={r.w} height={3} fill={streak} opacity={r.op} />
      ))}
      {refl.map(r => (
        <rect key={`r${r.key}`} x={r.x} y={r.y} width={r.w} height={4} fill={streak} opacity={r.op} />
      ))}

      {/* Rocks — with pixel water-ring disturbance around each one */}
      {rockData.map((r, i) => (
        <g key={`rk${i}`}>
          {/* ripple ring around rock */}
          <ellipse cx={r.rx + r.rw*0.5} cy={r.ry + r.rh*0.5} rx={r.rw*1.1} ry={r.rh*0.9}
            fill="none" stroke={streak} strokeWidth="2" opacity="0.22" />
          <ellipse cx={r.rx + r.rw*0.5} cy={r.ry + r.rh*0.5} rx={r.rw*1.5} ry={r.rh*1.3}
            fill="none" stroke={streak} strokeWidth="1.5" opacity="0.12" />
          {/* rock body */}
          <ellipse cx={r.rx + r.rw*0.5} cy={r.ry + r.rh*0.5} rx={r.rw/2} ry={r.rh/2} fill={rockFill} />
          <ellipse cx={r.rx + r.rw*0.3} cy={r.ry + r.rh*0.35} rx={r.rw*0.22} ry={r.rh*0.22} fill={rockLight} opacity="0.6" />
        </g>
      ))}
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelBoats — vessels floating ON the lake. MUST be drawn AFTER
   PixelFarShore so hulls + sails sit in FRONT of the distant bank
   (otherwise the grass band paints over the masts). Contains:
     • small drifting boats (sail / sampan / fishing variants)
     • the Thousand Sunny ("Sunny Go") cruising left → right
   `y` is the waterline; `h` the water-band height (same as PixelLake).
   ──────────────────────────────────────────────────────────────────*/
function PixelBoats({ y, w, h, isNight = false }) {
  const streak = npick(isNight, "#ffffff", "#9fd6f0");

  // ── A single small boat. `variant` picks the silhouette. `flip` faces it
  //    left (true) so the bow/wake read correctly for leftward drift. ──
  const renderBoat = ({ bx, by, w: bw, variant, anim, delay, flip }, key) => {
    const hull  = bw;
    const hullH = bw * 0.30;
    const mast  = bw * 0.92;
    const dir   = flip ? -1 : 1;       // wake trails behind the stern
    const wood  = npick(isNight, "#8a6030", "#6b4820");
    const woodD = npick(isNight, "#5c3e1c", "#3e2610");
    const woodL = npick(isNight, "#a8794a", "#876030");
    const sailC = npick(isNight, "#e6dcc4", "#bcb392");
    const sailS = npick(isNight, "#cdbf9f", "#9c9173");
    const canopy = npick(isNight, "#cf5b3f", "#8e4730");

    const hullShape = (
      <>
        <polygon points={`${-hull/2},0 ${hull/2},0 ${hull*0.4},${hullH} ${-hull*0.4},${hullH}`} fill={wood} />
        <polygon points={`${-hull/2},0 ${-hull*0.2},0 ${-hull*0.28},${hullH} ${-hull*0.4},${hullH}`} fill={woodD} />
        <rect x={-hull/2} y={-hullH*0.28} width={hull} height={hullH*0.3} fill={woodL} opacity="0.65" />
        <rect x={-hull/2} y={-hullH*0.02} width={hull} height={2} fill={woodD} opacity="0.5" />
      </>
    );

    return (
      <g key={key} transform={`translate(${bx},${by})`}>
        <g style={{ animation: anim, animationDelay: delay || "0s" }}>
          {/* V-shaped wake trailing the stern */}
          <line x1={dir*hull*0.46} y1={hullH*0.5} x2={dir*hull*0.82} y2={hullH*0.5+8} stroke={streak} strokeWidth="2" opacity="0.32"/>
          <line x1={dir*hull*0.46} y1={hullH*0.5} x2={dir*hull*0.82} y2={hullH*0.5-5} stroke={streak} strokeWidth="1.5" opacity="0.22"/>
          <g transform={flip ? "scale(-1,1)" : undefined}>
            {hullShape}
            {variant === "sail" && (
              <>
                <rect x={-1.5} y={-mast} width={3} height={mast} fill={woodD} />
                <polygon points={`0,${-mast} ${hull*0.46},${-mast*0.36} 0,${-mast*0.08}`} fill={sailC} />
                <polygon points={`0,${-mast} ${hull*0.16},${-mast*0.62} 0,${-mast*0.4}`} fill={sailS} opacity="0.7" />
              </>
            )}
            {variant === "fishing" && (
              <>
                <rect x={-1.5} y={-mast*0.82} width={3} height={mast*0.82} fill={woodD} />
                {/* gaff sail — small four-point */}
                <polygon points={`0,${-mast*0.8} ${hull*0.4},${-mast*0.5} ${hull*0.34},${-mast*0.12} 0,${-mast*0.12}`} fill={sailC} />
                <polygon points={`0,${-mast*0.8} 0,${-mast*0.12} ${-hull*0.16},${-mast*0.3}`} fill={sailS} opacity="0.6" />
              </>
            )}
            {variant === "sampan" && (
              <>
                {/* rounded bamboo canopy — no mast */}
                <path d={`M ${-hull*0.34} ${-2} Q 0 ${-hullH*1.7} ${hull*0.34} ${-2} Z`} fill={canopy} />
                <path d={`M ${-hull*0.34} ${-2} Q 0 ${-hullH*1.7} ${hull*0.34} ${-2}`} fill="none" stroke={woodD} strokeWidth="1.5" opacity="0.5" />
                <rect x={-1} y={-hullH*1.4} width={2} height={hullH*1.4} fill={woodD} opacity="0.4" />
              </>
            )}
          </g>
          {/* reflection shimmer under hull */}
          <rect x={-hull*0.3} y={hullH+2} width={hull*0.6} height={3} fill={streak} opacity="0.2" />
        </g>
      </g>
    );
  };

  // Small boats nudged into open water (below the shore band) so they read as
  // floating in front of the far bank once this layer is drawn over it.
  const boats = [
    { bx: w * 0.20, by: y + h * 0.50, w: 46, variant: "sail",    anim: "boat-drift-r 28s ease-in-out infinite" },
    { bx: w * 0.40, by: y + h * 0.40, w: 34, variant: "sampan",  anim: "boat-drift-l 34s ease-in-out infinite", delay: "-9s", flip: true },
    { bx: w * 0.70, by: y + h * 0.58, w: 40, variant: "fishing", anim: "boat-drift-r 31s ease-in-out infinite", delay: "-15s" },
  ];

  // ── Thousand Sunny ("Sunny Go") — hero ship cruising the full width.
  //    Brown wooden hull with red upper panels, white swirls, gold studs,
  //    the "1" emblem, twin masts (white sail + gold oval, red-striped sail),
  //    a crow's nest, and the sunflower lion biting a bone — per reference. ──
  const renderSunny = () => {
    const wood   = npick(isNight, "#9a6a36", "#6e4a22");   // brown hull (as requested)
    const woodHi = npick(isNight, "#b6864a", "#876030");
    const woodD  = npick(isNight, "#6e4a22", "#49301a");
    const red    = npick(isNight, "#c63a2e", "#8d2a22");
    const redD   = npick(isNight, "#94271f", "#5f1a15");
    const white  = npick(isNight, "#f6f0e2", "#cfc9bb");
    const sailSh = npick(isNight, "#ddd2ba", "#a89f88");
    const gold   = npick(isNight, "#f4c430", "#c19a32");
    const maneO  = npick(isNight, "#f0871c", "#b0611a");    // orange mane
    const maneY  = npick(isNight, "#f7c83f", "#c19a32");    // yellow mane
    const lawn   = npick(isNight, "#5cb85c", "#2e6a3a");
    const mast   = npick(isNight, "#8a5d34", "#553a20");
    const mastD  = npick(isNight, "#5f3f22", "#382611");
    const rig    = npick(isNight, "#3a6ea5", "#274a6e");    // blue ratlines
    const bone   = "#fbf7ee";
    const ink    = "#241b12";

    return (
      <g>
        {/* bow + stern wake */}
        <line x1={-86} y1={26} x2={-128} y2={34} stroke={streak} strokeWidth="3" opacity="0.3"/>
        <line x1={94}  y1={22} x2={130}  y2={30} stroke={streak} strokeWidth="2.5" opacity="0.26"/>

        {/* ════ HULL (brown wood) ════ */}
        <polygon points="-84,0 82,0 100,-8 90,34 -74,34" fill={wood} />
        <rect x={-80} y={4} width={170} height={3} fill={woodHi} opacity="0.5" />
        <polygon points="-74,34 90,34 84,40 -68,40" fill={woodD} />
        <polygon points="-84,0 -74,34 -62,34 -76,0" fill={woodD} opacity="0.6" />

        {/* red upper rail along the length + red bow flare */}
        <polygon points="-84,0 82,0 100,-8 96,-2 84,6 -80,6" fill={red} />
        <rect x={-82} y={5} width={166} height={2} fill={redD} opacity="0.6" />
        <polygon points="58,0 82,0 100,-8 92,18 60,18" fill={red} />
        {/* white decorative swirl at the bow */}
        <path d="M 66 14 q 4 -15 17 -10 q 9 4 2 12 q -5 5 -10 -1" fill="none" stroke={white} strokeWidth="2.4" strokeLinecap="round" />

        {/* gold studs along the hull */}
        {[-58,-42,-26,-10,6,22].map((sx,i)=>(
          <circle key={i} cx={sx} cy={16} r={2.4} fill={gold} stroke={woodD} strokeWidth="0.6"/>
        ))}

        {/* "1" emblem in a black disc on the bow */}
        <g transform="translate(44,22)">
          <circle cx={0} cy={0} r={8} fill={ink} />
          <rect x={-1.3} y={-4.5} width={2.6} height={9} fill={white} />
          <rect x={-3.4} y={-4.5} width={2.1} height={2} fill={white} />
          <rect x={-3.6} y={3} width={7.2} height={2} fill={white} />
        </g>

        {/* ════ LAWN DECK ════ */}
        <rect x={-72} y={-4} width={150} height={4} fill={lawn} />
        <rect x={-72} y={-4} width={150} height={1.5} fill={woodHi} opacity="0.4" />

        {/* ════ STERN CABIN + striped dome ════ */}
        <g transform="translate(-66,-6)">
          <rect x={-12} y={-16} width={24} height={14} fill={white} stroke={woodD} strokeWidth="1"/>
          <rect x={-8} y={-12} width={5} height={6} fill={gold} />
          <rect x={1}  y={-12} width={5} height={6} fill={gold} />
          <path d="M -13 -16 Q 0 -30 13 -16 Z" fill={red} />
          <path d="M -7 -16 Q -3 -27 -1 -16 Z" fill={white} opacity="0.85"/>
          <path d="M 3 -16 Q 5 -27 8 -16 Z" fill={white} opacity="0.85"/>
          <circle cx={0} cy={-29} r={1.6} fill={gold}/>
        </g>

        {/* ════ RIGGING (blue ratlines) ════ */}
        <g stroke={rig} strokeWidth="0.7" opacity="0.8" fill="none">
          <line x1={6} y1={-86} x2={-24} y2={-4}/>
          <line x1={6} y1={-86} x2={36} y2={-4}/>
          {[-16,-4,8,20].map((x,i)=>(<line key={i} x1={6} y1={-86} x2={x} y2={-4}/>))}
          <line x1={-18} y1={-58} x2={30} y2={-58}/>
          <line x1={-21} y1={-30} x2={33} y2={-30}/>
        </g>

        {/* ════ MAIN MAST + white sail with gold oval ════ */}
        <rect x={2} y={-92} width={8} height={90} fill={mast} />
        <rect x={2} y={-92} width={3} height={90} fill={mastD} />
        <rect x={2} y={-44} width={8} height={3} fill={ink}/>
        <rect x={2} y={-12} width={8} height={3} fill={ink}/>
        <rect x={-38} y={-84} width={88} height={4} fill={mast}/>
        <path d="M -34 -82 Q 6 -74 46 -82 L 42 -32 Q 6 -24 -30 -32 Z" fill={white}/>
        <path d="M -34 -82 Q -18 -56 -30 -32 Z" fill={sailSh} opacity="0.5"/>
        <ellipse cx={6} cy={-54} rx={34} ry={9} fill={gold}/>
        <ellipse cx={6} cy={-54} rx={34} ry={9} fill="none" stroke={red} strokeWidth="1" opacity="0.5"/>
        {[-20,-6,8,22,36].map((x,i)=>(<line key={i} x1={x} y1={-80} x2={x} y2={-30} stroke={sailSh} strokeWidth="0.5" opacity="0.4"/>))}

        {/* ════ SECOND MAST (stern) + red-striped sail ════ */}
        <rect x={-44} y={-74} width={6} height={72} fill={mast}/>
        <rect x={-44} y={-74} width={2} height={72} fill={mastD}/>
        <rect x={-64} y={-66} width={44} height={3} fill={mast}/>
        <path d="M -42 -64 Q -22 -58 -8 -64 L -10 -30 Q -26 -24 -40 -30 Z" fill={white}/>
        {[-37,-29,-21,-13].map((x,i)=>(<rect key={i} x={x} y={-62 + (i*0)} width={3} height={29} fill={red} opacity="0.9"/>))}

        {/* ════ CROW'S NEST (top of main mast) ════ */}
        <rect x={-6} y={-94} width={18} height={5} fill={mast}/>
        <rect x={-6} y={-94} width={18} height={2} fill={mastD}/>
        <path d="M -7 -94 L 13 -94 L 9 -104 L -3 -104 Z" fill={red}/>
        <path d="M 1 -94 L 5 -94 L 4 -104 L 2 -104 Z" fill={white} opacity="0.9"/>
        {/* pennant at the very top */}
        <rect x={3} y={-110} width={2} height={6} fill={mastD}/>
        <polygon points="5,-110 19,-107 5,-104" fill={red}/>

        {/* ════ LION FIGUREHEAD (sunflower lion biting a bone) ════ */}
        <g transform="translate(100,-6)">
          {/* mane — two-tone radiating petals */}
          {Array.from({ length: 14 }).map((_, i) => {
            const a = (i / 14) * Math.PI * 2;
            return (
              <polygon key={i}
                points={`${Math.cos(a)*11},${Math.sin(a)*11} ${Math.cos(a+0.17)*22},${Math.sin(a+0.17)*22} ${Math.cos(a-0.17)*22},${Math.sin(a-0.17)*22}`}
                fill={i % 2 ? maneO : maneY} />
            );
          })}
          <circle cx={0} cy={0} r={12} fill={maneO} />
          <circle cx={0} cy={0} r={9} fill={maneY} />
          {/* white face */}
          <circle cx={2} cy={-1} r={7.5} fill={bone} />
          <circle cx={1} cy={-3} r={1.6} fill={ink} />
          {/* big open smile */}
          <path d="M -4 1 Q 2 9 8 1 Z" fill={ink} />
          {/* crossbone clenched in the mouth */}
          <line x1={-7} y1={5} x2={10} y2={-1} stroke={bone} strokeWidth="2" strokeLinecap="round" />
          <circle cx={-7} cy={5}  r={1.7} fill={bone} />
          <circle cx={10} cy={-1} r={1.7} fill={bone} />
        </g>
      </g>
    );
  };

  // Sunny sits in the near/front water; rendered after the far shore so the
  // tall sail clears the bank cleanly. Y origin = ship's waterline.
  const sunnyY = y + h * 0.66;

  return (
    <g>
      {boats.map((b, i) => renderBoat(b, `boat${i}`))}
      {/* Thousand Sunny — outer = static Y, mid = horizontal cruise, inner = bob */}
      <g transform={`translate(0,${sunnyY})`}>
        <g style={{ animation: "sunny-sail 64s linear infinite" }}>
          <g style={{ animation: "sunny-bob 5s ease-in-out infinite" }}>
            {renderSunny()}
          </g>
        </g>
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelTree — layered round canopy (oak) on a tapered trunk.
   variant "pine" gives a stacked-triangle conifer.
   ──────────────────────────────────────────────────────────────────*/
function PixelTree({ x, y, scale = 1, isNight = false, variant = "oak" }) {
  const s = scale;
  const trunkH = 46 * s;
  const trunkW = 12 * s;

  if (variant === "pine") {
    const tiers = [0, 1, 2];
    return (
      <g transform={`translate(${x},${y})`}>
        <ellipse cx={0} cy={0} rx={26 * s} ry={5 * s} fill="rgba(0,0,0,0.22)" />
        <rect x={-trunkW * 0.35} y={-trunkH} width={trunkW * 0.7} height={trunkH} fill="var(--trunk)" />
        <rect x={-trunkW * 0.35} y={-trunkH} width={trunkW * 0.26} height={trunkH} fill="var(--trunk-dark)" />
        {tiers.map(t => {
          const ty = -trunkH - t * 34 * s;
          const tw = (52 - t * 13) * s;
          return (
            <g key={t}>
              <polygon points={`${-tw / 2},${ty} ${tw / 2},${ty} 0,${ty - 40 * s}`} fill="var(--leaf-mid)" />
              <polygon points={`${-tw / 2},${ty} ${-tw / 6},${ty} 0,${ty - 40 * s}`} fill="var(--leaf-dark)" />
              <polygon points={`0,${ty - 40 * s} ${tw / 6},${ty} ${tw / 2},${ty}`} fill="var(--leaf-light)" opacity="0.7" />
            </g>
          );
        })}
      </g>
    );
  }

  // oak — overlapping pixel blobs
  const cw = 30 * s;
  return (
    <g transform={`translate(${x},${y})`}>
      <ellipse cx={0} cy={0} rx={30 * s} ry={5 * s} fill="rgba(0,0,0,0.22)" />
      <rect x={-trunkW / 2} y={-trunkH} width={trunkW} height={trunkH} fill="var(--trunk)" />
      <rect x={-trunkW / 2} y={-trunkH} width={trunkW * 0.34} height={trunkH} fill="var(--trunk-dark)" />
      <g>
        {pixelBlob(-cw * 0.5, -trunkH - cw * 0.5, cw * 0.78, "var(--leaf-mid)", "var(--leaf-light)", "var(--leaf-dark)", 6 * s, "ol")}
        {pixelBlob(cw * 0.5, -trunkH - cw * 0.45, cw * 0.72, "var(--leaf-mid)", "var(--leaf-light)", "var(--leaf-dark)", 6 * s, "or")}
        {pixelBlob(0, -trunkH - cw * 1.0, cw * 0.92, "var(--leaf-mid)", "var(--leaf-light)", "var(--leaf-dark)", 6 * s, "ot")}
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelBush — low rounded shrub, 1–2 blobs, no trunk.
   ──────────────────────────────────────────────────────────────────*/
function PixelBush({ x, y, scale = 1 }) {
  const s = scale;
  return (
    <g transform={`translate(${x},${y})`}>
      <ellipse cx={0} cy={0} rx={22 * s} ry={4 * s} fill="rgba(0,0,0,0.2)" />
      {pixelBlob(-9 * s, -10 * s, 14 * s, "var(--leaf-mid)", "var(--leaf-light)", "var(--leaf-dark)", 5 * s, "bl")}
      {pixelBlob(10 * s, -8 * s, 12 * s, "var(--leaf-mid)", "var(--leaf-light)", "var(--leaf-dark)", 5 * s, "br")}
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelGround — rolling grass plane with dithered bands, a winding dirt
   path, scattered flowers, and a darker foreground band for depth.
   ──────────────────────────────────────────────────────────────────*/
function PixelGround({ y, w, h, isNight = false }) {
  // Rolling top edge (rises above baseline only, never leaves a gap).
  const amp = 12;
  const topPts = [];
  for (let i = 0; i <= w; i += 36) {
    const yy = -((Math.sin(i / w * Math.PI * 4.2) + 1) / 2) * amp;
    topPts.push(`${i},${Math.round(yy)}`);
  }
  const grassPoly = `0,0 ${topPts.join(" ")} ${w},0 ${w},${h} 0,${h}`;

  // Dithered transition between two grass tones at a given band y.
  const ditherRow = (by, colA, colB, keyP) => {
    const cells = [];
    const cellW = 16;
    for (let i = 0; i * cellW < w; i++) {
      if (i % 2 === 0) cells.push(<rect key={`${keyP}${i}`} x={i * cellW} y={by} width={cellW} height={8} fill={colB} opacity="0.6" />);
    }
    return cells;
  };

  // Winding dirt path widening toward the viewer (bottom-centre).
  const pathLight = npick(isNight, "#c79a5b", "#5a4630");
  const pathMid = npick(isNight, "#a9783f", "#473522");
  const pathEdge = npick(isNight, "#86592c", "#33261a");
  const pTop = h * 0.06, pBot = h * 0.92;
  const pathOuter = `${w * 0.46},${pTop} ${w * 0.54},${pTop} ${w * 0.72},${pBot} ${w * 0.30},${pBot}`;
  const pathInner = `${w * 0.475},${pTop} ${w * 0.525},${pTop} ${w * 0.655},${pBot} ${w * 0.345},${pBot}`;

  // Flowers + pebbles — dense, varied, pseudo-random deterministic.
  const flora = [];
  const fcols = ["#e85b4b", "#f2c84b", "#fbf3e0", "#d98cc4", "#ff8c42", "#7ecef4", "#a8e063", "#f97394"];
  for (let i = 0; i < 160; i++) {
    const fx = (i * 197 + 31) % w;
    const fy = 10 + (i * 83) % (h - 30);
    const onPath = fx > w * 0.30 && fx < w * 0.72 && fy > h * 0.4;
    if (onPath) continue;
    const sz = 2 + (i % 3);           // varied sizes: 2, 3, or 4px
    const petals = i % 5 !== 0;       // some are just dots, most have a stem
    flora.push({ fx, fy, c: fcols[i % fcols.length], k: i, sz, petals });
  }

  // Grass tufts (animated sway) — unchanged behaviour.
  const tufts = [];
  for (let i = 0; i < 80; i++) {
    const tx = (i * 73 + 17) % w;
    const ty = 8 + (i * 17 % (h - 30));
    const tw = 6 + (i % 3) * 2;
    tufts.push({ tx, ty, tw, key: i });
  }

  return (
    <g transform={`translate(0,${y})`}>
      {/* base grass with rolling top */}
      <polygon points={grassPoly} fill="var(--grass-1)" />
      {/* tonal bands for ground form */}
      <rect x="0" y={h * 0.30} width={w} height={h * 0.18} fill="var(--grass-2)" opacity="0.55" />
      {ditherRow(h * 0.28, "var(--grass-1)", "var(--grass-2)", "d1")}
      <rect x="0" y={h * 0.52} width={w} height={h * 0.20} fill="var(--grass-3)" opacity="0.55" />
      {ditherRow(h * 0.50, "var(--grass-2)", "var(--grass-3)", "d2")}
      {/* darker foreground depth band */}
      <rect x="0" y={h * 0.82} width={w} height={h * 0.18} fill="var(--grass-shadow)" opacity="0.8" />
      {ditherRow(h * 0.80, "var(--grass-3)", "var(--grass-shadow)", "d3")}

      {/* dirt path */}
      <polygon points={pathOuter} fill={pathEdge} />
      <polygon points={pathInner} fill={pathMid} />
      <polygon points={`${w * 0.49},${pTop} ${w * 0.51},${pTop} ${w * 0.60},${pBot} ${w * 0.40},${pBot}`} fill={pathLight} opacity="0.7" />
      {/* path pebbles */}
      {[0.2, 0.42, 0.6, 0.78].map((t, i) => (
        <rect key={`pb${i}`} x={w * (0.42 + (i % 2) * 0.1)} y={pTop + (pBot - pTop) * t} width={4} height={3} fill={pathEdge} opacity="0.7" />
      ))}

      {/* flowers — dense, varied sizes, day/night aware */}
      {flora.map(f => (
        <g key={`fl${f.k}`}>
          {/* stem */}
          {f.petals && <rect x={f.fx + Math.floor(f.sz/2)} y={f.fy + f.sz} width={1} height={3} fill="var(--grass-3)" opacity="0.75" />}
          {/* bloom */}
          <rect x={f.fx} y={f.fy} width={f.sz} height={f.sz} fill={isNight ? "var(--grass-2)" : f.c} opacity={isNight ? 0.4 : 0.9} />
          {/* cross-petals on larger flowers */}
          {f.sz >= 3 && !isNight && (
            <>
              <rect x={f.fx + Math.floor(f.sz/2)} y={f.fy - 1} width={1} height={f.sz + 2} fill={f.c} opacity="0.5" />
              <rect x={f.fx - 1} y={f.fy + Math.floor(f.sz/2)} width={f.sz + 2} height={1} fill={f.c} opacity="0.5" />
            </>
          )}
        </g>
      ))}

      {/* animated grass tufts */}
      {tufts.map(t => (
        <g key={t.key} className="grass-tuft">
          <rect x={t.tx} y={t.ty} width={t.tw} height={3} fill="var(--grass-3)" />
          <rect x={t.tx + 2} y={t.ty - 3} width={2} height={3} fill="var(--grass-3)" />
          <rect x={t.tx + t.tw - 3} y={t.ty - 2} width={2} height={3} fill="var(--grass-3)" />
        </g>
      ))}
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelPalm — natural coconut palm with tapered trunk and varied fronds.
   ──────────────────────────────────────────────────────────────────*/
function PixelPalm({ x, y, scale = 1, variant = "l", hasCoconuts = false }) {
  const s = scale;
  const trunkH = 220 * s;
  const trunkTopW = 12 * s;
  const trunkBotW = 26 * s;
  const trunkMidW = 17 * s;

  const frondCount = 8;
  const fronds = Array.from({ length: frondCount }, (_, i) => {
    const spread = Math.PI / (frondCount * 1.22);
    const tilt = -Math.PI / 2 + (i - (frondCount - 1) / 2) * spread;
    const wobble = (i / frondCount) * Math.PI * 2;
    const angle = tilt + Math.sin(wobble) * 0.11;
    const upness = Math.pow(Math.max(0, -Math.sin(angle)), 0.6);
    const len = (72 + upness * 24) * s;
    return { angle, len, key: i, alt: i % 2 === 0 };
  });

  return (
    <g transform={`translate(${x},${y})`}>
      <ellipse cx={0} cy={0} rx={trunkBotW * 1.05} ry={4 * s} fill="rgba(0,0,0,0.28)" />
      <polygon points={`
        ${-trunkBotW / 2},0
        ${trunkBotW / 2},0
        ${trunkMidW / 2},${-trunkH * 0.15}
        ${-trunkMidW / 2},${-trunkH * 0.15}
      `} fill="var(--trunk)" />
      <polygon points={`
        ${-trunkMidW / 2},${-trunkH * 0.15}
        ${trunkMidW / 2},${-trunkH * 0.15}
        ${trunkTopW / 2},${-trunkH}
        ${-trunkTopW / 2},${-trunkH}
      `} fill="var(--trunk)" />
      <polygon points={`
        ${-trunkBotW / 2},0
        ${-trunkBotW / 2 + trunkBotW * 0.36},0
        ${-trunkMidW / 2 + trunkMidW * 0.36},${-trunkH * 0.15}
        ${-trunkMidW / 2},${-trunkH * 0.15}
      `} fill="var(--trunk-dark)" />
      <polygon points={`
        ${-trunkMidW / 2},${-trunkH * 0.15}
        ${-trunkMidW / 2 + trunkMidW * 0.36},${-trunkH * 0.15}
        ${-trunkTopW / 2 + trunkTopW * 0.36},${-trunkH}
        ${-trunkTopW / 2},${-trunkH}
      `} fill="var(--trunk-dark)" />
      {Array.from({ length: 8 }, (_, i) => {
        const t = i / 7;
        const py = -(trunkH * 0.15 + trunkH * 0.76 * t);
        const bw = trunkMidW * (1 - t * 0.28);
        return <rect key={i} x={-bw / 2 - 1} y={py} width={bw + 2} height={2 * s} fill="var(--trunk-dark)" opacity="0.55" />;
      })}
      {/* Outer group holds the static translate to the trunk top; the inner
          group carries the sway animation. Keeping them separate stops the
          CSS `transform: rotate()` from clobbering the translate (which would
          drop the crown back down to the trunk base). */}
      <g transform={`translate(0,${-trunkH})`}>
      <g className={`palm-crown ${variant}`}>
        <circle cx={0} cy={0} r={trunkMidW * 0.7} fill="var(--trunk-dark)" />
        <circle cx={-trunkMidW * 0.22} cy={-trunkMidW * 0.22} r={trunkMidW * 0.3} fill="var(--trunk)" />
        {fronds.map(f => {
          const deg = (f.angle * 180) / Math.PI;
          const stemH = 3.5 * s;
          return (
            <g key={f.key} transform={`rotate(${deg})`}>
              <rect x={0} y={-stemH / 2} width={f.len} height={stemH} fill="var(--leaf-dark)" />
              {Array.from({ length: 10 }, (_, j) => {
                const px = (j + 1) * (f.len / 12);
                const ph = (8 + Math.sin((j + 1) * 0.58) * 3.5) * s;
                const col = j < 4
                  ? (f.alt ? "var(--leaf-mid)" : "var(--leaf-light)")
                  : (f.alt ? "var(--leaf-dark)" : "var(--leaf-mid)");
                return (
                  <g key={j}>
                    <rect x={px} y={-ph - stemH / 2} width={5 * s} height={ph} fill={col} />
                    <rect x={px} y={stemH / 2} width={5 * s} height={ph} fill={col} />
                    <rect x={px + 1} y={-ph - stemH / 2} width={1.5 * s} height={ph * 0.5} fill="var(--leaf-light)" opacity="0.6" />
                  </g>
                );
              })}
              <polygon points={`${f.len},${-stemH / 2 - 1} ${f.len + 7 * s},0 ${f.len},${stemH / 2 + 1}`} fill="var(--leaf-dark)" />
            </g>
          );
        })}
        {hasCoconuts && (
          <>
            <circle cx={-6 * s} cy={6 * s} r={5.5 * s} fill="var(--trunk-dark)" />
            <circle cx={-8.5 * s} cy={3.5 * s} r={2 * s} fill="var(--trunk)" />
            <circle cx={6 * s} cy={8 * s} r={5.5 * s} fill="var(--trunk-dark)" />
            <circle cx={3.5 * s} cy={5.5 * s} r={2 * s} fill="var(--trunk)" />
            <circle cx={0} cy={12 * s} r={5 * s} fill="var(--trunk-dark)" />
          </>
        )}
      </g>
      </g>
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelBanana — large fan leaves for foreground variety.
   ──────────────────────────────────────────────────────────────────*/
function PixelBanana({ x, y, scale = 1 }) {
  const s = scale;
  const stemH = 90 * s;
  const cx = 0, cy = -stemH;

  const leafDefs = [
    { ax: -0.85, len: 72 * s, w: 9 * s },
    { ax: -0.42, len: 80 * s, w: 10 * s },
    { ax: 0.0, len: 82 * s, w: 11 * s },
    { ax: 0.42, len: 80 * s, w: 10 * s },
    { ax: 0.85, len: 72 * s, w: 9 * s },
  ];

  function leafPoly(ax, len, w) {
    const tipX = cx + Math.sin(ax) * len;
    const tipY = cy - Math.cos(ax) * len;
    const mx = cx + Math.sin(ax) * len * 0.55;
    const my = cy - Math.cos(ax) * len * 0.62;
    const px = Math.cos(ax) * w;
    const py = Math.sin(ax) * w;
    return [
      `${cx + px},${cy + py}`,
      `${mx + px * 0.7},${my + py * 0.7}`,
      `${tipX},${tipY}`,
      `${mx - px * 0.7},${my - py * 0.7}`,
      `${cx - px},${cy - py}`,
    ].join(' ');
  }

  return (
    <g transform={`translate(${x},${y})`}>
      <ellipse cx="0" cy="0" rx={22 * s} ry={3} fill="rgba(0,0,0,0.25)" />
      <rect x={-3 * s} y={-stemH} width={6 * s} height={stemH} fill="var(--leaf-dark)" />
      <polygon points={`${-5 * s},0 ${5 * s},0 ${3 * s},${-stemH * 0.15} ${-3 * s},${-stemH * 0.15}`} fill="var(--trunk-dark)" />
      {leafDefs.map((l, i) => (
        <g key={i}>
          <polygon points={leafPoly(l.ax, l.len, l.w)} fill={Math.abs(l.ax) > 0.6 ? "var(--leaf-dark)" : "var(--leaf-mid)"} />
          <line
            x1={cx} y1={cy}
            x2={cx + Math.sin(l.ax) * l.len}
            y2={cy - Math.cos(l.ax) * l.len}
            stroke="var(--leaf-dark)" strokeWidth={1.5} opacity="0.65"
          />
        </g>
      ))}
      <circle cx={cx} cy={cy} r={4 * s} fill="var(--trunk-dark)" />
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelSun / Moon — soft layered glow disc / crescent.
   ──────────────────────────────────────────────────────────────────*/
function PixelSun({ x, y, r, isNight }) {
  if (isNight) {
    return (
      <g transform={`translate(${x},${y})`}>
        <circle cx="0" cy="0" r={r * 1.5} fill="#cdd8ff" opacity="0.12" />
        <circle cx="0" cy="0" r={r} fill="#fff6c2" />
        <circle cx={r * 0.25} cy={-r * 0.2} r={r * 0.92} fill="var(--sky-top)" />
      </g>
    );
  }
  return (
    <g transform={`translate(${x},${y})`}>
      <circle cx="0" cy="0" r={r * 1.7} fill="#ffe898" opacity="0.22" />
      <circle cx="0" cy="0" r={r * 1.3} fill="#ffe898" opacity="0.4" />
      <circle cx="0" cy="0" r={r * 1.1} fill="#fff2a8" opacity="0.6" />
      <circle cx="0" cy="0" r={r} fill="#fff8c0" />
    </g>
  );
}

/* ──────────────────────────────────────────────────────────────────
   PixelStars — twinkling night specks.
   ──────────────────────────────────────────────────────────────────*/
function PixelStars({ w, h, count = 50 }) {
  const stars = [];
  for (let i = 0; i < count; i++) {
    const sx = (i * 137 + 23) % w;
    const sy = (i * 41 + 11) % h;
    const size = (i % 3 === 0) ? 3 : 2;
    stars.push({ sx, sy, size, key: i });
  }
  return (
    <g>
      {stars.map(s => (
        <rect key={s.key} x={s.sx} y={s.sy} width={s.size} height={s.size} fill="#fffce8" opacity={0.85} />
      ))}
    </g>
  );
}

export { PixelCloud, PixelMountains, PixelFarShore, PixelLake, PixelBoats, PixelTree, PixelBush, PixelGround, PixelPalm, PixelBanana, PixelSun, PixelStars };
