// Geometry helpers for tracks and heatmaps. Coordinates are the game's world metres
// (docs/REPLAY_FORMAT.md 14); there is no map image calibration, only a metre grid.

export function boundsOf(points, pad = 8) {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const p of points) {
    if (p.x < x0) x0 = p.x; if (p.x > x1) x1 = p.x;
    if (p.y < y0) y0 = p.y; if (p.y > y1) y1 = p.y;
  }
  if (x0 === Infinity) return null;
  return { x0: x0 - pad, x1: x1 + pad, y0: y0 - pad, y1: y1 + pad };
}

export function positionAt(samples, t) {
  if (t === null || t === undefined) return null;
  let lo = 0, hi = samples.length - 1, best = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const st = samples[mid].t;
    if (st === null || st === undefined) { lo = mid + 1; continue; }
    if (st <= t) { best = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return best >= 0 ? samples[best] : null;
}

export function distance(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

export function pathLength(samples) {
  let total = 0;
  for (let i = 1; i < samples.length; i++) total += distance(samples[i - 1], samples[i]);
  return total;
}

// Mean pairwise horizontal distance between a set of points (team spread).
export function spread(points) {
  if (points.length < 2) return null;
  let sum = 0, n = 0;
  for (let i = 0; i < points.length; i++) for (let j = i + 1; j < points.length; j++) { sum += distance(points[i], points[j]); n++; }
  return sum / n;
}

export function centroid(points) {
  if (!points.length) return null;
  return { x: points.reduce((s, p) => s + p.x, 0) / points.length, y: points.reduce((s, p) => s + p.y, 0) / points.length };
}

// Heatmap grid. mode: "samples" (count), "dwell" (seconds, dt to the next sample of the
// same track capped at `cap`), "events" (count of points). tracks: [{samples:[{t,x,y,z}]}]
export function heatGrid({ tracks = [], points = [], cell = 1.5, mode = "samples", cap = 3, zFilter = null }) {
  const cells = new Map();
  let max = 0, total = 0;
  const add = (x, y, w) => {
    const key = `${Math.floor(x / cell)},${Math.floor(y / cell)}`;
    const v = (cells.get(key) || 0) + w;
    cells.set(key, v);
    total += w;
    if (v > max) max = v;
  };
  if (mode === "events") {
    for (const p of points) if (!zFilter || zFilter(p.z)) add(p.x, p.y, 1);
  } else {
    for (const tr of tracks) {
      const s = tr.samples;
      for (let i = 0; i < s.length; i++) {
        const p = s[i];
        if (zFilter && !zFilter(p.z)) continue;
        let w = 1;
        if (mode === "dwell") {
          const next = s[i + 1];
          w = next && next.t !== null && p.t !== null ? Math.min(cap, Math.max(0, next.t - p.t)) : 0;
        }
        if (w > 0) add(p.x, p.y, w);
      }
    }
  }
  return { cells, cell, max, total };
}

export function heatColor(v) {
  // 0..1 -> dark blue -> cyan -> yellow -> red
  const stops = [[0, [27, 34, 48]], [0.25, [45, 74, 122]], [0.5, [82, 184, 255]], [0.75, [255, 204, 77]], [1, [255, 92, 92]]];
  const t = Math.max(0, Math.min(1, v));
  for (let i = 1; i < stops.length; i++) {
    if (t <= stops[i][0]) {
      const [t0, c0] = stops[i - 1], [t1, c1] = stops[i];
      const k = (t - t0) / (t1 - t0);
      return `rgb(${c0.map((c, j) => Math.round(c + (c1[j] - c) * k)).join(",")})`;
    }
  }
  return "rgb(255,92,92)";
}

// Time buckets of a track: [{t0, t1, x, y, z}] averaged per bucket (for team spread charts).
export function bucketed(samples, size = 5, tMin = -45, tMax = 180) {
  const out = [];
  for (let t0 = tMin; t0 < tMax; t0 += size) {
    const inside = samples.filter((s) => s.t !== null && s.t >= t0 && s.t < t0 + size);
    if (inside.length) out.push({ t0, t1: t0 + size, x: inside.reduce((a, s) => a + s.x, 0) / inside.length, y: inside.reduce((a, s) => a + s.y, 0) / inside.length, z: inside.reduce((a, s) => a + s.z, 0) / inside.length });
  }
  return out;
}
