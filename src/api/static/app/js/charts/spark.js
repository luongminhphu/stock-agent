// charts/spark.js — 96×28 sparkline, decorative (value is always shown as text nearby).
import { linear, svgEl, token } from './core.js';

export function sparkline(host, values) {
  const W = 96, H = 28;
  const lo = Math.min(...values), hi = Math.max(...values);
  const x = linear(0, Math.max(1, values.length - 1), 0, W);
  const y = linear(lo, hi === lo ? lo + 1 : hi, H - 2, 2);
  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, 'aria-hidden': 'true' });
  svgEl('path', { d: values.map((v, i) => `${i ? 'L' : 'M'}${x(i)},${y(v)}`).join(''), fill: 'none', stroke: token(host, '--chart-ink'), 'stroke-width': 1.5 }, svg);
  host.replaceChildren(svg);
}
