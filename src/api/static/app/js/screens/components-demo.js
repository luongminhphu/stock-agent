// /#/_thanh-phan — living style guide: every component with mock data, both themes.
import { html, render } from '../core/escape.js';
import { fmtDate, fmtPct, fmtPrice } from '../core/format.js';
import { freq, kpi, leanChip, planChip, rangeBar, tally } from '../components/evidence.js';
import { numTable } from '../components/num-table.js';
import { renderState } from '../components/state-view.js';
import { openDialog, toast } from '../components/feedback.js';
import { chartFigure, lossMark, winMark } from '../components/chart-figure.js';
import { episodesChart } from '../charts/episodes.js';
import { priceChart } from '../charts/price.js';

const ROWS = [
  { t: 'FPT', px: 124600, chg: '+0,89%', tone: 'up', w: 9, n: 14, p10: -0.11, p90: 0.24, med: 0.078, lean: 'TRUNG_TINH', light: 'xanh' },
  { t: 'HPG', px: 25150, chg: '−2,14%', tone: 'down', w: 4, n: 8, p10: -0.19, p90: 0.15, med: -0.023, lean: 'NGHIENG_TRANH', light: 'vang' },
  { t: 'VNM', px: 61800, chg: '0,00%', tone: 'ref', w: 31, n: 46, p10: -0.08, p90: 0.19, med: 0.052, lean: 'NGHIENG_MUA', light: 'do' },
  { t: 'MWG', px: 65400, chg: '+6,86% trần', tone: 'ceil', w: 0, n: 3, p10: null, p90: null, med: null, lean: 'KHONG_DU_TIEN_LE', light: null },
];

const RETURNS = [-0.14, -0.11, -0.06, -0.03, -0.01, 0.02, 0.05, 0.07, 0.08, 0.09, 0.13, 0.17, 0.24, 0.31];
const RETURNS_MEDIAN = 0.075; // from the API in real screens

function bars() {
  let p = 118000;
  return Array.from({ length: 120 }, (_, i) => {
    p = Math.round(p * (1 + Math.sin(i / 7) * 0.012 + (i % 5 - 2) * 0.002));
    const d = new Date(Date.UTC(2026, 5, 1) + i * 86400000);
    return { date: d.toISOString(), close: p };
  });
}

export function mount(el) {
  const series = bars();
  const last = series[series.length - 1];
  render(el, html`<section class="kitchen">
    <h1 class="page-title" tabindex="-1">Thành phần giao diện</h1>
    <div class="row">${kpi({ label: 'Danh mục', value: fmtPrice(269840000), sub: html`<span class="up chg">+1.371.000</span>` })}
      ${kpi({ label: 'Đợt tiền lệ có lãi (theo tỉ trọng)', value: '62%', sub: '18/29 đợt · nền danh mục 58%' })}</div>
    <div class="card"><div class="in row">${tally(9, 14, { large: true })} ${freq(9, 14)}
      ${leanChip('NGHIENG_MUA')} ${leanChip('NGHIENG_TRANH')} ${leanChip('TRUNG_TINH')} ${leanChip('KHONG_DU_TIEN_LE')}</div>
      <div class="in row">${planChip('xanh')} ${planChip('vang')} ${planChip('do')} ${planChip(null)}
        ${tally(0, 3)} ${freq(0, 3)}</div></div>
    <div class="card"><header><h2>Bảng số</h2></header><div class="in">${numTable({
      id: 'demo', caption: 'Danh mục mẫu',
      columns: [
        { key: 't', label: 'Mã', rowHeader: true },
        { key: 'px', label: 'Giá', align: 'r', cell: (r) => html`${fmtPrice(r.px)}<br><small class="chg ${r.tone}">${r.chg}</small>` },
        { key: 'ev', label: 'Bằng chứng', cell: (r) => html`${tally(r.w, r.n)} ${freq(r.w, r.n)}` },
        { key: 'rg', label: 'Khoảng 120 phiên', cell: (r) => rangeBar({ p10: r.p10, p90: r.p90, median: r.med }) },
        { key: 'lean', label: 'Gợi ý', cell: (r) => leanChip(r.lean) },
        { key: 'light', label: 'Kế hoạch', cell: (r) => planChip(r.light) },
      ],
      rows: ROWS,
    })}</div></div>
    <div class="card"><header><h2>Giá 120 phiên</h2></header><div class="in">${chartFigure({
      id: 'price',
      summary: `Giá đóng cửa 120 phiên, phiên cuối ${fmtDate(last.date)}: ${fmtPrice(last.close)}. Mức sai 108.000, mục tiêu 138.000.`,
      table: {
        caption: 'Giá đóng cửa từng phiên',
        columns: [{ key: 'd', label: 'Phiên', cell: (b) => fmtDate(b.date) }, { key: 'c', label: 'Giá đóng cửa', align: 'r', cell: (b) => fmtPrice(b.close) }],
        rows: series.slice().reverse(),
      },
    })}</div></div>
    <div class="card"><header><h2>Kết quả từng đợt</h2></header><div class="in">${chartFigure({
      id: 'episodes',
      summary: html`${winMark}lãi ${lossMark}lỗ · 9/14 đợt có lãi, trung vị ${fmtPct(RETURNS_MEDIAN)}`,
      table: {
        caption: 'Kết quả từng đợt tiền lệ',
        columns: [{ key: 'i', label: 'Đợt', cell: (r) => r.i }, { key: 'v', label: 'Kết quả', align: 'r', cell: (r) => fmtPct(r.v) }],
        rows: RETURNS.map((v, i) => ({ i: i + 1, v })),
      },
    })}</div></div>
    <div class="row" data-states></div>
    <div class="row"><button class="btn" type="button" data-toast>Toast</button>
      <button class="btn" type="button" data-toast-error>Toast lỗi</button>
      <button class="btn btn--primary" type="button" data-dialog>Mở dialog</button></div>
  </section>`);
  const disposers = [
    priceChart(el.querySelector('[data-chart="price"]'), { bars: series, label: 'Giá 120 phiên', levels: [
      { value: 108000, label: 'Mức sai', tone: 'down' }, { value: 138000, label: 'Mục tiêu', tone: 'up' }] }),
    episodesChart(el.querySelector('[data-chart="episodes"]'), { returns: RETURNS, median: RETURNS_MEDIAN }),
  ];
  const states = el.querySelector('[data-states]');
  for (const st of [{ status: 'loading' }, { status: 'empty' }, { status: 'error', error: { message: 'Máy chủ tạm thời không phản hồi (mã lỗi a1b2c3d4).' } }]) {
    const box = document.createElement('div');
    box.className = 'card state-demo';
    states.append(box);
    renderState(box, st, { empty: 'Chưa có mã nào trong danh mục.', onRetry: () => toast('Đang tải lại…') });
  }
  el.querySelector('[data-toast]').addEventListener('click', () => toast('Đã lưu kế hoạch FPT.'));
  el.querySelector('[data-toast-error]').addEventListener('click', () => toast('Không lưu được kế hoạch (mã lỗi a1b2c3d4).', { error: true }));
  el.querySelector('[data-dialog]').addEventListener('click', () => openDialog({ title: 'Ghi quyết định', body: html`<p>Nội dung dialog (native &lt;dialog&gt;).</p>` }));
  return () => disposers.forEach((d) => d());
}
