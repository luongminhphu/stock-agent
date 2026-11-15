// charts/price.js — close-price line with plan levels (stop/target/cost) and a crosshair.
// The crosshair works with pointer (hover, tap, horizontal drag) and keyboard: the host is
// focusable, ← → move one session, PageUp/PageDown ten, Home/End jump to the ends, Esc hides.
// Keyboard moves are announced through a polite live region inside the host.
import { FONT, autoRender, axisLabel, linear, svgEl, token } from './core.js';
import { fmtDate, fmtPrice } from '../core/format.js';

const KEYS = { ArrowLeft: -1, ArrowRight: 1, PageUp: -10, PageDown: 10 };

/**
 * @param {HTMLElement} host
 * @param {{bars: {date: string, close: number}[], levels?: {value:number,label:string,tone:'up'|'down'|'text-muted'}[], label?: string, height?: number}} opts
 */
export function priceChart(host, { bars, levels = [], label = 'Biểu đồ giá', height = 240 }) {
  host.classList.add('chart');
  host.tabIndex = 0;
  host.setAttribute('role', 'group');
  host.setAttribute('aria-label', `${label}. Dùng phím mũi tên để xem giá từng phiên.`);
  const live = document.createElement('div');
  live.className = 'sr-only';
  live.setAttribute('aria-live', 'polite');

  let index = null; // selected session, kept across redraws
  let show = () => {};
  let hide = () => {};

  const draw = () => {
    const W = host.clientWidth || 640, H = height;
    const pad = { t: 10, r: 68, b: 22, l: 8 };
    const closes = bars.map((b) => b.close);
    const all = closes.concat(levels.map((l) => l.value));
    const lo = Math.min(...all) * 0.985, hi = Math.max(...all) * 1.015;
    const x = linear(0, Math.max(1, bars.length - 1), pad.l, W - pad.r);
    const y = linear(lo, hi, H - pad.b, pad.t);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, 'aria-hidden': 'true' });
    const grid = token(host, '--chart-grid'), ink = token(host, '--chart-ink'), muted = token(host, '--text-muted');
    for (let k = 0; k <= 3; k++) {
      const v = lo + ((hi - lo) * k) / 3;
      svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(v), y2: y(v), stroke: grid }, svg);
      svgEl('text', { x: W - pad.r + 6, y: y(v) + 4, fill: muted, 'font-size': FONT, class: 'num' }, svg).textContent = axisLabel(v);
    }
    const d = closes.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    svgEl('path', { d: `${d}L${x(bars.length - 1)},${H - pad.b}L${x(0)},${H - pad.b}Z`, fill: ink, 'fill-opacity': 0.07 }, svg);
    svgEl('path', { d, fill: 'none', stroke: ink, 'stroke-width': 2, 'stroke-linejoin': 'round' }, svg);
    for (const l of levels) {
      const c = token(host, `--${l.tone}`) || muted;
      svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(l.value), y2: y(l.value), stroke: c, 'stroke-dasharray': '4 4' }, svg);
      svgEl('text', { x: pad.l + 4, y: y(l.value) - 5, fill: c, 'font-size': FONT, 'font-weight': 600,
        stroke: token(host, '--surface'), 'stroke-width': 4, 'paint-order': 'stroke' }, svg).textContent = `${l.label} ${fmtPrice(l.value)}`;
    }
    const cross = svgEl('line', { y1: pad.t, y2: H - pad.b, stroke: muted, visibility: 'hidden' }, svg);
    const dot = svgEl('circle', { r: 4, fill: ink, visibility: 'hidden' }, svg);
    const tip = document.createElement('div');
    tip.className = 'chart-tip';
    tip.hidden = true;

    show = (i) => {
      index = Math.max(0, Math.min(bars.length - 1, i));
      const cx = x(index), cy = y(bars[index].close);
      cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.setAttribute('visibility', 'visible');
      dot.setAttribute('cx', cx); dot.setAttribute('cy', cy); dot.setAttribute('visibility', 'visible');
      tip.hidden = false;
      tip.textContent = `${fmtDate(bars[index].date)} · ${fmtPrice(bars[index].close)}`;
      const r = svg.getBoundingClientRect();
      tip.style.left = `${Math.min(r.width - 150, Math.max(0, (cx / W) * r.width - 60))}px`;
      return tip.textContent;
    };
    hide = () => {
      cross.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); tip.hidden = true;
    };
    const fromPointer = (e) => {
      const r = svg.getBoundingClientRect();
      const step = (W - pad.l - pad.r) / Math.max(1, bars.length - 1);
      show(Math.round((((e.clientX - r.left) / r.width) * W - pad.l) / step));
    };
    svg.addEventListener('pointermove', fromPointer);
    svg.addEventListener('pointerdown', fromPointer);
    svg.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse') hide(); });
    host.replaceChildren(svg, tip, live);
    if (index !== null && host.contains(document.activeElement)) show(index);
  };

  const onKey = (e) => {
    let next = null;
    if (e.key in KEYS) next = (index ?? bars.length - 1) + (index === null ? 0 : KEYS[e.key]);
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = bars.length - 1;
    else if (e.key === 'Escape' && index !== null) { hide(); index = null; e.preventDefault(); return; }
    if (next === null) return;
    e.preventDefault();
    live.textContent = show(next);
  };
  const onBlur = () => { hide(); index = null; };
  host.addEventListener('keydown', onKey);
  host.addEventListener('blur', onBlur);

  const dispose = autoRender(host, draw);
  return () => {
    dispose();
    host.removeEventListener('keydown', onKey);
    host.removeEventListener('blur', onBlur);
  };
}
