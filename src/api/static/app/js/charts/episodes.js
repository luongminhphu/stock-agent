// charts/episodes.js — one mark per precedent episode on a shared % axis.
// Profit = filled circle (--up), loss = outlined diamond (--down): shape AND colour.
import { autoRender, linear, svgEl, token } from './core.js';

export function episodesChart(host, { returns, height = 100, label = 'Kết quả từng đợt tiền lệ' }) {
  const draw = () => {
    const vals = returns.map((r) => r * 100).sort((a, b) => a - b);
    const W = host.clientWidth || 480, H = height;
    const pad = { l: 12, r: 12, t: 12, b: 24 };
    const lo = Math.min(-20, ...vals) - 2, hi = Math.max(20, ...vals) + 2;
    const x = linear(lo, hi, pad.l, W - pad.r);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, role: 'img', 'aria-label': label });
    const muted = token(host, '--text-muted'), grid = token(host, '--chart-grid');
    for (const t of [-20, -10, 0, 10, 20]) {
      svgEl('line', { x1: x(t), x2: x(t), y1: pad.t - 4, y2: H - pad.b + 4, stroke: t ? grid : muted, 'stroke-dasharray': t ? '2 3' : '' }, svg);
      svgEl('text', { x: x(t), y: H - 6, fill: muted, 'font-size': 11, 'text-anchor': 'middle' }, svg).textContent =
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
    if (vals.length) {
      const med = vals[Math.floor(vals.length / 2)];
      svgEl('line', { x1: x(med), x2: x(med), y1: pad.t - 6, y2: H - pad.b, stroke: token(host, '--chart-ink'), 'stroke-width': 2 }, svg);
      svgEl('text', { x: x(med) + 4, y: pad.t + 2, fill: token(host, '--text'), 'font-size': 11 }, svg).textContent = 'trung vị';
    }
    host.replaceChildren(svg);
  };
  return autoRender(host, draw);
}
