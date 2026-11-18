// evidence.js — tally (unit chart), chips, range bar, KPI. Return SafeHtml.
import { html } from '../core/escape.js';
import { confidenceLabel, fmtPct } from '../core/format.js';
import { term } from './term.js';

/** Below this many episodes there is no conclusion (MASTER §1.2, mirrors confidenceLabel). */
export const MIN_EPISODES = 5;
/** Main base-rate horizon in sessions (~3 months), mirrors readmodel.position_board.MAIN_HORIZON. */
export const MAIN_HORIZON = 60;
const MAX_CELLS = 30;

/**
 * Pure layout of a tally: which cells to draw and how many episodes one cell stands for.
 * w = profit, l = loss, n = too few episodes to say anything (neutral, no win/loss colouring).
 */
export function tallyCells(wins, n) {
  if (!n) return { cells: [], per: 1, insufficient: true };
  if (n < MIN_EPISODES) return { cells: Array(n).fill('n'), per: 1, insufficient: true };
  const per = n > MAX_CELLS ? Math.ceil(n / MAX_CELLS) : 1;
  const total = Math.ceil(n / per);
  const w = Math.min(total, Math.round(wins / per));
  return { cells: Array.from({ length: total }, (_, i) => (i < w ? 'w' : 'l')), per, insufficient: false };
}

/** One cell per precedent episode: filled = profit, outlined = loss; grouped above 30 episodes. */
export function tally(wins, n, { large = false } = {}) {
  const { cells, per, insufficient } = tallyCells(wins, n);
  const cls = `tally${large ? ' tally--lg' : ''}`;
  if (!n) return html`<span class="${cls}" role="img" aria-label="Chưa có Base rate"></span>`;
  const label = insufficient ? `${n} đợt — chưa đủ để kết luận` : `${wins} trên ${n} đợt có lãi`;
  const marks = html`<span class="${cls}" role="img" aria-label="${label}">${cells.map((c) => html`<i class="${c}"></i>`)}</span>`;
  return per > 1 ? html`${marks}<small class="tally-note" aria-hidden="true">1 ô ≈ ${per} đợt</small>` : marks;
}

export function freq(wins, n) {
  if (!n) return html`<span class="freq num">0 đợt<small>chưa có Base rate</small></span>`;
  if (n < MIN_EPISODES) return html`<span class="freq num">${n} đợt<small>quá ít để kết luận</small></span>`;
  return html`<span class="freq num">${wins}/${n}<small>đợt có lãi · Confidence ${confidenceLabel(n)}</small></span>`;
}

// Statistical leans are shown neutrally — shape + text only, never buy/sell colours (MASTER §1.3).
// Full class names are written out so PurgeCSS finds them without a safelist entry.
const LEAN = {
  NGHIENG_MUA: ['chip--lean-buy', 'Lean buy'],
  NGHIENG_TRANH: ['chip--lean-avoid', 'Lean avoid'],
  TRUNG_TINH: ['chip--lean-neutral', 'Neutral'],
  KHONG_DU_TIEN_LE: ['chip--lean-none', 'Không kết luận'],
};
export function leanChip(suggestion) {
  const [cls, label] = LEAN[suggestion] ?? LEAN.KHONG_DU_TIEN_LE;
  return html`<span class="chip ${cls}">${label}</span>`;
}

const LIGHT = {
  xanh: ['chip--ok', 'Đúng Plan'],
  vang: ['chip--warn', 'Cần xem lại'],
  do: ['chip--bad', 'Plan sai'],
  xam: ['chip--none', 'Plan đã đóng'],
  unchecked: ['chip--none', 'Chưa kiểm tra'], // plan exists, the after-close check has not run yet
};
export function planChip(light) {
  const [cls, label] = LIGHT[light] ?? ['chip--none', 'Chưa có Plan'];
  return html`<span class="chip ${cls}">${label}</span>`;
}

/**
 * Shared scale for every range bar on a screen, so rows compare at a glance.
 * Ratios in, rounded outward to 5% and never narrower than −20%…+20%.
 */
export function rangeDomain(ranges) {
  const vals = ranges.flatMap((r) => [r?.p10, r?.p90]).filter((v) => v != null);
  const step = 0.05;
  const lo = Math.floor(Math.min(-0.2, ...vals) / step) * step;
  const hi = Math.ceil(Math.max(0.2, ...vals) / step) * step;
  return { lo: Math.round(lo * 100) / 100, hi: Math.round(hi * 100) / 100 };
}

/** Outcome range 10%–90% with median tick; values are ratios (0.24 = +24%). */
export function rangeBar({ p10, p90, median }, { lo = -0.25, hi = 0.3 } = {}) {
  if (p10 == null || p90 == null || median == null) return html`<span class="muted">—</span>`;
  const clamp = (v) => Math.min(hi, Math.max(lo, v));
  const pct = (v) => Math.round(clamp(v) * 1000) / 10;
  return html`<div class="range" style="--lo:${pct(lo)};--hi:${pct(hi)};--p10:${pct(p10)};--p90:${pct(p90)};--med:${pct(median)}" role="img"
      aria-label="10%: ${fmtPct(p10)}, trung vị ${fmtPct(median)}, 90%: ${fmtPct(p90)}">
      <i class="zero"></i><i class="band"></i><i class="med"></i></div>`;
}

/**
 * KPI tile. A probability value must come with its natural frequency in `sub` (MASTER §1.1).
 * `term` (glossary key) turns the whole label into a term button; `label` may also be SafeHtml.
 */
export function kpi({ label, value, sub = '', term: key = null }) {
  return html`<div class="card kpi"><div class="eyebrow">${key ? term(key, label) : label}</div><div class="big num">${value}</div>${sub ? html`<div class="sub">${sub}</div>` : ''}</div>`;
}
