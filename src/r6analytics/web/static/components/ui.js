import { html, useEffect, useMemo, useState } from "../vendor/preact-htm-standalone.module.js";
import { fmt, SIDE_LABEL } from "../lib/util.js";

export function Card({ title, hint, actions, children, className = "", style }) {
  return html`<section class=${"card " + className} style=${style}>
    ${title ? html`<h2><span>${title} ${hint ? html`<span class="hint">· ${hint}</span>` : null}</span>${actions ? html`<span class="row">${actions}</span>` : null}</h2>` : null}
    ${children}
  </section>`;
}

export function Stat({ label, value, sub, accent, title }) {
  return html`<div class=${"stat" + (accent ? " accent" : "")} title=${title}>
    <div class="label">${label}</div>
    <div class="value">${value}</div>
    ${sub ? html`<div class="sub">${sub}</div>` : null}
  </div>`;
}

export function Empty({ title, text, action }) {
  return html`<div class="empty"><h3>${title}</h3><div>${text}</div>${action ? html`<div style="margin-top:12px">${action}</div>` : null}</div>`;
}

export function Spinner() { return html`<span class="spinner"></span>`; }
export function Loading({ text = "loading …" }) { return html`<div class="loading"><${Spinner} /> ${text}</div>`; }

export function ErrorBox({ error, retry }) {
  const message = error && error.message ? error.message : String(error);
  return html`<div class="note-box bad">Error: ${message} ${retry ? html`<button class="btn sm" onClick=${retry}>retry</button>` : null}</div>`;
}

export function Badge({ kind = "", children, title }) { return html`<span class=${"badge " + kind} title=${title}>${children}</span>`; }
export function SideBadge({ side }) {
  if (!side) return html`<${Badge}>?</${Badge}>`;
  return html`<${Badge} kind=${side.toLowerCase()}>${SIDE_LABEL[side] || side}</${Badge}>`;
}

export function Tabs({ tabs, active, onChange }) {
  return html`<div class="tabs">${tabs.map((t) => html`<button key=${t.id} class=${t.id === active ? "active" : ""} onClick=${() => onChange(t.id)}>${t.label}</button>`)}</div>`;
}

export function Progress({ value, max }) {
  const pct = max ? Math.min(100, Math.round((100 * value) / max)) : 0;
  return html`<div class="progress" title=${`${value} / ${max}`}><i style=${`width:${pct}%`}></i></div>`;
}

export function Select({ value, onChange, options, placeholder, style, disabled }) {
  return html`<select class="input" style=${style} disabled=${disabled} value=${value ?? ""} onChange=${(e) => onChange(e.target.value)}>
    ${placeholder ? html`<option value="">${placeholder}</option>` : null}
    ${options.map((o) => html`<option key=${o.value} value=${o.value}>${o.label}</option>`)}
  </select>`;
}

export function KeyValue({ items }) {
  return html`<dl class="kv">${items.map(([k, v], i) => html`<dt key=${i}>${k}</dt><dd>${v}</dd>`)}</dl>`;
}

// --- toasts (module-level store) ----------------------------------------------------
const listeners = new Set();
let toastId = 0;
export function toast(text, kind = "info", ms = 4500) {
  const item = { id: ++toastId, text, kind };
  listeners.forEach((fn) => fn(item));
  setTimeout(() => listeners.forEach((fn) => fn({ remove: item.id })), ms);
}
export function Toasts() {
  const [items, setItems] = useState([]);
  useEffect(() => {
    const fn = (msg) => setItems((list) => (msg.remove ? list.filter((t) => t.id !== msg.remove) : [...list, msg]));
    listeners.add(fn);
    return () => listeners.delete(fn);
  }, []);
  return html`<div class="toasts">${items.map((t) => html`<div key=${t.id} class=${"toast " + t.kind}>${t.text}</div>`)}</div>`;
}

// --- sortable, pageable table ----------------------------------------------------------
// columns: [{key, label, num, format(value,row), sortValue(row), width, title}]
export function Table({ columns, rows, pageSize = 25, initialSort, onRowClick, rowKey, selectedKey, emptyText = "no entries", dense }) {
  const [sort, setSort] = useState(initialSort || null);
  const [page, setPage] = useState(0);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    if (!col) return rows;
    const val = (row) => (col.sortValue ? col.sortValue(row) : row[col.key]);
    const dir = sort.dir === "desc" ? -1 : 1;
    return [...rows].sort((a, b) => {
      const va = val(a), vb = val(b);
      if (va === vb) return 0;
      if (va === null || va === undefined) return 1;
      if (vb === null || vb === undefined) return -1;
      if (typeof va === "number" && typeof vb === "number") return (va - vb) * dir;
      return String(va).localeCompare(String(vb), "en") * dir;
    });
  }, [rows, sort, columns]);
  const pages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const current = Math.min(page, pages - 1);
  const slice = sorted.slice(current * pageSize, current * pageSize + pageSize);
  const toggle = (key) => setSort((s) => (s && s.key === key ? (s.dir === "asc" ? { key, dir: "desc" } : null) : { key, dir: "asc" }));
  if (!rows.length) return html`<div class="muted small" style="padding:8px 0">${emptyText}</div>`;
  return html`<div class="table-wrap"><table class="tbl" style=${dense ? "font-size:12px" : ""}>
    <thead><tr>${columns.map((c, i) => html`<th key=${c.key + i} class=${(c.num ? "num " : "") + (sort && sort.key === c.key ? "sorted" : "")} style=${c.width ? `width:${c.width}` : ""} title=${c.title || ""} onClick=${() => toggle(c.key)}>${c.label}${sort && sort.key === c.key ? (sort.dir === "asc" ? " ▲" : " ▼") : ""}</th>`)}</tr></thead>
    <tbody>${slice.map((row, i) => {
      const key = rowKey ? rowKey(row) : i;
      return html`<tr key=${key} class=${(onRowClick ? "click " : "") + (selectedKey !== undefined && key === selectedKey ? "sel" : "")} onClick=${onRowClick ? () => onRowClick(row) : null}>
        ${columns.map((c, j) => html`<td key=${c.key + j} class=${c.num ? "num" : ""}>${c.format ? c.format(row[c.key], row) : (typeof row[c.key] === "number" ? fmt(row[c.key]) : (row[c.key] ?? "–"))}</td>`)}
      </tr>`;
    })}</tbody>
  </table>
  ${pages > 1 ? html`<div class="pager"><span>${sorted.length} rows</span><button class="btn sm" disabled=${current === 0} onClick=${() => setPage(current - 1)}>‹</button><span>page ${current + 1} / ${pages}</span><button class="btn sm" disabled=${current >= pages - 1} onClick=${() => setPage(current + 1)}>›</button></div>` : null}
  </div>`;
}

export function confirmDialog(text) {
  return window.confirm(text);
}
