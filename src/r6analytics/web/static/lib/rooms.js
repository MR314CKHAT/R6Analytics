// User-drawn room polygons (world coordinates, absolute z range) -> room names.
export function pointInPolygon(x, y, pts) {
  let inside = false;
  const n = pts.length;
  if (n < 3) return false;
  for (let i = 0, j = n - 1; i < n; j = i++) {
    const [xi, yi] = pts[i], [xj, yj] = pts[j];
    if ((yi > y) !== (yj > y)) {
      const cross = ((xj - xi) * (y - yi)) / (yj - yi) + xi;
      if (x < cross) inside = !inside;
      else if (x === cross) return true;
    }
  }
  return inside;
}

// rooms: the rooms of ONE map; z: absolute world metres (or null)
export function roomAt(rooms, x, y, z = null) {
  let best = null;
  for (const r of rooms || []) {
    if (z !== null && z !== undefined) {
      if (r.z_min !== undefined && r.z_min !== null && z < r.z_min - 0.01) continue;
      if (r.z_max !== undefined && r.z_max !== null && z > r.z_max + 0.01) continue;
    }
    if (!pointInPolygon(x, y, r.points)) continue;
    const span = r.z_min !== undefined && r.z_max !== undefined && r.z_min !== null && r.z_max !== null ? r.z_max - r.z_min : Infinity;
    if (!best || span < best.span) best = { span, name: r.name };
  }
  return best ? best.name : null;
}

export function centroid(pts) {
  const n = pts.length;
  return { x: pts.reduce((a, p) => a + p[0], 0) / n, y: pts.reduce((a, p) => a + p[1], 0) / n };
}

// MapCanvas polygons; zAbs (number | number[] | null) hides rooms outside their z range
export function roomPolygons(rooms, zAbs = null, color = "#ffcc4d") {
  const zs = zAbs === null || zAbs === undefined ? null : Array.isArray(zAbs) ? zAbs : [zAbs];
  return (rooms || []).filter((r) => {
    if (!zs) return true;
    const lo = r.z_min ?? -Infinity, hi = r.z_max ?? Infinity;
    return zs.some((z) => z >= lo - 0.01 && z <= hi + 0.01);
  }).map((r) => ({ points: r.points, label: r.name, color }));
}

// Hole kind from the hit count (same thresholds as derive/holes.py, ESTIMATED)
export function holeKind(hits) {
  if (hits >= 20) return "large hole (est. walkable)";
  if (hits >= 8) return "medium hole (est. vault / sight line)";
  return "small hole(s)";
}

// Rooms on a circle around a wall panel: two names = the wall sits between them
export function roomsAround(rooms, x, y, z, radius = 1.2) {
  const found = [];
  for (let k = 0; k < 8; k++) {
    const a = (2 * Math.PI * k) / 8;
    const name = roomAt(rooms, x + radius * Math.cos(a), y + radius * Math.sin(a), z);
    if (name && !found.includes(name)) found.push(name);
  }
  return found;
}

export function holeWhere(rooms, hole) {
  if (!rooms || !rooms.length) return "";
  const r = roomsAround(rooms, hole.x, hole.y, hole.z);
  return r.length >= 2 ? ` between ${r[0]} and ${r[1]}` : r.length ? ` in ${r[0]}` : "";
}

// Seconds per room from a sample track (dt capped like the dwell heatmap)
export function roomDwell(rooms, samples, cap = 3) {
  const out = {};
  for (let i = 0; i < samples.length - 1; i++) {
    const a = samples[i], b = samples[i + 1];
    if (a.t === null || a.t === undefined || b.t === null || b.t === undefined) continue;
    const name = roomAt(rooms, a.x, a.y, a.z) || "(no room)";
    out[name] = (out[name] || 0) + Math.min(cap, Math.max(0, b.t - a.t));
  }
  return out;
}
