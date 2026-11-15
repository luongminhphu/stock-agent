// escape.js — the only sanctioned way to build HTML strings from data.
// `html` escapes every interpolation unless it is a SafeHtml produced by `html`/`raw`.

const MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => MAP[c]);
}

export class SafeHtml {
  constructor(value) { this.value = value; }
  toString() { return this.value; }
}

/** Trusted markup only (constants written in source code). Never pass API data. */
export function raw(markup) { return new SafeHtml(String(markup)); }

function part(v) {
  if (v instanceof SafeHtml) return v.value;
  if (Array.isArray(v)) return v.map(part).join('');
  if (v === null || v === undefined || v === false) return '';
  return esc(v);
}

/** Tagged template: html`<b>${name}</b>` → SafeHtml with every ${…} escaped. */
export function html(strings, ...values) {
  let out = strings[0];
  for (let i = 0; i < values.length; i++) out += part(values[i]) + strings[i + 1];
  return new SafeHtml(out);
}

/** Render SafeHtml into an element (the only innerHTML sink in the app). */
export function render(el, content) {
  if (!(content instanceof SafeHtml)) throw new TypeError('render() needs html`` output');
  el.innerHTML = content.value;
}
