// base-rate-card.js — "Thẻ Base rate": the /pretrade answer rendered as historical statistics.
// Pure view functions (unit-tested). No verdict, confidence or buy/sell advice is ever shown,
// even when the response still carries the legacy PreTradeCheckOutput fields.
import { html } from '../../core/escape.js';
import { fmtDate, fmtNumber, fmtPct, fmtPrice } from '../../core/format.js';

/** Below this many episodes a horizon is a small sample (mirrors src/stats/report.SMALL_SAMPLE). */
export const SMALL_SAMPLE = 30;

const SECTIONS = [
  ['baserate', 'Base rate'],
  ['drawdown', 'Drawdown'],
  ['liquidity', 'Thanh khoản'],
  ['vol_regime', 'Biến động'],
];

// Full class names written out so PurgeCSS finds them without a safelist entry.
const RISK = {
  block: ['chip--bad', 'Điểm chặn'],
  warn: ['chip--warn', 'Lưu ý'],
  info: ['chip--none', 'Thông tin'],
};
const RULE = {
  triggered: ['chip--warn', 'Đã chạm'],
  not_triggered: ['chip--none', 'Chưa chạm'],
  unknown: ['chip--none', 'Chưa đủ dữ liệu'],
  unquantified: ['chip--none', 'Chưa định lượng'],
};
const TONE = { up: 'num up', down: 'num down', ref: 'num ref' };

const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const list = (v) => (Array.isArray(v) ? v : []);

/**
 * The card from a /pretrade response: `.base_rate_card` (legacy v1 shape) or the card itself at
 * top level (new shape). Returns null when neither carries stats.
 */
export function pickCard(res) {
  if (!isObj(res)) return null;
  if (isObj(res.base_rate_card) && isObj(res.base_rate_card.stats)) return res.base_rate_card;
  if (isObj(res.stats)) return res;
  return null;
}

/** Signed percent coloured by sign; the sign is always in the text (colour is never alone). */
function signedPct(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return html`<span class="num">—</span>`;
  const tone = Number(v) > 0.0005 ? 'up' : Number(v) < -0.0005 ? 'down' : 'ref';
  return html`<span class="${TONE[tone]}">${fmtPct(v)}</span>`;
}

const plainPct = (v, digits = 0) => fmtPct(v, { digits, sign: false });

/** VND value: 12_300_000_000 → "12,3 tỷ đ". */
export function fmtMoney(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  const n = Number(v);
  if (Math.abs(n) >= 1e9) return `${fmtNumber(n / 1e9, 1)} tỷ đ`;
  if (Math.abs(n) >= 1e6) return `${fmtNumber(n / 1e6, 1)} triệu đ`;
  return `${fmtPrice(n)} đ`;
}

function period(start, end) {
  return start && end ? `${fmtDate(start)} – ${fmtDate(end)}` : '—';
}

/** Horizons with fewer than SMALL_SAMPLE episodes (shown as a visible warning, not hidden). */
export function smallSampleHorizons(horizons) {
  return list(horizons).filter((h) => isObj(h) && (h.small_sample || (Number(h.n_episodes) || 0) < SMALL_SAMPLE));
}

function smallSampleWarning(horizons) {
  const small = smallSampleHorizons(horizons);
  if (!small.length) return null;
  const parts = small.map((h) => `${h.label ?? `${h.horizon} phiên`} có ${fmtPrice(h.n_episodes ?? 0)} lần`);
  return `Mẫu nhỏ: ${parts.join(', ')} (dưới ${SMALL_SAMPLE} lần), kết quả kém tin cậy.`;
}

function baserateDetail(data) {
  const hs = list(data.horizons).filter(isObj);
  if (!hs.length) return null;
  return html`${data.condition ? html`<p class="muted">Trạng thái: ${data.condition}</p>` : ''}
    <div class="brc-table" role="region" tabindex="0" aria-label="Base rate theo từng mốc">
    <table>
      <thead><tr><th scope="col">Mốc</th><th scope="col">Số lần giá cao hơn</th><th scope="col">P10</th><th scope="col">P50</th><th scope="col">P90</th><th scope="col">Mọi ngày (mức nền)</th><th scope="col">Giai đoạn</th></tr></thead>
      <tbody>${hs.map((h) => html`<tr>
        <th scope="row">${h.label ?? ''} <small class="muted">${h.horizon ?? ''} phiên</small></th>
        <td class="num">${fmtPrice(h.hits ?? 0)}/${fmtPrice(h.n_episodes ?? 0)} lần${(h.small_sample || (h.n_episodes ?? 0) < SMALL_SAMPLE) ? html` <small class="brc-small">mẫu nhỏ</small>` : ''}</td>
        <td>${signedPct(h.p10)}</td><td>${signedPct(h.p50)}</td><td>${signedPct(h.p90)}</td>
        <td class="num">${h.baseline_hit_rate == null ? '—' : plainPct(h.baseline_hit_rate)} của ${fmtPrice(h.baseline_n ?? 0)} ngày · P50 ${signedPct(h.baseline_p50)}</td>
        <td class="num">${period(h.period_start, h.period_end)}</td>
      </tr>`)}</tbody>
    </table></div>`;
}

function facts(rows) {
  const shown = rows.filter(([, v]) => v !== null && v !== undefined && v !== '');
  if (!shown.length) return null;
  return html`<dl class="brc-facts">${shown.map(([k, v]) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`)}</dl>`;
}

function drawdownDetail(d) {
  return facts([
    ['Drawdown hiện tại', d.current_drawdown == null ? null : signedPct(d.current_drawdown)],
    ['Percentile', d.current_percentile == null ? null : plainPct(d.current_percentile)],
    ['Phiên hồi phục P10 / P50 / P90', d.recovery_sessions_p50 == null ? null
      : `${fmtPrice(d.recovery_sessions_p10)} / ${fmtPrice(d.recovery_sessions_p50)} / ${fmtPrice(d.recovery_sessions_p90)} phiên`],
    ['Số đợt đã hồi / chưa hồi', d.n_recovered == null ? null : `${fmtPrice(d.n_recovered)} / ${fmtPrice(d.n_unrecovered ?? 0)}`],
    ['Giai đoạn', d.period_start ? period(d.period_start, d.period_end) : null],
  ]);
}

function liquidityDetail(d) {
  return facts([
    ['ADTV 20 phiên', d.adtv20 == null ? null : fmtMoney(d.adtv20)],
    ['ADTV 60 phiên', d.adtv60 == null ? null : fmtMoney(d.adtv60)],
    ['Giá trị cần thoát', d.exit_position_value == null ? null : fmtMoney(d.exit_position_value)],
    ['Tỷ lệ bán mỗi phiên', d.exit_participation == null ? null : `${plainPct(d.exit_participation)} ADTV`],
    ['Phiên trần / sàn', d.ceiling_sessions == null ? null
      : html`<span class="ceil">${fmtPrice(d.ceiling_sessions)} trần</span> · <span class="floor">${fmtPrice(d.floor_sessions ?? 0)} sàn</span>`],
  ]);
}

function volDetail(d) {
  return facts([
    ['Biến động năm hoá', d.current_vol == null ? null : plainPct(d.current_vol, 1)],
    ['Percentile', d.current_percentile == null ? null : plainPct(d.current_percentile)],
    ['Vùng', d.regime || null],
    ['Số phiên lịch sử', d.n_history == null ? null : fmtPrice(d.n_history)],
  ]);
}

const DETAIL = { baserate: baserateDetail, drawdown: drawdownDetail, liquidity: liquidityDetail, vol_regime: volDetail };

/** One stat section: summary first, warnings, then numbers in a native <details>. */
export function statSectionView(kind, title, s) {
  const id = `brc-${kind}`;
  if (!isObj(s) || !s.available) {
    const reason = isObj(s) && s.reason ? s.reason : 'Chưa có số liệu.';
    return html`<section class="brc-sec" aria-labelledby="${id}"><h4 id="${id}">${title}</h4><p class="muted">${reason}</p></section>`;
  }
  const data = isObj(s.data) ? s.data : {};
  const isBase = kind === 'baserate';
  const sample = isBase ? smallSampleWarning(data.horizons) : null;
  // The client builds a specific small-sample line; drop the engine's generic one to avoid repeating it.
  const warns = list(s.warnings).filter((w) => !(sample && /dưới 30|mẫu nhỏ/i.test(String(w))));
  const exit = kind === 'liquidity' && data.exit_sessions != null
    ? html`<p class="brc-key">Khoảng <b class="num">${fmtPrice(data.exit_sessions)}</b> phiên để thoát hết khối lượng dự kiến.</p>` : '';
  const numbers = DETAIL[kind]?.(data) ?? null;
  const lines = list(s.detail);
  const hasDetail = numbers || lines.length;
  return html`<section class="brc-sec" aria-labelledby="${id}">
    <h4 id="${id}">${title}</h4>
    ${s.summary ? html`<p>${s.summary}</p>` : ''}
    ${exit}
    ${sample || warns.length ? html`<ul class="brc-warn">${sample ? html`<li>${sample}</li>` : ''}${warns.map((w) => html`<li>${w}</li>`)}</ul>` : ''}
    ${hasDetail ? html`<details class="brc-details"><summary>Xem số liệu</summary>
      ${numbers ?? ''}
      ${lines.length ? html`<ul class="notes">${lines.map((l) => html`<li>${l}</li>`)}</ul>` : ''}
    </details>` : ''}
  </section>`;
}

function riskView(checks) {
  const cs = list(checks).filter(isObj);
  if (!cs.length) return '';
  return html`<section class="brc-sec" aria-labelledby="brc-risk"><h4 id="brc-risk">Kiểm tra lệnh</h4>
    <ul class="brc-checks">${cs.map((r) => {
      const [cls, label] = RISK[r.level] ?? RISK.info;
      return html`<li><span class="chip ${cls}">${label}</span> <span>${r.message ?? ''}</span></li>`;
    })}</ul></section>`;
}

function invalidationView(items) {
  const xs = list(items).filter(isObj);
  if (!xs.length) return '';
  return html`<section class="brc-sec" aria-labelledby="brc-inv"><h4 id="brc-inv">Điều kiện sai của Thesis</h4>
    <ul class="brc-checks">${xs.map((c) => {
      const [cls, label] = RULE[c.status] ?? RULE.unknown;
      return html`<li><span class="chip ${cls}">${label}</span> <span>${c.summary || c.label || ''}</span></li>`;
    })}</ul></section>`;
}

function explanationView(e) {
  if (!isObj(e) || !(e.summary || list(e.points).length)) return '';
  const ai = e.source === 'ai';
  return html`<section class="brc-sec brc-expl" aria-labelledby="brc-expl">
    <h4 id="brc-expl">Diễn giải <span class="chip ${ai ? 'brc-src--ai' : 'chip--none'}">${ai ? 'AI diễn giải số liệu' : 'Tóm tắt tự động'}</span></h4>
    ${e.summary ? html`<p>${e.summary}</p>` : ''}
    ${list(e.points).length ? html`<ul class="notes">${list(e.points).map((p) => html`<li>${p}</li>`)}</ul>` : ''}
  </section>`;
}

/** The whole card. Reads card fields only — never verdict / confidence / proceed_recommendation. */
export function baseRateCardView(card) {
  if (!isObj(card)) return emptyCardView();
  const stats = isObj(card.stats) ? card.stats : {};
  const meta = [card.state_label, card.as_of ? `số liệu phiên ${fmtDate(card.as_of)}` : null].filter(Boolean).join(' · ');
  return html`<article class="advice brc" aria-labelledby="brc-title">
    <header class="brc-head"><h3 id="brc-title">Thẻ Base rate · ${card.ticker ?? ''}</h3>${meta ? html`<p class="eyebrow">${meta}</p>` : ''}</header>
    ${card.summary ? html`<p class="brc-summary">${card.summary}</p>` : ''}
    ${riskView(card.risk_checks)}
    ${SECTIONS.map(([k, t]) => statSectionView(k, t, stats[k]))}
    ${invalidationView(card.invalidation)}
    ${card.sizing_note ? html`<p class="muted">${card.sizing_note}</p>` : ''}
    ${explanationView(card.explanation)}
    <footer class="brc-foot">Thống kê lịch sử, không phải dự báo hay khuyến nghị.</footer>
  </article>`;
}

export function loadingCardView() {
  return html`<p class="advice brc-status" role="status">Đang tính Base rate…</p>`;
}

export function emptyCardView() {
  return html`<p class="advice brc-status" role="status">Chưa có số liệu Base rate cho mã này. Lệnh vẫn ghi được bình thường.</p>`;
}

/** Vietnamese error text for a failed /pretrade call (never a raw server exception). */
export function cardErrorMessage(err) {
  const s = err?.status;
  if (s >= 500) return `Chưa tính được Base rate lúc này (mã ${s}). Lệnh vẫn ghi được; thử lại sau ít phút.`;
  if (s === 429) return 'Đã hết lượt tính hôm nay hoặc hệ thống đang bận. Thử lại sau.';
  return err?.message || 'Chưa tính được Base rate, thử lại sau.';
}

export function errorCardView(message) {
  return html`<p class="advice brc-status field-error" role="alert">${message}</p>`;
}

/** Response → view: the card if present, else the empty state. */
export function pretradeView(res) {
  const card = pickCard(res);
  return card ? baseRateCardView(card) : emptyCardView();
}
