// screens/derivatives/view.js — pure views for "Phái sinh" (unit-tested, no DOM).
import { html } from '../../core/escape.js';
import { fmtDate, fmtNumber, fmtPct, fmtPrice } from '../../core/format.js';
import { kpi } from '../../components/evidence.js';
import { numTable } from '../../components/num-table.js';
import { term } from '../../components/term.js';
import { explainSlot } from '../../components/explain.js';
import { storyList } from '../../components/story-card.js';
import { MIN_EPISODES } from '../../components/evidence.js';

export const SERIES = { F1M: 'Tháng gần', F2M: 'Tháng sau', F1Q: 'Quý gần', F2Q: 'Quý xa' };
const SIDE = { LONG: ['▲', 'Long'], SHORT: ['▼', 'Short'] };
const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'ref');
const pts = (v, d = 1) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${fmtNumber(Math.abs(v), d)}`);

export function kpisView(d) {
  const f1 = d.contracts.find((c) => c.series === 'F1M');
  return html`<div class="hero">
    ${kpi({ label: 'VN30', term: 'vn30', value: d.vn30 != null ? fmtNumber(d.vn30, 2) : '—' })}
    ${kpi({ label: html`${term('futures_contract', 'Contract')} tháng gần${f1 ? ` · ${f1.code}` : ''}`, value: f1?.price != null ? fmtNumber(f1.price, 1) : '—',
      sub: f1?.basis != null ? `Basis ${pts(f1.basis)} điểm` : 'chưa có giá Contract' })}
    ${kpi({ label: 'Unrealized P&L', term: 'unrealized_pnl', value: html`<span class="chg ${tone(d.book_unrealized_pnl)}">${fmtPrice(d.book_unrealized_pnl)}</span>`,
      sub: `${d.book.length} Position · Margin ${fmtPrice(d.book_margin)}` })}
  </div>`;
}

export function contractsView(contracts) {
  if (!contracts.length) return html`<p class="muted">Chưa lấy được danh sách Contract.</p>`;
  return numTable({ id: 'contracts', caption: 'Contract VN30F đang lưu hành', stack: true, rows: contracts,
    columns: [
      { key: 's', label: 'Contract', term: 'futures_contract', rowHeader: true, cell: (c) => html`${SERIES[c.series] ?? c.series}<small>${c.code}</small>` },
      { key: 'e', label: 'Expiry', term: 'expiry', cell: (c) => html`${fmtDate(c.expiry)}<small>${c.days_to_expiry <= 5 ? html`<b>còn ${c.days_to_expiry} ngày</b>` : `còn ${c.days_to_expiry} ngày`}</small>` },
      { key: 'p', label: 'Giá', align: 'r', cell: (c) => (c.price != null ? fmtNumber(c.price, 1) : '—') },
      { key: 'b', label: 'Basis (điểm)', head: html`${term('basis', 'Basis')} (điểm)`, align: 'r', cell: (c) => pts(c.basis) },
    ] });
}

export function basisView(b) {
  if (!b || b.current == null) return html`<p class="muted">Chưa đủ dữ liệu Basis.</p>`;
  return html`<p class="answer-sm">Basis hiện tại <b class="num">${pts(b.current)}</b> điểm${
    b.percentile_of_current != null ? html`, cao hơn <b>${fmtPct(b.percentile_of_current, { sign: false, digits: 0 })}</b> số phiên trong 2 năm` : ''}.</p>
    <dl class="kv"><dt>${term('median', 'Trung vị')} lịch sử</dt><dd>${pts(b.median)}</dd>
      <dt class="adv-only">Khoảng ${term('p10_p90', '10%–90%')}</dt><dd class="adv-only">${pts(b.p10)} … ${pts(b.p90)}</dd>
      <dt>${term('sample', 'Sample')} (phiên)</dt><dd>${b.samples}</dd></dl>
    ${explainSlot('basis', { current: b.current, percentile_of_current: b.percentile_of_current, median: b.median, p10: b.p10, p90: b.p90, samples: b.samples })}`;
}

export function vn30View(ev) {
  const hs = (ev?.horizons ?? []).filter((h) => h.episodes);
  if (!hs.length) return html`<p class="muted">Chưa tính được Base rate của VN30.</p>`;
  return html`<ul class="beliefs">${hs.map((h) => html`<li><span>Sau ${h.horizon} phiên</span><span>${
    h.episodes >= MIN_EPISODES && h.wins != null
      ? html`<b>${h.wins}/${h.episodes}</b> đợt tăng · Probability ${fmtPct(h.win_prob, { sign: false, digits: 0 })} (nền ${fmtPct(h.base_win, { sign: false, digits: 0 })})`
      : html`${h.episodes} đợt — chưa đủ để kết luận`}</span></li>`)}</ul>
    <p class="footnote">Thống kê các lần VN30 ở trạng thái tương tự — không phải dự báo.</p>
    ${explainSlot('vn30_base_rate', { horizons: hs.map((h) => ({ horizon: h.horizon, episodes: h.episodes, wins: h.wins, win_prob: h.win_prob, base_win: h.base_win })) })}`;
}

export function bookView(book) {
  if (!book.length) return html`<p class="muted">Chưa có Position Derivatives nào đang mở.</p>`;
  return numTable({ id: 'book', caption: 'Position Derivatives đang mở', rows: book,
    columns: [
      { key: 'c', label: 'Contract', rowHeader: true, cell: (r) => html`${r.contract_code}${r.purpose === 'hedge' ? html`<small>Hedge</small>` : ''}` },
      { key: 's', label: 'Chiều', cell: (r) => { const [g, l] = SIDE[r.side] ?? ['', r.side]; return html`<span aria-hidden="true">${g}</span> ${l} · ${r.qty} HĐ`; } },
      { key: 'p', label: 'Entry → hiện tại', align: 'r', cell: (r) => html`${fmtNumber(r.entry_price, 1)} → ${r.mark_price != null ? fmtNumber(r.mark_price, 1) : '—'}` },
      { key: 'l', label: 'P&L', align: 'r', cell: (r) => (r.unrealized_pnl == null ? '—'
        : html`<span class="chg ${tone(r.unrealized_pnl)}">${fmtPrice(r.unrealized_pnl)}</span>${r.pnl_on_margin != null ? html`<small>${fmtPct(r.pnl_on_margin)} trên Margin</small>` : ''}`) },
      { key: 'x', label: 'Expiry', cell: (r) => (r.roll_warning ? html`<span class="chip chip--warn">Còn ${r.days_to_expiry} ngày — cân nhắc chuyển kỳ</span>`
        : r.days_to_expiry != null ? `còn ${r.days_to_expiry} ngày` : '—') },
      { key: 'a', label: 'Thao tác', cell: (r) => html`<button class="btn" type="button" data-pos-close="${r.id}" aria-label="Đóng Position ${r.contract_code} ${SIDE[r.side]?.[1] ?? r.side}">Đóng</button>` },
    ] });
}

export function hedgeView(h) {
  if (!h) return html`<p class="muted">Chưa có Position cổ phiếu để Hedge.</p>`;
  return html`<p class="answer-sm">Để Hedge Portfolio <b class="num">${fmtPrice(h.portfolio_value)}</b> đ (beta ${fmtNumber(h.portfolio_beta, 2)}),
      cần <b>Short ${h.contracts_to_short} HĐ ${h.contract_code}</b>.</p>
    <dl class="kv">
      <dt>Giá trị quy theo beta</dt><dd>${fmtPrice(h.beta_exposure)}</dd>
      <dt>Giá trị được Hedge</dt><dd>${fmtPrice(h.hedged_value)}</dd>
      <dt>Margin ban đầu ước tính</dt><dd>${fmtPrice(h.margin_required)}</dd>
      ${h.basis_cost != null ? html`<dt>Basis nếu giữ tới Expiry</dt><dd class="chg ${tone(h.basis_cost)}">${fmtPrice(h.basis_cost)}</dd>` : ''}
    </dl>
    ${h.price_is_index_proxy ? html`<p class="footnote">Chưa có giá Contract, tạm tính theo mức VN30.</p>` : ''}
    ${h.missing_beta.length ? html`<p class="footnote">Chưa đủ dữ liệu beta cho ${h.missing_beta.join(', ')} — tạm giả định beta = 1.</p>` : ''}`;
}

const PARTIAL = { stories: 'Chưa tải được các chuyện tiền lệ.', contracts: 'Chưa lấy được giá Contract.', basis: 'Chưa tính được Basis lịch sử.', vn30: 'Chưa tính được Base rate VN30.', book: 'Chưa tải được Book.', hedge: 'Chưa tính được Hedge.' };

const card = (id, title, body, action = '') => html`<div class="card"><header><h2 id="${id}">${title}</h2>${action}</header><div class="in">${body}</div></div>`;

export function derivativesView({ data, meta }) {
  return html`${storyList(data.stories)}
    ${(meta.partial ?? []).map((k) => html`<p class="notice" role="status">${PARTIAL[k] ?? 'Một phần số liệu chưa tải được.'}</p>`)}
    ${kpisView(data)}
    <div class="tk-grid">
      <div class="span-7 stack">${card('h-ct', 'Contract đang lưu hành', contractsView(data.contracts))}${card('h-book', term('book', 'Book'), bookView(data.book),
        data.contracts.length ? html`<button class="btn" type="button" data-pos-open>Mở Position</button>` : '')}</div>
      <div class="span-5 stack">${card('h-hedge', html`${term('hedge', 'Hedge')} Portfolio`, hedgeView(data.hedge))}${card('h-basis', html`${term('basis', 'Basis')} so với lịch sử`, basisView(data.basis))}${card('h-vn30', html`${term('base_rate', 'Base rate')} của VN30`, vn30View(data.vn30_evidence))}</div>
    </div>`;
}
