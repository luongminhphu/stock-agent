// evidence.js — tally (unit chart), chips, range bar, KPI. Return SafeHtml.
import { html } from '../core/escape.js';
import { confidenceLabel, fmtPct } from '../core/format.js';

const MAX_CELLS = 30;

/** One cell per precedent episode: filled = profit, outlined = loss. */
export function tally(wins, n, { large = false } = {}) {
  if (!n) return html`<span class="tally" role="img" aria-label="Chưa có đợt tiền lệ"></span>`;
  const shown = Math.min(n, MAX_CELLS);
  const w = Math.round((wins / n) * shown);
  const cells = Array.from({ length: shown }, (_, i) => (i < w ? 'w' : 'l'));
  return html`<span class="tally${large ? ' tally--lg' : ''}" role="img"
    aria-label="${wins} trên ${n} đợt có lãi">${cells.map((c) => html`<i class="${c}"></i>`)}</span>`;
}

export function freq(wins, n) {
  return html`<span class="freq num">${wins}/${n}<small>đợt có lãi · tin ${confidenceLabel(n)}</small></span>`;
}

const LEAN = {
  NGHIENG_MUA: ['buy', 'Nghiêng mua'],
  NGHIENG_TRANH: ['avoid', 'Nghiêng tránh'],
  TRUNG_TINH: ['none', 'Trung tính'],
  KHONG_DU_TIEN_LE: ['none', 'Không kết luận'],
};
export function leanChip(suggestion) {
  const [cls, label] = LEAN[suggestion] ?? ['none', 'Không kết luận'];
  return html`<span class="chip chip--${cls}">${label}</span>`;
}

const LIGHT = { xanh: ['ok', 'Đúng kế hoạch'], vang: ['warn', 'Cần xem lại'], do: ['bad', 'Kế hoạch sai'] };
export function planChip(light) {
  const [cls, label] = LIGHT[light] ?? ['none', 'Chưa có kế hoạch'];
  return html`<span class="chip chip--${cls}">${label}</span>`;
}

/** Outcome range 10%–90% with median tick; values are ratios (0.24 = +24%). */
export function rangeBar({ p10, p90, median }) {
  if (p10 == null || p90 == null || median == null) return html`<span class="muted">—</span>`;
  const pct = (v) => Math.round(v * 1000) / 10;
  return html`<div class="range" style="--p10:${pct(p10)};--p90:${pct(p90)};--med:${pct(median)}" role="img"
      aria-label="10%: ${fmtPct(p10)}, trung vị ${fmtPct(median)}, 90%: ${fmtPct(p90)}">
      <i class="zero"></i><i class="band"></i><i class="med"></i></div>`;
}

export function kpi({ label, value, sub = '' }) {
  return html`<div class="card kpi"><div class="eyebrow">${label}</div><div class="big num">${value}</div>${sub ? html`<div class="sub">${sub}</div>` : ''}</div>`;
}
