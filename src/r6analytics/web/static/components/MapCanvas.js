// Top-down canvas of world coordinates (metres). The background is a 10 m grid and,
// when the user has dropped calibrated blueprint images into config/map_images, those
// images (x_left/x_right/y_top/y_bottom = world coordinates of the image edges).
import { html, useEffect, useRef } from "../vendor/preact-htm-standalone.module.js";
import { boundsOf, heatColor, positionAt } from "../lib/geometry.js";

const GRID = 10;
const imageCache = new Map();
function loadImage(url, onReady) {
  let entry = imageCache.get(url);
  if (!entry) {
    const img = new Image();
    entry = { img, ready: false };
    img.onload = () => { entry.ready = true; onReady && onReady(); };
    img.src = url;
    imageCache.set(url, entry);
  }
  return entry;
}

export function MapCanvas({
  tracks = [], points = [], time = null, trail = "until", floor = null, showNames = true, heat = null,
  height = 560, onPick, fitKey, api, legend, background = "#0b0e13", pointsFollowTime = true, lineWidth = 1.3,
  images = [], imageAlpha = 0.55, polygons = [], onClick,
}) {
  const wrapRef = useRef(null);
  const canvasRef = useRef(null);
  const tipRef = useRef(null);
  const view = useRef({ scale: 1, ox: 0, oy: 0 });
  const props = useRef({});
  const lastFit = useRef(null);
  const drag = useRef(null);
  props.current = { tracks, points, time, trail, floor, showNames, heat, onPick, background, pointsFollowTime, lineWidth, images, imageAlpha, polygons, onClick };

  const fit = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const pts = [];
    for (const tr of tracks) for (const s of tr.samples) pts.push(s);
    for (const p of points) pts.push(p);
    if (heat) for (const key of heat.cells.keys()) { const [ix, iy] = key.split(",").map(Number); pts.push({ x: ix * heat.cell, y: iy * heat.cell }); }
    if (!pts.length) for (const pg of polygons) for (const [x, y] of pg.points) pts.push({ x, y });
    if (!pts.length) for (const im of images) { pts.push({ x: im.x_left, y: im.y_top }); pts.push({ x: im.x_right, y: im.y_bottom }); }
    const b = boundsOf(pts, 6);
    const w = canvas.clientWidth || 600, h = canvas.clientHeight || height;
    if (!b) { view.current = { scale: 4, ox: w / 2, oy: h / 2 }; return; }
    const scale = Math.min(w / (b.x1 - b.x0), h / (b.y1 - b.y0));
    view.current = { scale, ox: w / 2 - ((b.x0 + b.x1) / 2) * scale, oy: h / 2 + ((b.y0 + b.y1) / 2) * scale };
  };

  const draw = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const p = props.current;
    const { scale, ox, oy } = view.current;
    const X = (x) => ox + x * scale, Y = (y) => oy - y * scale;
    const inFloor = (z) => !p.floor || p.floor(z);
    ctx.fillStyle = p.background; ctx.fillRect(0, 0, w, h);
    // blueprint images
    for (const im of p.images) {
      if (im.x_left === undefined || im.x_right === undefined || im.y_top === undefined || im.y_bottom === undefined) continue;
      const entry = loadImage(im.url, draw);
      if (!entry.ready) continue;
      ctx.globalAlpha = p.imageAlpha;
      ctx.drawImage(entry.img, X(im.x_left), Y(im.y_top), (im.x_right - im.x_left) * scale, (im.y_top - im.y_bottom) * scale);
      ctx.globalAlpha = 1;
    }
    // grid
    const gx0 = Math.floor((0 - ox) / scale / GRID) * GRID, gx1 = Math.ceil((w - ox) / scale / GRID) * GRID;
    const gy0 = Math.floor((oy - h) / scale / GRID) * GRID, gy1 = Math.ceil(oy / scale / GRID) * GRID;
    ctx.strokeStyle = p.images.length ? "#1c222c66" : "#1c222c"; ctx.lineWidth = 1;
    if ((gx1 - gx0) / GRID < 400) {
      for (let x = gx0; x <= gx1; x += GRID) { ctx.beginPath(); ctx.moveTo(X(x), 0); ctx.lineTo(X(x), h); ctx.stroke(); }
      for (let y = gy0; y <= gy1; y += GRID) { ctx.beginPath(); ctx.moveTo(0, Y(y)); ctx.lineTo(w, Y(y)); ctx.stroke(); }
      ctx.fillStyle = "#3a4050"; ctx.font = "10px system-ui";
      if (scale * GRID > 28) for (let x = gx0; x <= gx1; x += GRID * 2) ctx.fillText(`${x}`, X(x) + 2, h - 4);
      if (scale * GRID > 28) for (let y = gy0; y <= gy1; y += GRID * 2) ctx.fillText(`${y}`, 2, Y(y) - 2);
    }
    // room polygons
    for (const pg of p.polygons) {
      if (!pg.points || pg.points.length < 2) continue;
      ctx.beginPath();
      pg.points.forEach(([x, y], i) => (i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y))));
      if (pg.points.length > 2 && pg.closed !== false) ctx.closePath();
      ctx.fillStyle = pg.fill || (pg.color || "#ffcc4d") + "22"; ctx.strokeStyle = pg.color || "#ffcc4d"; ctx.lineWidth = pg.active ? 2 : 1;
      if (pg.points.length > 2 && pg.closed !== false) ctx.fill();
      ctx.stroke();
      if (pg.active) for (const [x, y] of pg.points) { ctx.beginPath(); ctx.arc(X(x), Y(y), 3, 0, Math.PI * 2); ctx.fill(); }
      if (pg.label && p.showNames !== false) {
        const cx = pg.points.reduce((a, q) => a + q[0], 0) / pg.points.length, cy = pg.points.reduce((a, q) => a + q[1], 0) / pg.points.length;
        ctx.fillStyle = pg.color || "#ffcc4d"; ctx.font = "bold 11px system-ui"; ctx.textAlign = "center"; ctx.fillText(pg.label, X(cx), Y(cy)); ctx.textAlign = "start";
      }
    }
    // heat
    if (p.heat && p.heat.max > 0) {
      const { cells, cell, max } = p.heat;
      ctx.globalAlpha = 0.85;
      for (const [key, v] of cells) {
        const [ix, iy] = key.split(",").map(Number);
        ctx.fillStyle = heatColor(Math.sqrt(v / max));
        ctx.fillRect(X(ix * cell), Y((iy + 1) * cell), cell * scale + 0.5, cell * scale + 0.5);
      }
      ctx.globalAlpha = 1;
    }
    // tracks
    for (const tr of p.tracks) {
      if (tr.visible === false) continue;
      const col = tr.color || "#aab";
      if (p.trail !== "none") {
        ctx.strokeStyle = col; ctx.globalAlpha = tr.highlight ? 0.9 : 0.4; ctx.lineWidth = tr.highlight ? p.lineWidth + 1 : p.lineWidth;
        ctx.beginPath(); let started = false;
        for (const s of tr.samples) {
          if (p.trail === "until" && p.time !== null && s.t !== null && s.t > p.time) break;
          if (!inFloor(s.z)) { started = false; continue; }
          if (!started) { ctx.moveTo(X(s.x), Y(s.y)); started = true; } else ctx.lineTo(X(s.x), Y(s.y));
        }
        ctx.stroke(); ctx.globalAlpha = 1;
      }
      const first = tr.samples[0];
      if (first && inFloor(first.z) && tr.showSpawn !== false) { ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(X(first.x), Y(first.y), 4, 0, Math.PI * 2); ctx.stroke(); }
      const cur = p.time === null ? tr.samples[tr.samples.length - 1] : positionAt(tr.samples, p.time);
      const dead = tr.deathT !== undefined && tr.deathT !== null && p.time !== null && p.time >= tr.deathT;
      if (cur && inFloor(cur.z) && !dead) {
        ctx.fillStyle = col; ctx.beginPath(); ctx.arc(X(cur.x), Y(cur.y), tr.highlight ? 7 : 5, 0, Math.PI * 2); ctx.fill();
        if (tr.highlight) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(X(cur.x), Y(cur.y), 10, 0, Math.PI * 2); ctx.stroke(); }
        if (p.showNames) {
          ctx.fillStyle = "#fff"; ctx.font = "12px system-ui"; ctx.fillText(tr.label || "", X(cur.x) + 8, Y(cur.y) - 5);
          if (tr.sublabel) { ctx.fillStyle = "#aab"; ctx.font = "10px system-ui"; ctx.fillText(tr.sublabel, X(cur.x) + 8, Y(cur.y) + 7); }
        }
      }
    }
    // points
    for (const pt of p.points) {
      if (!inFloor(pt.z ?? 0)) continue;
      if (p.pointsFollowTime && p.time !== null && pt.t !== null && pt.t !== undefined && pt.t > p.time) continue;
      const x = X(pt.x), y = Y(pt.y), s = pt.size || 4;
      ctx.strokeStyle = ctx.fillStyle = pt.color || "#fff"; ctx.lineWidth = 2;
      if (pt.shape === "x") { ctx.beginPath(); ctx.moveTo(x - s, y - s); ctx.lineTo(x + s, y + s); ctx.moveTo(x + s, y - s); ctx.lineTo(x - s, y + s); ctx.stroke(); }
      else if (pt.shape === "square") { ctx.globalAlpha = pt.alpha ?? 0.85; ctx.fillRect(x - s / 2, y - s / 2, s, s); ctx.globalAlpha = 1; }
      else if (pt.shape === "ring") { ctx.beginPath(); ctx.arc(x, y, s, 0, Math.PI * 2); ctx.stroke(); }
      else if (pt.shape === "diamond") { ctx.beginPath(); ctx.moveTo(x, y - s); ctx.lineTo(x + s, y); ctx.lineTo(x, y + s); ctx.lineTo(x - s, y); ctx.closePath(); ctx.fill(); }
      else { ctx.globalAlpha = pt.alpha ?? 1; ctx.beginPath(); ctx.arc(x, y, s, 0, Math.PI * 2); ctx.fill(); ctx.globalAlpha = 1; }
      if (pt.label && p.showNames) { ctx.fillStyle = "#ddd"; ctx.font = "10px system-ui"; ctx.fillText(pt.label, x + s + 3, y + 3); }
    }
  };

  useEffect(() => {
    if (lastFit.current !== fitKey) { lastFit.current = fitKey; fit(); }
    draw();
  });
  useEffect(() => {
    const canvas = canvasRef.current, wrap = wrapRef.current;
    const ro = new ResizeObserver(() => { fit(); draw(); });
    ro.observe(wrap);
    const onWheel = (e) => {
      e.preventDefault();
      const r = canvas.getBoundingClientRect();
      const mx = e.clientX - r.left, my = e.clientY - r.top;
      const f = e.deltaY < 0 ? 1.15 : 1 / 1.15;
      const v = view.current;
      view.current = { scale: v.scale * f, ox: mx - (mx - v.ox) * f, oy: my - (my - v.oy) * f };
      draw();
    };
    const onDown = (e) => { drag.current = { x: e.clientX, y: e.clientY, ox: view.current.ox, oy: view.current.oy, moved: false }; };
    const onUp = (e) => {
      if (drag.current && !drag.current.moved && props.current.onClick && e.target === canvas) {
        const r = canvas.getBoundingClientRect();
        const { scale, ox, oy } = view.current;
        props.current.onClick((e.clientX - r.left - ox) / scale, (oy - (e.clientY - r.top)) / scale);
      }
      drag.current = null;
    };
    const onMove = (e) => {
      const r = canvas.getBoundingClientRect();
      const mx = e.clientX - r.left, my = e.clientY - r.top;
      if (drag.current) {
        const dx = e.clientX - drag.current.x, dy = e.clientY - drag.current.y;
        if (Math.abs(dx) + Math.abs(dy) > 2) drag.current.moved = true;
        view.current = { ...view.current, ox: drag.current.ox + dx, oy: drag.current.oy + dy };
        draw();
        return;
      }
      const tip = tipRef.current;
      const p = props.current;
      const { scale, ox, oy } = view.current;
      const wx = (mx - ox) / scale, wy = (oy - my) / scale;
      let hit = null;
      for (const pt of p.points) {
        if (p.pointsFollowTime && p.time !== null && pt.t !== null && pt.t !== undefined && pt.t > p.time) continue;
        if (p.floor && !p.floor(pt.z ?? 0)) continue;
        if (Math.hypot(pt.x - wx, pt.y - wy) * scale < 7 && pt.tip) { hit = pt.tip; break; }
      }
      if (!hit) for (const tr of p.tracks) {
        if (tr.visible === false) continue;
        const cur = p.time === null ? tr.samples[tr.samples.length - 1] : positionAt(tr.samples, p.time);
        if (cur && Math.hypot(cur.x - wx, cur.y - wy) * scale < 9) { hit = `${tr.label || ""} (${tr.sublabel || ""}) x ${cur.x.toFixed(1)} y ${cur.y.toFixed(1)} z ${cur.z.toFixed(1)}`; break; }
      }
      if (!hit && p.onPick) hit = p.onPick(wx, wy);
      if (hit) { tip.style.display = "block"; tip.textContent = hit; tip.style.left = mx + 14 + "px"; tip.style.top = my + 14 + "px"; }
      else tip.style.display = "none";
    };
    const onLeave = () => { tipRef.current.style.display = "none"; drag.current = null; };
    const onDbl = () => { fit(); draw(); };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    canvas.addEventListener("mousedown", onDown);
    window.addEventListener("mouseup", onUp);
    canvas.addEventListener("mousemove", onMove);
    canvas.addEventListener("mouseleave", onLeave);
    canvas.addEventListener("dblclick", onDbl);
    return () => {
      ro.disconnect();
      canvas.removeEventListener("wheel", onWheel); canvas.removeEventListener("mousedown", onDown); window.removeEventListener("mouseup", onUp);
      canvas.removeEventListener("mousemove", onMove); canvas.removeEventListener("mouseleave", onLeave); canvas.removeEventListener("dblclick", onDbl);
    };
  }, []);
  useEffect(() => {
    if (!api) return;
    api.current = {
      fit: () => { fit(); draw(); },
      screenshot: (name = "map.png") => {
        const canvas = canvasRef.current;
        const a = document.createElement("a");
        a.href = canvas.toDataURL("image/png");
        a.download = name;
        a.click();
      },
      fullscreen: () => { const el = wrapRef.current; if (document.fullscreenElement) document.exitFullscreen(); else el.requestFullscreen && el.requestFullscreen(); },
      worldAt: (clientX, clientY) => {
        const r = canvasRef.current.getBoundingClientRect();
        const { scale, ox, oy } = view.current;
        return { x: (clientX - r.left - ox) / scale, y: (oy - (clientY - r.top)) / scale };
      },
    };
  });
  return html`<div class="map-wrap" ref=${wrapRef} style=${`height:${height}px`}>
    <canvas ref=${canvasRef}></canvas>
    <div class="map-tip" ref=${tipRef}></div>
    ${legend ? html`<div class="map-legend">${legend}</div>` : null}
  </div>`;
}

// Images of one map for an absolute z (number, list of numbers, or null = every level):
// an image without a z range always applies; one with a range applies when any z falls in it.
export function imagesFor(all, mapName, zAbs = null) {
  const zs = zAbs === null || zAbs === undefined ? null : Array.isArray(zAbs) ? zAbs : [zAbs];
  return (all || []).filter((im) => im.calibrated && im.map && mapName && im.map.toLowerCase() === mapName.toLowerCase())
    .filter((im) => !zs || im.z_min === undefined || im.z_max === undefined || zs.some((z) => z >= im.z_min - 0.01 && z <= im.z_max + 0.01));
}
