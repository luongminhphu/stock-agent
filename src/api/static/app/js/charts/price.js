// charts/price.js — close-price line with plan levels (stop/target/cost) and a crosshair.
import { autoRender, axisLabel, linear, svgEl, token } from './core.js';
import { fmtDate, fmtPrice } from '../core/format.js';

/**
 * @param {HTMLElement} host
 * @param {{bars: {date: string, close: number}[], levels?: {value:number,label:string,tone:'up'|'down'|'text-muted'}[], label?: string, height?: number}} opts
 */
export function priceChart(host, { bars, levels = [], label = 'Biểu đồ giá', height = 240 }) {
  host.style.position = 'relative';
  const draw = () => {
    const W = host.clientWidth || 640, H = height;
    const pad = { t: 10, r: 64, b: 22, l: 8 };
    const closes = bars.map((b) => b.close);
    const all = closes.concat(levels.map((l) => l.value));
    const lo = Math.min(...all) * 0.985, hi = Math.max(...all) * 1.015;
    const x = linear(0, Math.max(1, bars.length - 1), pad.l, W - pad.r);
    const y = linear(lo, hi, H - pad.b, pad.t);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, role: 'img', 'aria-label': label });
    const grid = token(host, '--chart-grid'), ink = token(host, '--chart-ink'), muted = token(host, '--text-muted');
    for (let k = 0; k <= 3; k++) {
      const v = lo + ((hi - lo) * k) / 3;
      svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(v), y2: y(v), stroke: grid }, svg);
      svgEl('text', { x: W - pad.r + 6, y: y(v) + 4, fill: muted, 'font-size': 11, class: 'num' }, svg).textContent = axisLabel(v);
    }
    const d = closes.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    svgEl('path', { d: `${d}L${x(bars.length - 1)},${H - pad.b}L${x(0)},${H - pad.b}Z`, fill: ink, 'fill-opacity': 0.07 }, svg);
    svgEl('path', { d, fill: 'none', stroke: ink, 'stroke-width': 2, 'stroke-linejoin': 'round' }, svg);
    for (const l of levels) {
      const c = token(host, `--${l.tone}`) || muted;
      svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(l.value), y2: y(l.value), stroke: c, 'stroke-dasharray': '4 4' }, svg);
      svgEl('text', { x: pad.l + 4, y: y(l.value) - 5, fill: c, 'font-size': 11, 'font-weight': 600,
        stroke: token(host, '--surface'), 'stroke-width': 4, 'paint-order': 'stroke' }, svg).textContent = `${l.label} ${fmtPrice(l.value)}`;
    }
    const cross = svgEl('line', { y1: pad.t, y2: H - pad.b, stroke: muted, visibility: 'hidden' }, svg);
    const tip = document.createElement('div');
    tip.className = 'chart-tip';
    tip.hidden = true;
    svg.addEventListener('pointermove', (e) => {
      const r = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(bars.length - 1, Math.round((((e.clientX - r.left) / r.width) * W - pad.l) / ((W - pad.l - pad.r) / Math.max(1, bars.length - 1)))));
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
      tip.hidden = false;
      tip.textContent = `${fmtDate(bars[i].date)} · ${fmtPrice(bars[i].close)}`;
      tip.style.left = `${Math.min(r.width - 150, Math.max(0, (x(i) / W) * r.width - 60))}px`;
    });
    svg.addEventListener('pointerleave', () => { cross.setAttribute('visibility', 'hidden'); tip.hidden = true; });
    host.replaceChildren(svg, tip);
  };
  return autoRender(host, draw);
}
