import { html } from "../vendor/preact-htm-standalone.module.js";
import { fmt } from "../lib/util.js";

// Horizontal bars (HTML): items [{label, value, color, sub, title}]
export function Bars({ items, max, format = (v) => fmt(v), labelWidth = 150 }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value || 0));
  if (!items.length) return html`<div class="muted small">keine Daten</div>`;
  return html`<div class="bars">${items.map((it) => html`<div key=${it.label} title=${it.title || ""} style="display:grid;grid-template-columns:${labelWidth}px 1fr 70px;gap:8px;align-items:center;margin:3px 0;font-size:12px">
    <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${it.label}${it.sub ? html`<span class="faint"> ${it.sub}</span>` : null}</span>
    <span style="height:10px;background:var(--line);border-radius:5px;overflow:hidden"><i style=${`display:block;height:100%;width:${Math.max(0, Math.min(100, (100 * (it.value || 0)) / top))}%;background:${it.color || "var(--accent)"}`}></i></span>
    <span class="right mono">${format(it.value)}</span>
  </div>`)}</div>`;
}

// SVG line chart: series [{label, color, points:[[x,y],...]}], markers [{x, color, label}]
export function LineChart({ series, height = 180, xMin, xMax, yMin = 0, yMax, xFormat = (v) => fmt(v), yFormat = (v) => fmt(v), markers = [], xTicks = 6, yTicks = 4, xLabel, yLabel }) {
  const width = 640;
  const pad = { l: 46, r: 12, t: 10, b: 28 };
  const all = series.flatMap((s) => s.points);
  if (!all.length) return html`<div class="muted small">keine Daten</div>`;
  const x0 = xMin ?? Math.min(...all.map((p) => p[0]));
  const x1 = xMax ?? Math.max(...all.map((p) => p[0]));
  const y1 = yMax ?? Math.max(1e-9, ...all.map((p) => p[1]));
  const sx = (x) => pad.l + ((x - x0) / Math.max(1e-9, x1 - x0)) * (width - pad.l - pad.r);
  const sy = (y) => height - pad.b - ((y - yMin) / Math.max(1e-9, y1 - yMin)) * (height - pad.t - pad.b);
  const xs = Array.from({ length: xTicks + 1 }, (_, i) => x0 + ((x1 - x0) * i) / xTicks);
  const ys = Array.from({ length: yTicks + 1 }, (_, i) => yMin + ((y1 - yMin) * i) / yTicks);
  return html`<svg class="chart" viewBox=${`0 0 ${width} ${height}`} width="100%" height=${height} preserveAspectRatio="none" style="display:block">
    ${ys.map((y) => html`<g key=${y}><line class="grid" x1=${pad.l} x2=${width - pad.r} y1=${sy(y)} y2=${sy(y)} /><text x=${pad.l - 6} y=${sy(y) + 4} text-anchor="end">${yFormat(y)}</text></g>`)}
    ${xs.map((x) => html`<text key=${x} x=${sx(x)} y=${height - 8} text-anchor="middle">${xFormat(x)}</text>`)}
    <line class="axis" x1=${pad.l} x2=${pad.l} y1=${pad.t} y2=${height - pad.b} />
    <line class="axis" x1=${pad.l} x2=${width - pad.r} y1=${height - pad.b} y2=${height - pad.b} />
    ${markers.map((m, i) => html`<g key=${i}><line x1=${sx(m.x)} x2=${sx(m.x)} y1=${pad.t} y2=${height - pad.b} stroke=${m.color || "#ffcc4d"} stroke-dasharray="3 3" />${m.label ? html`<text x=${sx(m.x) + 3} y=${pad.t + 10} fill=${m.color}>${m.label}</text>` : null}</g>`)}
    ${series.map((s) => html`<polyline key=${s.label} fill="none" stroke=${s.color} stroke-width="2" points=${s.points.map((p) => `${sx(p[0])},${sy(p[1])}`).join(" ")} />`)}
    ${xLabel ? html`<text x=${width - pad.r} y=${height - 8} text-anchor="end" style="font-weight:600">${xLabel}</text>` : null}
    ${yLabel ? html`<text x=${pad.l + 4} y=${pad.t + 10} style="font-weight:600">${yLabel}</text>` : null}
  </svg>`;
}

export function Legend({ items }) {
  return html`<div class="row small muted" style="gap:14px">${items.map((it) => html`<span key=${it.label}><span class="dot" style=${`background:${it.color}`}></span>${it.label}</span>`)}</div>`;
}

// Vertical column chart for distributions: items [{label, value, color}]
export function Columns({ items, height = 120, format = (v) => fmt(v) }) {
  const max = Math.max(1, ...items.map((i) => i.value || 0));
  if (!items.length) return html`<div class="muted small">keine Daten</div>`;
  return html`<div style=${`display:flex;align-items:flex-end;gap:4px;height:${height}px`}>
    ${items.map((it) => html`<div key=${it.label} title=${`${it.label}: ${format(it.value)}`} style="flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;min-width:0">
      <span class="faint" style="font-size:10px">${format(it.value)}</span>
      <i style=${`display:block;width:100%;height:${Math.max(2, (100 * (it.value || 0)) / max)}%;background:${it.color || "var(--cyan)"};border-radius:3px 3px 0 0`}></i>
      <span class="faint" style="font-size:10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%">${it.label}</span>
    </div>`)}
  </div>`;
}
