// screens/plans/view.js — pure views for "Kế hoạch" (+ Nhật ký, Kiểm chứng). Unit-tested, no DOM.
import { html } from '../../core/escape.js';
import { fmtDate, fmtPct, fmtPrice } from '../../core/format.js';
import { planChip } from '../../components/evidence.js';
import { DECISION_LABELS } from '../ticker/view.js';

export const SECTIONS = [
  { key: 'ke-hoach', path: '/ke-hoach', label: 'Kế hoạch' },
  { key: 'nhat-ky', path: '/ke-hoach/nhat-ky', label: 'Nhật ký' },
  { key: 'kiem-chung', path: '/ke-hoach/kiem-chung', label: 'Kiểm chứng' },
];
const VERDICT = { CORRECT: ['chip--ok', 'Đúng'], INCORRECT: ['chip--bad', 'Sai'], MIXED: ['chip--warn', 'Một phần'] };
const MIN_EVALUATED = 5;

export function subNav(current) {
  return html`<nav class="subnav" aria-label="Mục trong Kế hoạch">${SECTIONS.map((s) => html`<a href="#${s.path}"${
    s.key === current ? html` aria-current="page"` : ''}>${s.label}</a>`)}</nav>`;
}

export function plansList(plans) {
  if (!plans.length) {
    return html`<div class="state"><strong>Chưa có kế hoạch nào đang mở.</strong>
      <button class="btn btn--primary" type="button" data-plan-new>Lập kế hoạch</button>
      <button class="btn" type="button" data-plan-closed>Kế hoạch đã đóng</button></div>`;
  }
  return html`<p class="plan-toolbar"><button class="btn btn--primary" type="button" data-plan-new>Lập kế hoạch mới</button>
    <button class="btn" type="button" data-plan-check>Kiểm tra đèn ngay</button>
    <button class="btn" type="button" data-plan-closed>Kế hoạch đã đóng</button></p>
  <ul class="plan-list">${plans.map((p) => html`<li class="card"><div class="in">
    <div class="plan-head"><a class="tk" href="#/ma/${p.ticker}">${p.ticker}</a>${planChip(p.light ?? 'unchecked')}
      ${p.review_by ? html`<span class="meta">xem lại trước ${fmtDate(p.review_by)}</span>` : ''}</div>
    ${p.summary ? html`<p>${p.summary}</p>` : ''}
    ${p.reasons.length ? html`<ul class="notes">${p.reasons.map((r) => html`<li>${r}</li>`)}</ul>` : ''}
    <dl class="kv">
      ${p.entry_price ? html`<dt>Giá vào</dt><dd>${fmtPrice(p.entry_price)}</dd>` : ''}
      ${p.stop_price ? html`<dt>Mức chấp nhận sai</dt><dd>${fmtPrice(p.stop_price)}</dd>` : ''}
      ${p.target_price ? html`<dt>Mục tiêu</dt><dd>${fmtPrice(p.target_price)}</dd>` : ''}
    </dl>
    <div class="plan-actions"><button class="btn" type="button" data-plan-detail="${p.id}" aria-label="Chi tiết kế hoạch ${p.ticker}">Chi tiết</button>
      <button class="btn" type="button" data-plan-edit="${p.id}" aria-label="Sửa kế hoạch ${p.ticker}">Sửa</button>
      <button class="btn" type="button" data-plan-close="${p.id}" aria-label="Đóng kế hoạch ${p.ticker}">Đóng</button></div></div></li>`)}</ul>`;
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

export function verifyView(tally, accuracy) {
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
        ${accuracy.pretrade_evaluated != null ? html`<p class="footnote">${accuracy.pretrade_evaluated} lời khuyên trước lệnh đã có kết quả · làm theo ${accuracy.pretrade_followed ?? 0} · bỏ qua ${accuracy.pretrade_ignored ?? 0}.</p>` : ''}`
        : html`<p class="muted">Chưa tải được sổ đối chiếu.</p>`}
    </div></div></div></div>`;
}

const PARTIAL = { plans: 'Chưa tải được kế hoạch.', journal: 'Chưa tải được nhật ký.', accuracy: 'Chưa tải được sổ đối chiếu.' };

export function plansView({ data, meta }, section) {
  const notices = (meta.partial ?? []).map((k) => html`<p class="notice" role="status">${PARTIAL[k] ?? 'Một phần số liệu chưa tải được.'}</p>`);
  const body = section === 'nhat-ky' ? journalList(data.journal)
    : section === 'kiem-chung' ? verifyView(data.tally, data.accuracy)
      : plansList(data.plans);
  return html`${notices}${body}`;
}
