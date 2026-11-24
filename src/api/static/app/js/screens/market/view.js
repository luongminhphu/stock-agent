// screens/market/view.js — pure views for "Thị trường" (unit-tested, no DOM).
// Heatmap: diverging --down → neutral → --up by magnitude, but every cell also carries the
// signed % and "trần/sàn" in text, so colour is never the only signal (MASTER §2, §5).
import { html } from '../../core/escape.js';
import { fmtDate, fmtNumber, fmtPct, fmtTime } from '../../core/format.js';
import { numTable } from '../../components/num-table.js';
import { term } from '../../components/term.js';
import { storyList } from '../../components/story-card.js';

export const SECTORS = {
  Banking: 'Ngân hàng', 'Real Estate': 'Bất động sản', 'Consumer Goods': 'Tiêu dùng', Industrials: 'Công nghiệp',
  Technology: 'Công nghệ', Energy: 'Năng lượng', Materials: 'Vật liệu', Healthcare: 'Y tế', Utilities: 'Tiện ích',
  Financials: 'Tài chính', Telecoms: 'Viễn thông', Other: 'Khác',
};
const BIAS = { BULLISH: 'Positive', BEARISH: 'Negative', NEUTRAL: 'Neutral', MIXED: 'Phân hoá' };

// Literal class names (PurgeCSS finds them without a safelist).
const HEAT = { up: ['heat-up-1', 'heat-up-2', 'heat-up-3'], down: ['heat-down-1', 'heat-down-2', 'heat-down-3'] };

/** Pure: cell class by direction and magnitude of the day's change (ratio). */
export function heatClass(r) {
  const a = Math.abs(r);
  if (a < 0.005) return 'heat-0';
  const level = a < 0.02 ? 0 : a < 0.04 ? 1 : 2;
  return (r > 0 ? HEAT.up : HEAT.down)[level];
}

const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'ref');

export function indicesView(indices, mood) {
  return html`<div class="card"><header><h2 id="h-idx">${term('index', 'Index')}</h2>
      ${indices[0]?.at ? html`<span class="meta">số liệu lúc ${fmtTime(indices[0].at)}</span>` : ''}</header><div class="in">
    ${indices.length ? html`<dl class="kv">${indices.map((i) => html`<dt>${i.label}</dt>
      <dd>${fmtNumber(i.price, i.symbol === 'VN30F1M' ? 1 : 2)} <span class="chg ${tone(i.change)}">${fmtPct(i.change_ratio, { digits: 2 })}</span></dd>`)}</dl>`
      : html`<p class="muted">Chưa có số liệu Index.</p>`}
    ${mood ? html`<p class="mood">Lần quét gần nhất: ${mood.bias ? html`<b>${BIAS[mood.bias] ?? mood.bias}</b>` : 'chưa rõ xu hướng'}${
      mood.green_ratio != null ? html` · ${fmtPct(mood.green_ratio, { sign: false, digits: 0 })} mã trong Watchlist tăng giá` : ''}</p>` : ''}
  </div></div>`;
}

export function heatmapView(groups) {
  if (!groups.length) {
    return html`<div class="card"><header><h2 id="h-heat">${term('heatmap', 'Heatmap')} hôm nay</h2></header><div class="in">
      <p class="muted">Chưa có mã nào trong Portfolio, Watchlist hay Plan.</p></div></div>`;
  }
  const rows = groups.flatMap((g) => g.cells.map((c) => ({ ...c, sector: SECTORS[g.sector] ?? g.sector })));
  return html`<div class="card"><header><h2 id="h-heat">${term('heatmap', 'Heatmap')} hôm nay</h2>
      <span class="meta">các mã bạn quan tâm, nhóm theo ${term('sector', 'Sector')}</span></header><div class="in">
    ${groups.map((g) => html`<section class="heat-group" aria-label="${SECTORS[g.sector] ?? g.sector}">
      <h3>${SECTORS[g.sector] ?? g.sector} <span class="chg ${tone(g.avg_change)}">${fmtPct(g.avg_change, { digits: 2 })}</span></h3>
      <ul class="heat">${g.cells.map((c) => html`<li><a class="${heatClass(c.change_ratio)}" href="#/ma/${c.ticker}">
        <b>${c.ticker}</b><span class="chg ${c.ceiling ? 'ceil' : c.floor ? 'floor' : tone(c.change_ratio)}">${fmtPct(c.change_ratio, { digits: 2 })}${
          c.ceiling ? ' Ceiling' : c.floor ? ' Floor' : ''}</span></a></li>`)}</ul></section>`)}
    <details class="chart-table"><summary>Xem dạng bảng</summary>
      ${numTable({ id: 'heat-tbl', caption: 'Biến động hôm nay theo mã', stack: false, rows,
        columns: [{ key: 'ticker', label: 'Ticker', rowHeader: true }, { key: 'sector', label: 'Sector' },
          { key: 'ch', label: 'Hôm nay', align: 'r', cell: (r) => fmtPct(r.change_ratio, { digits: 2 }) }] })}
    </details>
  </div></div>`;
}

export function catalystsView(items) {
  return html`<div class="card"><header><h2 id="h-cat">${term('catalyst', 'Catalyst')} sắp tới</h2></header><div class="in">
    ${items.length ? html`<ol class="journal">${items.map((c) => html`<li>
        <div><a class="tk" href="#/ma/${c.ticker}">${c.ticker}</a>
          <span class="muted">${c.expected_date ? html`${fmtDate(c.expected_date)}${c.days_until != null ? ` · còn ${c.days_until} ngày` : ''}` : 'chưa có ngày'}</span></div>
        <p>${c.description}</p></li>`)}</ol>`
      : html`<p class="muted">Không có Catalyst nào đang chờ trong các Plan.</p>`}</div></div>`;
}

export const QUADRANTS = {
  leading: ['●', 'Leading'], weakening: ['◆', 'Weakening'], lagging: ['■', 'Lagging'], improving: ['▲', 'Improving'],
};

export function rrgCard() {
  return html`<div class="card"><header><h2 id="h-rrg">Xoay vòng so với ${term('vnindex', 'VN-Index')} (${term('rrg', 'RRG')})</h2></header><div class="in" data-rrg>
    <p class="muted">${term('relative_strength', 'Relative strength')} 26 tuần của các mã có Plan. Tính khá nặng nên chỉ tải khi cần.</p>
    <button class="btn" type="button" data-load-rrg>Tải RRG</button></div></div>`;
}

export function rrgTable(res) {
  const rows = (res.tickers ?? []).filter((t) => !t.error);
  if (!rows.length) return html`<p class="muted">Chưa đủ dữ liệu tuần để tính RRG.</p>`;
  return numTable({ id: 'rrg-tbl', caption: `RRG so với ${res.benchmark}`, stack: false, rows,
    columns: [
      { key: 'ticker', label: 'Ticker', rowHeader: true },
      { key: 'q', label: 'Góc phần tư', cell: (t) => { const [g, l] = QUADRANTS[t.quadrant] ?? ['', t.quadrant]; return html`<span aria-hidden="true">${g}</span> ${l}`; } },
      { key: 'r', label: 'RS-Ratio', term: 'relative_strength', align: 'r', cell: (t) => fmtNumber(t.rs_ratio, 1) },
      { key: 'm', label: 'RS-Momentum', term: 'relative_strength', align: 'r', cell: (t) => fmtNumber(t.rs_momentum, 1) },
    ] });
}

const PARTIAL = { stories: 'Chưa tải được các chuyện tiền lệ.', indices: 'Chưa lấy được Index.', mood: 'Chưa tải được lần quét gần nhất.', heatmap: 'Chưa lấy được giá cho Heatmap.', catalysts: 'Chưa tải được Catalyst.' };

export function marketView({ data, meta }) {
  return html`${storyList(data.stories)}
    ${(meta.partial ?? []).map((k) => html`<p class="notice" role="status">${PARTIAL[k] ?? 'Một phần số liệu chưa tải được.'}</p>`)}
    <div class="tk-grid">
      <div class="span-4 stack">${indicesView(data.indices, data.mood)}${catalystsView(data.catalysts)}</div>
      <div class="span-8 stack">${heatmapView(data.heatmap)}<div data-rrg-slot>${rrgCard()}</div></div>
    </div>`;
}
