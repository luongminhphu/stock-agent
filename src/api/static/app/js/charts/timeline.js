// charts/timeline.js — intraday series on an index axis (one step = one 5-minute scan, so
// nights and the lunch break take no space; day starts are marked and labelled "dd/mm").
// One or more stacked panels share the x axis, each with its own single y axis (never a
// second y scale in one panel). Also a small +/− bar chart for P&L per day.
// Both charts follow price.js: focusable host, ← → / PageUp PageDown / Home End move a
// crosshair, Esc hides, values read through a polite live region; pointer hover/tap/drag.
import { FONT, autoRender, linear, niceTicks, svgEl, token } from './core.js';

const KEYS = { ArrowLeft: -1, ArrowRight: 1, PageUp: -12, PageDown: 12 };
let uid = 0;

const HALO = (host) => ({ stroke: token(host, '--surface'), 'stroke-width': 4, 'paint-order': 'stroke', 'stroke-linejoin': 'round' });

/** Path through finite values; a null breaks the line. Pure (x, y are scales). */
export function linePath(values, x, y) {
  let d = '', pen = false;
  values.forEach((v, i) => {
    if (v === null || v === undefined || !Number.isFinite(v)) { pen = false; return; }
    d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
    pen = true;
  });
  return d;
}

/** Closed areas between each unbroken run of values and `base` (pixel y). Pure. */
export function areaPath(values, x, y, base) {
  let d = '', run = [];
  const flush = () => {
    if (run.length) d += `M${x(run[0][0]).toFixed(1)},${base.toFixed(1)}${run.map(([i, v]) => `L${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')}L${x(run[run.length - 1][0]).toFixed(1)},${base.toFixed(1)}Z`;
    run = [];
  };
  values.forEach((v, i) => { if (v === null || v === undefined || !Number.isFinite(v)) flush(); else run.push([i, v]); });
  flush();
  return d;
}

/** Shared cursor plumbing: focus, keys, live region, tooltip. `state.show(i)` returns the text read out. */
function cursorHost(host, label, hint) {
  host.classList.add('chart');
  host.tabIndex = 0;
  host.setAttribute('role', 'group');
  host.setAttribute('aria-label', `${label}. ${hint}`);
  const live = document.createElement('div');
  live.className = 'sr-only';
  live.setAttribute('aria-live', 'polite');
  const tip = document.createElement('div');
  tip.className = 'chart-tip chart-tip--multi';
  tip.hidden = true;
  const state = { index: null, count: 0, show: () => '', hide: () => {} };
  const onKey = (e) => {
    let next = null;
    const last = state.count - 1;
    if (e.key in KEYS) next = state.index === null ? last : state.index + KEYS[e.key];
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = last;
    else if (e.key === 'Escape' && state.index !== null) { state.hide(); state.index = null; e.preventDefault(); return; }
    if (next === null || last < 0) return;
    e.preventDefault();
    state.index = Math.max(0, Math.min(last, next));
    live.textContent = state.show(state.index);
  };
  const onBlur = () => { state.hide(); state.index = null; };
  host.addEventListener('keydown', onKey);
  host.addEventListener('blur', onBlur);
  /** Place the tooltip near pixel x of a viewBox `W` wide. */
  const place = (svg, cx, W) => {
    const r = svg.getBoundingClientRect();
    const w = tip.offsetWidth || 160;
    tip.style.left = `${Math.min(r.width - w, Math.max(0, (cx / W) * r.width - w / 2))}px`;
  };
  const pointer = (svg, toIndex) => {
    const move = (e) => {
      const r = svg.getBoundingClientRect();
      state.index = Math.max(0, Math.min(state.count - 1, toIndex((e.clientX - r.left) / r.width)));
      state.show(state.index);
    };
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerdown', move);
    svg.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse') { state.hide(); state.index = null; } });
  };
  const restore = () => { if (state.index !== null && host.contains(document.activeElement)) state.show(state.index); };
  const dispose = () => { host.removeEventListener('keydown', onKey); host.removeEventListener('blur', onBlur); };
  return { live, tip, state, place, pointer, restore, dispose };
}

function marker(svg, host, m, cx, cy) {
  const ring = { stroke: token(host, '--surface'), 'stroke-width': 2, 'paint-order': 'stroke' };
  if (m.kind === 'long' || m.kind === 'short') {
    // entry: triangle pointing at the price from below (Long) or above (Short)
    const up = m.kind === 'long';
    const tipY = up ? cy + 3 : cy - 3, baseY = up ? cy + 14 : cy - 14;
    svgEl('path', { d: `M${cx},${tipY}L${cx - 6.5},${baseY}L${cx + 6.5},${baseY}Z`, fill: token(host, '--chart-ink'), ...ring }, svg);
  } else if (m.kind === 'win') {
    svgEl('circle', { cx, cy, r: 5.5, fill: token(host, '--up'), ...ring }, svg);
  } else {
    svgEl('rect', { x: cx - 4.5, y: cy - 4.5, width: 9, height: 9, rx: 1.5, fill: token(host, '--surface'), stroke: token(host, '--down'),
      'stroke-width': 2, transform: `rotate(45 ${cx} ${cy})` }, svg);
  }
}

/**
 * @param {HTMLElement} host
 * @param {{
 *   times: number[], dayStarts: {i:number,label:string}[],
 *   panels: {height:number, fmt:(v:number)=>string, zero?:boolean, ticks?:number,
 *     series:{values:(number|null)[], color:string, width?:number, dash?:string, fill?:'split'|'down', label?:string}[],
 *     levels?:{value:number,label:string,tone:string}[], markers?:{i:number,value:number,kind:string}[], bands?:[number,number][]}[],
 *   label: string, tip: (i:number) => string,
 * }} opts
 */
export function timelineChart(host, { times, dayStarts = [], panels, label, tip: tipText }) {
  const c = cursorHost(host, label, 'Dùng phím mũi tên để xem từng mốc 5 phút, Home/End về đầu/cuối.');
  const n = times.length;
  const id = `tl${++uid}`;
  c.state.count = n;

  const draw = () => {
    const W = Math.max(280, host.clientWidth || 640);
    const narrow = W < 480;
    const pad = { l: 4, r: narrow ? 54 : 64, t: 10, b: 24, gap: 16 };
    const H = pad.t + panels.reduce((s, p) => s + p.height, 0) + pad.gap * (panels.length - 1) + pad.b;
    const x = linear(0, Math.max(1, n - 1), pad.l, W - pad.r);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, 'aria-hidden': 'true' });
    const grid = token(host, '--chart-grid'), muted = token(host, '--text-muted'), ink = token(host, '--chart-ink');

    // day starts: a faint vertical rule + "dd/mm" under the axis (thinned to fit)
    const room = Math.max(1, Math.floor((W - pad.l - pad.r) / 52));
    const every = Math.ceil(dayStarts.length / room);
    dayStarts.forEach((d, k) => {
      if (d.i > 0) svgEl('line', { x1: x(d.i) - 0.5, x2: x(d.i) - 0.5, y1: pad.t, y2: H - pad.b, stroke: muted, 'stroke-opacity': 0.35, 'stroke-dasharray': '2 4' }, svg);
      if (k % every === 0 && x(d.i) < W - pad.r - 30) {
        svgEl('text', { x: x(d.i) + 3, y: H - 6, fill: muted, 'font-size': FONT, class: 'num' }, svg).textContent = d.label;
      }
    });

    const scales = [];
    let top = pad.t;
    for (const p of panels) {
      const vals = p.series.flatMap((s) => s.values).filter((v) => v !== null && Number.isFinite(v))
        .concat((p.levels ?? []).map((l) => l.value), p.zero ? [0] : []);
      let lo = Math.min(...vals), hi = Math.max(...vals);
      if (!vals.length) { lo = 0; hi = 1; }
      const span = hi - lo || Math.abs(hi) * 0.01 || 1;
      lo -= span * 0.06; hi += span * 0.06;
      const ms = p.minSpan ?? 0; // keep a flat series from blowing up rounding noise
      if (hi - lo < ms) { const mid = (hi + lo) / 2; lo = mid - ms / 2; hi = mid + ms / 2; }
      if (p.zero && Math.max(...vals) <= 0) { hi = 0; lo = Math.min(lo, -ms); } // drawdown panel tops out at zero
      const ticks = niceTicks(lo, hi, p.ticks ?? 4).filter((v) => v >= lo && v <= hi);
      const y = linear(lo, hi, top + p.height, top);
      for (const v of ticks) {
        svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(v), y2: y(v), stroke: grid }, svg);
        svgEl('text', { x: W - pad.r + 6, y: y(v) + 4, fill: muted, 'font-size': FONT, class: 'num' }, svg).textContent = p.fmt(v);
      }
      for (const [a, b] of p.bands ?? []) {
        svgEl('rect', { x: x(a), y: top, width: Math.max(1, x(b) - x(a)), height: p.height, fill: ink, 'fill-opacity': 0.06 }, svg);
      }
      if (p.zero) svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(0), y2: y(0), stroke: muted, 'stroke-width': 1 }, svg);
      for (const [k, s] of p.series.entries()) {
        const color = token(host, s.color) || ink;
        if (s.fill === 'split') {
          const z = Math.min(top + p.height, Math.max(top, y(0)));
          const defs = svgEl('defs', {}, svg);
          const up = svgEl('clipPath', { id: `${id}-u${k}` }, defs);
          svgEl('rect', { x: 0, y: top, width: W, height: z - top }, up);
          const dn = svgEl('clipPath', { id: `${id}-d${k}` }, defs);
          svgEl('rect', { x: 0, y: z, width: W, height: top + p.height - z }, dn);
          const area = areaPath(s.values, x, y, z);
          svgEl('path', { d: area, fill: token(host, '--up'), 'fill-opacity': 0.12, 'clip-path': `url(#${id}-u${k})` }, svg);
          svgEl('path', { d: area, fill: token(host, '--down'), 'fill-opacity': 0.12, 'clip-path': `url(#${id}-d${k})` }, svg);
        } else if (s.fill === 'down') {
          svgEl('path', { d: areaPath(s.values, x, y, y(0)), fill: token(host, '--down'), 'fill-opacity': 0.16 }, svg);
        }
        svgEl('path', { d: linePath(s.values, x, y), fill: 'none', stroke: color, 'stroke-width': s.width ?? 2,
          'stroke-dasharray': s.dash ?? '', 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, svg);
      }
      for (const l of p.levels ?? []) {
        const col = token(host, `--${l.tone}`) || muted;
        svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(l.value), y2: y(l.value), stroke: col, 'stroke-width': 1.5, 'stroke-dasharray': '5 4' }, svg);
        svgEl('text', { x: pad.l + 6, y: y(l.value) - 5, fill: col, 'font-size': FONT, 'font-weight': 600, ...HALO(host) }, svg).textContent = l.label;
      }
      for (const m of p.markers ?? []) marker(svg, host, m, x(m.i), y(m.value));
      // direct labels at the right end of named series (≤ 2 per panel)
      const ends = p.series.filter((s) => s.label).map((s) => {
        let i = s.values.length - 1;
        while (i >= 0 && (s.values[i] === null || !Number.isFinite(s.values[i]))) i--;
        return i >= 0 ? { s, i, yy: y(s.values[i]) } : null;
      }).filter(Boolean).sort((a, b) => a.yy - b.yy);
      ends.forEach((e, k) => {
        const yy = k && e.yy - ends[k - 1].yy < 14 ? ends[k - 1].yy + 14 : e.yy;
        e.yy = yy;
        svgEl('text', { x: x(e.i) - 6, y: yy - 6, fill: token(host, '--text'), 'font-size': FONT, 'font-weight': 600, 'text-anchor': 'end', ...HALO(host) }, svg).textContent = e.s.label;
      });
      scales.push({ y, p });
      top += p.height + pad.gap;
    }

    const cross = svgEl('line', { y1: pad.t, y2: H - pad.b, stroke: muted, visibility: 'hidden' }, svg);
    const dots = scales.flatMap(({ y, p }) => p.series.map((s) => ({ y, s, el: svgEl('circle', { r: 4, fill: token(host, s.color) || ink,
      stroke: token(host, '--surface'), 'stroke-width': 2, visibility: 'hidden' }, svg) })));

    c.state.show = (i) => {
      const cx = x(i);
      cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.setAttribute('visibility', 'visible');
      for (const d of dots) {
        const v = d.s.values[i];
        if (v === null || v === undefined || !Number.isFinite(v)) { d.el.setAttribute('visibility', 'hidden'); continue; }
        d.el.setAttribute('cx', cx); d.el.setAttribute('cy', d.y(v)); d.el.setAttribute('visibility', 'visible');
      }
      c.tip.hidden = false;
      c.tip.textContent = tipText(i);
      c.place(svg, cx, W);
      return c.tip.textContent.replace(/\n/g, '. ');
    };
    c.state.hide = () => {
      cross.setAttribute('visibility', 'hidden'); c.tip.hidden = true;
      for (const d of dots) d.el.setAttribute('visibility', 'hidden');
    };
    c.pointer(svg, (f) => Math.round(((f * W - pad.l) / (W - pad.l - pad.r)) * Math.max(1, n - 1)));
    host.replaceChildren(svg, c.tip, c.live);
    c.restore();
  };

  const dispose = autoRender(host, draw);
  return () => { dispose(); c.dispose(); };
}

/**
 * Vertical +/− bars around a zero line (profit = filled --up, loss = outlined --down: shape and colour).
 * @param {HTMLElement} host
 * @param {{items:{label:string, value:number}[], fmt:(v:number)=>string, label:string, tip:(i:number)=>string, height?:number}} opts
 */
export function barsChart(host, { items, fmt, label, tip: tipText, height = 180 }) {
  const c = cursorHost(host, label, 'Dùng phím mũi tên để xem từng ngày.');
  c.state.count = items.length;
  const draw = () => {
    const W = Math.max(280, host.clientWidth || 480), H = height;
    const pad = { l: 4, r: W < 480 ? 54 : 64, t: 10, b: 24 };
    const vals = items.map((d) => d.value).concat(0);
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const span = hi - lo || 1;
    if (lo < 0) lo -= span * 0.08;
    if (hi > 0) hi += span * 0.08;
    const ticks = niceTicks(lo, hi, 4).filter((v) => v >= lo && v <= hi);
    const y = linear(lo, hi, H - pad.b, pad.t);
    const band = (W - pad.l - pad.r) / Math.max(1, items.length);
    const bw = Math.max(6, Math.min(28, band * 0.62));
    const cxAt = (i) => pad.l + band * (i + 0.5);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', height: H, 'aria-hidden': 'true' });
    const grid = token(host, '--chart-grid'), muted = token(host, '--text-muted');
    for (const v of ticks) {
      svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(v), y2: y(v), stroke: grid }, svg);
      svgEl('text', { x: W - pad.r + 6, y: y(v) + 4, fill: muted, 'font-size': FONT, class: 'num' }, svg).textContent = fmt(v);
    }
    const hl = svgEl('rect', { y: pad.t, height: H - pad.t - pad.b, width: band, fill: token(host, '--chart-ink'), 'fill-opacity': 0.06, visibility: 'hidden' }, svg);
    const every = Math.ceil(items.length / Math.max(1, Math.floor((W - pad.l - pad.r) / 44)));
    items.forEach((d, i) => {
      const x0 = cxAt(i) - bw / 2, y0 = y(Math.max(0, d.value)), h = Math.max(1, Math.abs(y(d.value) - y(0)));
      if (d.value >= 0) svgEl('rect', { x: x0, y: y0, width: bw, height: h, rx: 3, fill: token(host, '--up') }, svg);
      else svgEl('rect', { x: x0 + 1, y: y(0) + 1, width: bw - 2, height: Math.max(1, h - 2), rx: 3, fill: token(host, '--surface'), stroke: token(host, '--down'), 'stroke-width': 2 }, svg);
      if (i % every === 0) svgEl('text', { x: cxAt(i), y: H - 6, fill: muted, 'font-size': FONT, 'text-anchor': 'middle', class: 'num' }, svg).textContent = d.label;
    });
    svgEl('line', { x1: pad.l, x2: W - pad.r, y1: y(0), y2: y(0), stroke: muted }, svg);
    c.state.show = (i) => {
      hl.setAttribute('x', pad.l + band * i); hl.setAttribute('visibility', 'visible');
      c.tip.hidden = false;
      c.tip.textContent = tipText(i);
      c.place(svg, cxAt(i), W);
      return c.tip.textContent.replace(/\n/g, '. ');
    };
    c.state.hide = () => { hl.setAttribute('visibility', 'hidden'); c.tip.hidden = true; };
    c.pointer(svg, (f) => Math.floor((f * W - pad.l) / band));
    host.replaceChildren(svg, c.tip, c.live);
    c.restore();
  };
  const dispose = autoRender(host, draw);
  return () => { dispose(); c.dispose(); };
}
