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

/** Re-render on resize and on colour-scheme change, at most once per frame. Returns a disposer. */
export function autoRender(host, draw) {
  let frame = 0;
  const schedule = () => {
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; draw(); });
  };
  draw();
  const ro = new ResizeObserver(schedule);
  ro.observe(host);
  const mq = matchMedia('(prefers-color-scheme: dark)');
  const meta = document.querySelector('meta[name="color-scheme"]');
  const mo = meta ? new MutationObserver(schedule) : null;
  mo?.observe(meta, { attributes: true });
  mq.addEventListener('change', schedule);
  return () => {
    cancelAnimationFrame(frame);
    ro.disconnect(); mo?.disconnect(); mq.removeEventListener('change', schedule);
  };
}

/** Smallest text in any chart (MASTER §2: 12px floor, SVG included). */
export const FONT = 12;

export const axisLabel = (v) => fmtPrice(Math.round(v / 500) * 500);

/** About `count` round tick values covering [lo, hi] (1·2·2.5·5 steps). Pure. */
export function niceTicks(lo, hi, count = 4) {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [];
  if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / Math.max(1, count);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw * (1 - 1e-9));
  const out = [];
  for (let v = Math.floor(lo / step + 1e-9) * step; v < hi + step * 0.999; v += step) out.push(Math.round(v / step) * step);
  return out;
}
