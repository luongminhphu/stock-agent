// charts/rrg.js — Relative Rotation Graph as a calm scatter: one neutral ink, every point
// labelled directly with its ticker, quadrant names written in the corners. No categorical
// palette, so meaning never depends on colour (a table alternative sits next to it).
import { FONT, autoRender, linear, svgEl, token } from './core.js';

const CORNERS = [
  ['Improving', 'start', 'top-left'], ['Leading', 'end', 'top-right'],
  ['Lagging', 'start', 'bottom-left'], ['Weakening', 'end', 'bottom-right'],
];

export function rrgChart(host, { points, label = 'Biểu đồ xoay vòng so với VN-Index', height = 320 }) {
  const draw = () => {
    const W = host.clientWidth || 560, H = height;
    const pad = { l: 40, r: 16, t: 16, b: 32 };
    const xs = points.map((p) => p.rs_ratio), ys = points.map((p) => p.rs_momentum);
    const span = (vals) => Math.max(2, ...vals.map((v) => Math.abs(v - 100))) * 1.15;
    const sx = span(xs), sy = span(ys);
    const x = linear(100 - sx, 100 + sx, pad.l, W - pad.r);
    const y = linear(100 - sy, 100 + sy, H - pad.b, pad.t);
    const ink = token(host, '--chart-ink'), muted = token(host, '--text-muted'), grid = token(host, '--graphic');
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, role: 'img', 'aria-label': label });
    svgEl('line', { x1: x(100), x2: x(100), y1: pad.t, y2: H - pad.b, stroke: grid }, svg);
    svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(100), y2: y(100), stroke: grid }, svg);
    for (const [text, anchor, pos] of CORNERS) {
      const left = pos.endsWith('left');
      const top = pos.startsWith('top');
      svgEl('text', { x: left ? pad.l + 6 : W - pad.r - 6, y: top ? pad.t + FONT : H - pad.b - 6, 'text-anchor': anchor,
        fill: muted, 'font-size': FONT }, svg).textContent = text;
    }
    svgEl('text', { x: W - pad.r, y: H - 8, 'text-anchor': 'end', fill: muted, 'font-size': FONT }, svg).textContent = 'RS-Ratio →';
    // y-axis title runs vertically along the left edge, clear of the corner labels
    svgEl('text', { x: 14, y: (pad.t + H - pad.b) / 2, 'text-anchor': 'middle', fill: muted, 'font-size': FONT,
      transform: `rotate(-90 14 ${(pad.t + H - pad.b) / 2})` }, svg).textContent = 'RS-Momentum →';
    for (const p of points) {
      svgEl('circle', { cx: x(p.rs_ratio), cy: y(p.rs_momentum), r: 4, fill: ink }, svg);
      svgEl('text', { x: x(p.rs_ratio) + 7, y: y(p.rs_momentum) + 4, fill: token(host, '--text'), 'font-size': FONT, 'font-weight': 600,
        stroke: token(host, '--surface'), 'stroke-width': 3, 'paint-order': 'stroke' }, svg).textContent = p.ticker;
    }
    host.replaceChildren(svg);
  };
  return autoRender(host, draw);
}
