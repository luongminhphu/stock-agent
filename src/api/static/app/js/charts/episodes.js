// charts/episodes.js — one mark per precedent episode on a shared % axis (dot plot / beeswarm;
// no box plot because many tickers have < 20 episodes). Profit = filled circle (--up),
// loss = outlined diamond (--down): shape AND colour. The median comes from the API
// (readmodel) — it is never recomputed here.
import { FONT, autoRender, linear, svgEl, token } from './core.js';

/**
 * @param {HTMLElement} host
 * @param {{returns: number[], median?: number|null, height?: number, label?: string}} opts  ratios (0.07 = +7%)
 */
export function episodesChart(host, { returns, median = null, height = 104, label = 'Kết quả từng đợt Base rate' }) {
  const draw = () => {
    const vals = returns.map((r) => r * 100).sort((a, b) => a - b);
    const W = host.clientWidth || 480, H = height;
    const pad = { l: 16, r: 16, t: 16, b: 24 };
    const lo = Math.min(-20, ...vals) - 2, hi = Math.max(20, ...vals) + 2;
    const x = linear(lo, hi, pad.l, W - pad.r);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, role: 'img', 'aria-label': label });
    const muted = token(host, '--text-muted'), grid = token(host, '--chart-grid');
    for (const t of [-20, -10, 0, 10, 20]) {
      svgEl('line', { x1: x(t), x2: x(t), y1: pad.t - 4, y2: H - pad.b + 4, stroke: t ? grid : muted, 'stroke-dasharray': t ? '2 3' : '' }, svg);
      svgEl('text', { x: x(t), y: H - 4, fill: muted, 'font-size': FONT, 'text-anchor': 'middle' }, svg).textContent =
        `${t > 0 ? '+' : t < 0 ? '−' : ''}${Math.abs(t)}%`;
    }
    const stacks = {};
    for (const v of vals) {
      const b = Math.round(v / 2.5);
      stacks[b] = (stacks[b] || 0) + 1;
      const cy = H - pad.b - 8 - (stacks[b] - 1) * 12;
      if (v >= 0) svgEl('circle', { cx: x(v), cy, r: 5, fill: token(host, '--up') }, svg);
      else svgEl('rect', { x: x(v) - 4.5, y: cy - 4.5, width: 9, height: 9, rx: 1.5, fill: 'none', stroke: token(host, '--down'), 'stroke-width': 2, transform: `rotate(45 ${x(v)} ${cy})` }, svg);
    }
    if (median !== null && median !== undefined) {
      const m = x(median * 100);
      svgEl('line', { x1: m, x2: m, y1: pad.t - 6, y2: H - pad.b, stroke: token(host, '--chart-ink'), 'stroke-width': 2 }, svg);
      svgEl('text', { x: m + 4, y: pad.t, fill: token(host, '--text'), 'font-size': FONT }, svg).textContent = 'trung vị';
    }
    host.replaceChildren(svg);
  };
  return autoRender(host, draw);
}
