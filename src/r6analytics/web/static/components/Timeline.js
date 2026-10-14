import { html, useEffect, useRef, useState } from "../vendor/preact-htm-standalone.module.js";
import { ACTION_CLOCK, clockLabel, elapsedLabel, EVENT_COLOR, EVENT_LABEL } from "../lib/util.js";

const SPEEDS = [0.5, 1, 2, 4, 8];

// t: seconds since action start; markers: [{t, type, label}]
export function Timeline({ t, min = -45, max = 180, onChange, markers = [], estimated = true, extraControls }) {
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const raf = useRef(null);
  const tRef = useRef(t);
  tRef.current = t;
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    const step = (now) => {
      const dt = ((now - last) / 1000) * speed;
      last = now;
      const next = Math.min(max, tRef.current + dt);
      onChange(next);
      if (next >= max) { setPlaying(false); return; }
      raf.current = requestAnimationFrame(step);
    };
    raf.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf.current);
  }, [playing, speed, max]);
  useEffect(() => {
    const onKey = (e) => {
      if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      if (e.code === "Space") { e.preventDefault(); setPlaying((p) => !p); }
      else if (e.key === "ArrowRight") { e.preventDefault(); onChange(Math.min(max, tRef.current + (e.shiftKey ? 5 : 1))); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); onChange(Math.max(min, tRef.current - (e.shiftKey ? 5 : 1))); }
      else if (e.key === "Home") onChange(min);
      else if (e.key === "End") onChange(max);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [min, max]);
  const span = Math.max(1, max - min);
  const pos = (v) => `${((v - min) / span) * 100}%`;
  const phases = [
    { a: min, b: Math.min(max, 0), color: "#2a3140", label: "Vorbereitung" },
    { a: 0, b: Math.min(max, ACTION_CLOCK), color: "#5a3a2b", label: "Aktion" },
    ...(max > ACTION_CLOCK ? [{ a: ACTION_CLOCK, b: max, color: "#24435a", label: "Post-Plant" }] : []),
  ].filter((p) => p.b > p.a);
  const types = [...new Set(markers.map((m) => m.type))];
  return html`<div class="timeline">
    <div class="controls">
      <button class="btn" onClick=${() => onChange(min)} title="Anfang (Home)">⏮</button>
      <button class="btn" onClick=${() => onChange(Math.max(min, t - 5))} title="−5 s (Shift+←)">−5 s</button>
      <button class="btn primary" style="min-width:48px" onClick=${() => setPlaying(!playing)} title="Leertaste">${playing ? "❚❚" : "▶"}</button>
      <button class="btn" onClick=${() => onChange(Math.min(max, t + 5))} title="+5 s (Shift+→)">+5 s</button>
      <button class="btn" onClick=${() => onChange(max)} title="Ende (End)">⏭</button>
      <select class="input" value=${speed} onChange=${(e) => setSpeed(+e.target.value)} title="Geschwindigkeit">${SPEEDS.map((s) => html`<option value=${s}>${s}×</option>`)}</select>
      <span class="clock">${estimated ? "~" : ""}${clockLabel(t)} <span class="faint">(t ${elapsedLabel(t)})</span></span>
      ${extraControls}
    </div>
    <div class="track">
      <div class="marks">${markers.filter((m) => m.t !== null && m.t !== undefined).map((m, i) => html`<i key=${i} class="mark" title=${`${clockLabel(m.t)} ${EVENT_LABEL[m.type] || m.type} ${m.label || ""}`} style=${`left:${pos(m.t)};background:${EVENT_COLOR[m.type] || "#fff"}`}></i>`)}</div>
      <input type="range" min=${min} max=${max} step="0.5" value=${t} onInput=${(e) => { setPlaying(false); onChange(+e.target.value); }} />
      <div class="phases">${phases.map((p) => html`<i key=${p.label} title=${p.label} style=${`width:${((p.b - p.a) / span) * 100}%;background:${p.color}`}></i>`)}</div>
    </div>
    <div class="legend">
      ${phases.map((p) => html`<span key=${p.label}><span class="dot" style=${`background:${p.color}`}></span>${p.label}</span>`)}
      ${types.map((ty) => html`<span key=${ty}><span class="dot" style=${`background:${EVENT_COLOR[ty] || "#fff"}`}></span>${EVENT_LABEL[ty] || ty}</span>`)}
      <span>Tasten: <kbd>Leertaste</kbd> Play, <kbd>←</kbd><kbd>→</kbd> 1 s, <kbd>Shift</kbd> 5 s</span>
    </div>
  </div>`;
}
