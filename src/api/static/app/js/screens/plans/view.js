// screens/plans/view.js — pure views for "Kế hoạch" (+ Nhật ký, Kiểm chứng). Unit-tested, no DOM.
import { html } from '../../core/escape.js';
import { fmtDate, fmtNumber, fmtPct, fmtPrice } from '../../core/format.js';
import { planChip } from '../../components/evidence.js';
import { numTable } from '../../components/num-table.js';
import { DECISION_LABELS } from '../ticker/view.js';
import { term } from '../../components/term.js';
import { explainSlot } from '../../components/explain.js';

export const SECTIONS = [
  { key: 'ke-hoach', path: '/ke-hoach', label: 'Plan' },
  { key: 'nhat-ky', path: '/ke-hoach/nhat-ky', label: 'Nhật ký' },
  { key: 'kiem-chung', path: '/ke-hoach/kiem-chung', label: 'Accuracy' },
];
const VERDICT = { CORRECT: ['chip--ok', 'Đúng'], INCORRECT: ['chip--bad', 'Sai'], MIXED: ['chip--warn', 'Một phần'] };
const MIN_EVALUATED = 5;
/** Below this many closed trades the numbers describe, they do not conclude (owner rule). */
export const MIN_TRADES = 30;

export function subNav(current) {
  return html`<nav class="subnav" aria-label="Mục trong Plan">${SECTIONS.map((s) => html`<a href="#${s.path}"${
    s.key === current ? html` aria-current="page"` : ''}>${s.label}</a>`)}</nav>`;
}

export function plansList(plans) {
  if (!plans.length) {
    return html`<div class="state"><strong>Chưa có Plan nào đang mở.</strong>
      <button class="btn btn--primary" type="button" data-plan-new>Lập Plan</button>
      <button class="btn" type="button" data-plan-closed>Plan đã đóng</button></div>`;
  }
  return html`<p class="plan-toolbar"><button class="btn btn--primary" type="button" data-plan-new>Lập Plan mới</button>
    <button class="btn" type="button" data-plan-check>Kiểm tra Plan status ngay</button>
    <button class="btn" type="button" data-plan-closed>Plan đã đóng</button></p>
  <ul class="plan-list">${plans.map((p) => html`<li class="card"><div class="in">
    <div class="plan-head"><a class="tk" href="#/ma/${p.ticker}">${p.ticker}</a>${planChip(p.light ?? 'unchecked')}
      ${p.review_by ? html`<span class="meta">xem lại trước ${fmtDate(p.review_by)}</span>` : ''}</div>
    ${p.summary ? html`<p>${p.summary}</p>` : ''}
    ${p.reasons.length ? html`<ul class="notes">${p.reasons.map((r) => html`<li>${r}</li>`)}</ul>` : ''}
    <dl class="kv">
      ${p.entry_price ? html`<dt>Entry</dt><dd>${fmtPrice(p.entry_price)}</dd>` : ''}
      ${p.stop_price ? html`<dt>Stop-loss</dt><dd>${fmtPrice(p.stop_price)}</dd>` : ''}
      ${p.target_price ? html`<dt>Target</dt><dd>${fmtPrice(p.target_price)}</dd>` : ''}
    </dl>
    <div class="plan-actions"><button class="btn" type="button" data-plan-detail="${p.id}" aria-label="Chi tiết Plan ${p.ticker}">Chi tiết</button>
      <button class="btn" type="button" data-plan-edit="${p.id}" aria-label="Sửa Plan ${p.ticker}">Sửa</button>
      <button class="btn" type="button" data-plan-close="${p.id}" aria-label="Đóng Plan ${p.ticker}">Đóng</button></div></div></li>`)}</ul>`;
}

export function journalList(journal) {
  if (!journal.length) return html`<p class="muted">Chưa ghi quyết định nào. Ghi từ trang chi tiết của mỗi mã.</p>`;
  return html`<div class="card"><div class="in"><ol class="journal">${journal.map((j) => html`<li>
    <div><a class="tk" href="#/ma/${j.ticker}">${j.ticker}</a> <b>${DECISION_LABELS[j.type] ?? j.type}</b>
      <span class="muted">${fmtDate(j.at)}${j.price ? html` · <span class="num">${fmtPrice(j.price)}</span>` : ''}</span>
      ${j.verdict ? html`<span class="chip ${VERDICT[j.verdict]?.[0] ?? 'chip--none'}">${VERDICT[j.verdict]?.[1] ?? j.verdict}${j.pnl != null ? ` ${fmtPct(j.pnl)}` : ''}</span>`
        : html`<span class="chip chip--none">Chưa có kết quả</span>`}</div>
    <p>${j.rationale}</p>
    ${j.lesson ? html`<p class="ai-note lesson">Bài học: ${j.lesson}</p>` : ''}
    ${!j.verdict ? html`<div class="row-actions"><button class="btn btn--quiet" type="button" data-evaluate="${j.id}" aria-label="Chấm kết quả quyết định ${j.ticker} ngày ${fmtDate(j.at)}">Chấm kết quả</button></div>`
      : !j.lesson ? html`<div class="row-actions"><button class="btn btn--quiet" type="button" data-replay="${j.id}" aria-label="Rút bài học bằng AI cho quyết định ${j.ticker} ngày ${fmtDate(j.at)}">Rút bài học (AI)</button></div>` : ''}</li>`)}</ol></div></div>`;
}

/** Signed VND: 1250000 → "+1.250.000", −80000 → "−80.000". */
export function fmtSignedVnd(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  const s = fmtPrice(v);
  return Math.round(Number(v)) > 0 ? `+${s}` : s;
}

const toneOf = (v) => (v == null ? '' : v > 0 ? 'up' : v < 0 ? 'down' : 'ref');
const signedPct = (v) => (v == null ? '—' : html`<span class="chg ${toneOf(v)}">${fmtPct(v)}</span>`);
const days = (v) => (v == null ? '—' : `${fmtNumber(v, v < 10 ? 1 : 0)} ngày`);

function benchmarksTable(rows) {
  return numTable({
    id: 'dstat-bench',
    caption: 'So với cùng dòng tiền bỏ vào chỉ số',
    columns: [
      { key: 'name', label: 'So với', rowHeader: true },
      { key: 'n', label: 'Số lệnh', align: 'r', cell: (b) => String(b.n_trades) },
      { key: 'mine', label: 'Lệnh thật', align: 'r', cell: (b) => (b.available ? signedPct(b.trades_return) : '—') },
      { key: 'bench', label: 'Nếu mua chỉ số', align: 'r', cell: (b) => (b.available ? signedPct(b.benchmark_return) : '—') },
      { key: 'note', label: 'Ghi chú', cell: (b) => (b.available ? (b.n_excluded ? `${b.n_excluded} lệnh không so được` : '') : (b.reason ?? 'Chưa so được.')) },
    ],
    rows,
  });
}

/** Explainer numbers: counts, rates and holding days only — never VND amounts. */
export function decisionNumbers(st) {
  if (!st?.available) return null;
  return {
    n: st.n, wins: st.wins, win_rate: st.win_rate, expectancy_return: st.expectancy_return,
    avg_hold_winners_days: st.avg_hold_winners_days, avg_hold_losers_days: st.avg_hold_losers_days,
    benchmarks: (st.benchmarks ?? []).filter((b) => b.available).map((b) => ({ n_trades: b.n_trades, trades_return: b.trades_return, benchmark_return: b.benchmark_return })),
  };
}

/** "Nhật ký quyết định qua các con số": real closed trades (FIFO). null → nothing. */
export function decisionStatsCard(st) {
  if (!st) return '';
  const period = st.period ? `từ ${fmtDate(st.period.start)} đến ${fmtDate(st.period.end)}` : '';
  const head = html`<header><h2 id="h-dstat">Nhật ký quyết định qua các con số</h2>${period ? html`<span class="meta">${period}</span>` : ''}</header>`;
  if (!st.available) return html`<div class="card dstat">${head}<div class="in"><p class="answer-sm">${st.summary}</p></div></div>`;
  const few = st.n < MIN_TRADES;
  return html`<div class="card dstat">${head}<div class="in">
    <p class="answer-sm">${st.summary}</p>
    <dl class="kv">
      <dt>${term('win_rate', 'Win rate')}</dt><dd>${st.frequency ?? `${st.wins}/${st.n} lệnh có lãi`}${st.win_rate != null ? html`<small>${fmtPct(st.win_rate, { sign: false, digits: 0 })} · ${st.n} lệnh đã đóng</small>` : ''}</dd>
      <dt>${term('expectancy', 'Expectancy')} mỗi lệnh</dt><dd><span class="chg ${toneOf(st.expectancy)}">${fmtSignedVnd(st.expectancy)} ₫</span>${st.expectancy_return != null ? html`<small>${fmtPct(st.expectancy_return)} mỗi lệnh</small>` : ''}</dd>
      <dt>Thời gian nắm trung bình</dt><dd>lệnh lãi ${days(st.avg_hold_winners_days)} · lệnh lỗ ${days(st.avg_hold_losers_days)}</dd>
    </dl>
    ${st.losers_held_longer ? html`<p class="dstat-note">Lệnh lỗ được giữ lâu hơn lệnh lãi: trung bình ${days(st.avg_hold_losers_days)} so với ${days(st.avg_hold_winners_days)}.</p>` : ''}
    ${st.benchmarks?.length ? benchmarksTable(st.benchmarks) : ''}
    ${few ? html`<p class="footnote">Mới có ${st.n} lệnh đã đóng — dưới ${MIN_TRADES} lệnh, các con số chỉ mô tả, chưa đủ để kết luận.</p>` : ''}
    ${st.warnings?.length ? html`<ul class="notes">${st.warnings.map((w) => html`<li>${w}</li>`)}</ul>` : ''}
    <p class="footnote">Thống kê lệnh đã đóng (khớp FIFO) — không phải dự báo, không phải khuyến nghị.</p>
    ${explainSlot('decision_stats', decisionNumbers(st))}
  </div></div>`;
}

export function verifyView(tally, accuracy, decisionStats = null) {
  const t = tally;
  const sentence = t.evaluated
    ? html`Trong <b>${t.evaluated}</b> quyết định đã có kết quả: <b>${t.correct}</b> đúng, <b>${t.incorrect}</b> sai${t.mixed ? html`, <b>${t.mixed}</b> một phần` : ''}.`
    : 'Chưa có quyết định nào được đánh giá kết quả.';
  return html`<div class="tk-grid">
    <div class="span-7"><div class="card"><header><h2 id="h-tally">Quyết định của tôi đúng đến đâu</h2></header><div class="in">
      <p class="answer">${sentence}</p>
      ${t.evaluated && t.evaluated < MIN_EVALUATED ? html`<p class="footnote">Dưới ${MIN_EVALUATED} quyết định — chưa đủ để kết luận về kỷ luật hay phán đoán.</p>` : ''}
      ${t.pending ? html`<p class="muted">${t.pending} quyết định đang chờ đủ thời gian để đánh giá.</p>` : ''}
    </div></div></div>
    <div class="span-5"><div class="card"><header><h2 id="h-acc">Đối chiếu với lời khuyên AI</h2>
      ${accuracy?.days ? html`<span class="meta">${accuracy.days} ngày gần nhất</span>` : ''}</header><div class="in">
      ${accuracy ? html`<p><b>${accuracy.headline}</b></p><p class="muted">${accuracy.detail}</p>
        ${accuracy.pretrade_evaluated != null ? html`<p class="footnote">${accuracy.pretrade_evaluated} lời khuyên Pre-trade check đã có kết quả · làm theo ${accuracy.pretrade_followed ?? 0} · bỏ qua ${accuracy.pretrade_ignored ?? 0}.</p>` : ''}`
        : html`<p class="muted">Chưa tải được sổ đối chiếu.</p>`}
    </div></div></div>
    ${decisionStats ? html`<div class="span-12">${decisionStatsCard(decisionStats)}</div>` : ''}</div>`;
}

const PARTIAL = { plans: 'Chưa tải được Plan.', journal: 'Chưa tải được nhật ký.', accuracy: 'Chưa tải được sổ đối chiếu.',
  decision_stats: 'Chưa tính được nhật ký quyết định qua các con số.' };

export function plansView({ data, meta }, section) {
  const notices = (meta.partial ?? []).map((k) => html`<p class="notice" role="status">${PARTIAL[k] ?? 'Một phần số liệu chưa tải được.'}</p>`);
  const body = section === 'nhat-ky' ? journalList(data.journal)
    : section === 'kiem-chung' ? verifyView(data.tally, data.accuracy, data.decision_stats ?? null)
      : plansList(data.plans);
  return html`${notices}${body}`;
}
