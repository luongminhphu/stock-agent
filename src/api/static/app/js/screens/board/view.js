// screens/board/view.js — pure views for "Danh mục" (no DOM access, unit-tested).
// Evidence first (MASTER §1): natural frequency before any probability, base rate next to it,
// uncertainty as a 10–90% range, leans shown neutrally, plan lights as shape + text.
import { html } from '../../core/escape.js';
import { fmtDate, fmtPct, fmtPrice, fmtTime } from '../../core/format.js';
import { MAIN_HORIZON, freq, kpi, leanChip, planChip, rangeBar, rangeDomain, tally } from '../../components/evidence.js';
import { numTable } from '../../components/num-table.js';
import { term } from '../../components/term.js';
import { explainSlot } from '../../components/explain.js';
import { storyCard } from '../../components/story-card.js';

export const FILTERS = [
  { key: 'all', label: 'Tất cả' },
  { key: 'held', label: 'Đang nắm' },
  { key: 'watched', label: 'Watchlist' },
  { key: 'review', label: 'Cần xem lại' },
];

/** Needs a look: plan light yellow/red, or a loss deeper than the precedents' usual drawdown. */
export const needsReview = (r) => ['vang', 'do'].includes(r.plan?.light) || r.drawdown_flag === 'sau_hon_tien_le';

export function applyFilter(rows, key) {
  if (key === 'held') return rows.filter((r) => r.held);
  if (key === 'watched') return rows.filter((r) => !r.held);
  if (key === 'review') return rows.filter(needsReview);
  return rows;
}

const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'ref');

function tickerCell(r) {
  const sub = r.held
    ? html`${fmtPrice(r.qty)} cp · <span class="chg ${tone(r.pnl)}">${fmtPct(r.pnl, { digits: 2 })}</span>`
    : 'Watchlist';
  return html`<a class="tk" href="#/ma/${r.ticker}">${r.ticker}</a><small>${sub}</small>`;
}

function priceCell(r) {
  const weight = r.held && r.weight != null ? html`<small>Tỷ trọng ${fmtPct(r.weight, { sign: false })}</small>` : '';
  return html`${fmtPrice(r.price)}${weight}`;
}

function evidenceCell(r) {
  if (r.evidence_error) return html`<span class="muted">Chưa tính được Base rate.</span>`;
  const e = r.evidence;
  return html`<span class="ev">${tally(e.wins ?? 0, e.episodes)} ${freq(e.wins ?? 0, e.episodes)}</span>`;
}

function rangeCell(r, domain) {
  const e = r.evidence;
  if (r.evidence_error || e.p10 == null) return html`<span class="muted">Cần ít nhất 5 đợt độc lập.</span>`;
  return html`${rangeBar({ p10: e.p10, p90: e.p90, median: e.median }, domain)}
    <small>${fmtPct(e.p10, { digits: 0 })} … ${fmtPct(e.p90, { digits: 0 })} · trung vị ${fmtPct(e.median)}${
      e.base_win != null ? html` · nền mã ${fmtPct(e.base_win, { sign: false, digits: 0 })}` : ''}</small>`;
}

function actCell(r) {
  const light = r.plan ? (r.plan.light ?? 'unchecked') : null;
  return html`<span class="act">${leanChip(r.evidence.suggestion)}${r.held || r.plan ? planChip(light) : ''}${
    ddChip(r)}</span>`;
}

const ddChip = (r) => (r.drawdown_flag === 'sau_hon_tien_le' ? html`<span class="chip chip--warn">Lỗ sâu hơn mức sụt thường gặp</span>` : '');
// Why a row needs review, on the card too: the table (with all chips) is hidden on phones.
const reviewChips = (r) => (needsReview(r)
  ? html`<span class="act">${['vang', 'do'].includes(r.plan?.light) ? planChip(r.plan.light) : ''}${ddChip(r)}</span>` : '');

const watchActions = (r) => (r.watched ? html`<span class="row-actions"><button type="button" class="btn btn--quiet" data-watch-note="${r.ticker}" aria-label="Ghi chú Watchlist ${r.ticker}">Ghi chú</button>
      <button type="button" class="btn btn--quiet" data-watch-remove="${r.ticker}" aria-label="Bỏ ${r.ticker} khỏi Watchlist">Bỏ khỏi Watchlist</button></span>` : '');

/** Phone-first card: ticker, price, P&L (VN colour + sign), then the most notable story only. */
export function boardCard(r) {
  return html`<li class="board-card">
    <div class="board-card-top">
      <a class="tk" href="#/ma/${r.ticker}">${r.ticker}</a>
      <span class="board-card-px num">${fmtPrice(r.price)}${r.held && r.pnl != null
        ? html` <span class="chg ${tone(r.pnl)}">${fmtPct(r.pnl, { digits: 2 })}</span>` : ''}</span>
    </div>
    ${reviewChips(r)}
    ${r.stories?.length ? storyCard(r.stories[0], { compact: true }) : ''}
    ${watchActions(r)}
  </li>`;
}

const group = (id, title, caption, rows, domain) => html`<section class="board-group" aria-labelledby="g-${id}"><h2 id="g-${id}">${title} <span>${rows.length} mã</span></h2>
  <ul class="board-cards">${rows.map(boardCard)}</ul>
  <details class="board-table"><summary>Xem bảng số</summary>${boardTable(id, caption, rows, domain)}</details></section>`;

export function boardTable(id, caption, rows, domain) {
  return numTable({
    id,
    caption,
    columns: [
      { key: 'tk', label: 'Ticker', term: 'ticker', rowHeader: true, cell: tickerCell },
      { key: 'px', label: 'Giá', align: 'r', cell: priceCell },
      { key: 'ev', label: `Bằng chứng (${MAIN_HORIZON} phiên)`, head: html`${term('sample', 'Bằng chứng')} (${MAIN_HORIZON} phiên)`, cell: evidenceCell },
      { key: 'rg', label: 'Khoảng kết quả 10%–90%', head: html`Khoảng kết quả ${term('p10_p90', '10%–90%')}`, cell: (r) => rangeCell(r, domain) },
      { key: 'act', label: 'Gợi ý · Plan', head: html`${term('signal', 'Gợi ý')} · ${term('plan', 'Plan')}`, cell: actCell },
    ],
    rows,
  });
}

const probLabel = () => html`${term('sample', 'Sample')} có lãi (theo ${term('weight', 'tỷ trọng')})`;

export function heroView(s) {
  const prob = s.weighted_win_prob == null
    ? kpi({ label: probLabel(), value: '—', sub: 'Chưa đủ Base rate ở các mã đang nắm' })
    : kpi({
      label: probLabel(),
      value: fmtPct(s.weighted_win_prob, { sign: false, digits: 0 }),
      sub: s.holdings_episodes ? `${s.holdings_wins}/${s.holdings_episodes} đợt ở các mã đang nắm` : '',
    });
  const L = s.plan_lights;
  return html`<div class="hero">
    ${kpi({ label: 'Portfolio', term: 'portfolio', value: fmtPrice(s.portfolio_value), sub: `${s.holdings} mã đang nắm · ${s.watchlist_only} Watchlist` })}
    ${prob}
    ${kpi({ label: 'Plan status', term: 'plan_status', value: `${L.xanh} · ${L.vang} · ${L.do}`, sub: `đúng · cần xem lại · sai${L.none ? ` · ${L.none} chưa có` : ''}` })}
    ${kpi({
      label: html`Lệch khỏi ${term('base_rate', 'Base rate')}`,
      value: String(s.abnormal_drawdowns.length),
      sub: s.abnormal_drawdowns.length ? `${s.abnormal_drawdowns.join(', ')} lỗ sâu hơn mức sụt thường gặp` : 'Không mã nào lỗ sâu bất thường',
    })}
  </div>`;
}

/** "Con số này nghĩa là gì?" for the hero: frequencies and counts only, never money amounts. */
export function boardExplain(s) {
  if (!s) return '';
  const L = s.plan_lights ?? {};
  return explainSlot('board_evidence', {
    weighted_win_prob: s.weighted_win_prob, holdings_wins: s.holdings_wins, holdings_episodes: s.holdings_episodes,
    holdings: s.holdings, watchlist_only: s.watchlist_only, abnormal_drawdowns: s.abnormal_drawdowns?.length ?? null,
    plan_ok: L.xanh, plan_review: L.vang, plan_wrong: L.do, plan_none: L.none, horizon: MAIN_HORIZON,
  });
}

const PARTIAL = { stories: 'Chưa tải được các chuyện tiền lệ.', plans: 'Chưa tải được Plan status.', quotes: 'Chưa lấy được giá mới; P&L tính theo giá gần nhất có được.' };

const SUMMARY_LABEL = 'Tóm tắt danh mục';

/** Hero folded away on phones (closed) so story cards come first; `wide` renders it open (summary hidden by CSS). */
function boardSummary(s, wide) {
  const inner = html`${heroView(s)}${boardExplain(s)}`;
  return wide
    ? html`<details class="board-summary" open><summary>${SUMMARY_LABEL}</summary>${inner}</details>`
    : html`<details class="board-summary"><summary>${SUMMARY_LABEL}</summary>${inner}</details>`;
}

export function boardView({ data, meta }, filter, { wide = false } = {}) {
  const rows = applyFilter(data.rows, filter);
  const domain = rangeDomain(data.rows.map((r) => r.evidence));
  const held = rows.filter((r) => r.held);
  const watched = rows.filter((r) => !r.held);
  const count = (k) => applyFilter(data.rows, k).length;
  return html`
    ${boardSummary(data.summary, wide)}
    ${(meta.partial ?? []).map((p) => html`<p class="notice" role="status">${PARTIAL[p] ?? 'Một phần số liệu chưa tải được.'}</p>`)}
    <div class="filters" role="group" aria-label="Lọc Portfolio">
      ${FILTERS.map((f) => html`<button type="button" class="btn" data-filter="${f.key}" aria-pressed="${String(f.key === filter)}">${f.label} · ${count(f.key)}</button>`)}
      <span class="legend" aria-hidden="true"><span><i class="w"></i>1 đợt có lãi</span><span><i class="l"></i>1 đợt lỗ</span></span>
      <button type="button" class="btn" data-watch-add>Thêm mã vào Watchlist</button>
      <button type="button" class="btn" data-watch-scan>Quét Watchlist</button>
    </div>
    ${held.length ? group('held', 'Đang nắm', 'Các mã đang nắm', held, domain) : ''}
    ${watched.length ? group('watch', term('watchlist', 'Watchlist'), 'Các mã trong Watchlist', watched, domain) : ''}
    ${!rows.length ? html`<p class="state">Không có mã nào khớp bộ lọc này.</p>` : ''}
    <p class="footnote">Thống kê các lần chính mã đó ở trạng thái tương tự trong quá khứ — không phải dự báo, không phải khuyến nghị.
      Base rate tới phiên ${fmtDate(meta.as_of)} · số liệu lúc ${fmtTime(meta.generated_at)}.</p>`;
}
