// charts/core.js — tiny SVG helpers shared by every chart. Colours come from CSS
// custom properties so light/dark and future token changes need no chart code.
import { fmtPrice } from '../core/format.js';

export const NS = 'http://www.w3.org/2000/svg';

export function svgEl(tag, attrs, parent) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}

export const token = (el, name) => getComputedStyle(el).getPropertyValue(name).trim();

export function linear(d0, d1, r0, r1) {
  const k = d1 === d0 ? 0 : (r1 - r0) / (d1 - d0);
  return (v) => r0 + (v - d0) * k;
}

/** Re-render on resize and on colour-scheme change. Returns a disposer. */
export function autoRender(host, draw) {
  draw();
  const ro = new ResizeObserver(() => draw());
  ro.observe(host);
  const mq = matchMedia('(prefers-color-scheme: dark)');
  const meta = document.querySelector('meta[name="color-scheme"]');
  const mo = meta ? new MutationObserver(draw) : null;
  mo?.observe(meta, { attributes: true });
  mq.addEventListener('change', draw);
  return () => { ro.disconnect(); mo?.disconnect(); mq.removeEventListener('change', draw); };
}

export const axisLabel = (v) => fmtPrice(Math.round(v / 500) * 500);
