// screens/today/view.js — pure views for "Hôm nay" (unit-tested, no DOM).
// AI text is always labelled "AI diễn giải" with a link to the numbers (MASTER §1.4).
import { html } from '../../core/escape.js';
import { fmtDate, fmtPrice, fmtTime } from '../../core/format.js';
import { planChip } from '../../components/evidence.js';
import { DECISION_LABELS } from '../ticker/view.js';

export const PHASES = [
  { key: 'morning', label: 'Sáng', hint: 'Trước phiên' },
  { key: 'session', label: 'Trong phiên', hint: '9:00–15:00' },
  { key: 'eod', label: 'Cuối phiên', hint: 'Sau 15:00' },
];

const URGENCY = { critical: ['chip--bad', 'Làm ngay'], high: ['chip--warn', 'Trong ngày'], medium: ['chip--none', 'Theo dõi'] };
const KIND = {
  triggered_alert: 'Cảnh báo đã kích hoạt',
  overdue_review: 'Quá hạn xem lại',
  upcoming_catalyst: 'Sự kiện sắp tới',
  stop_loss_proximity: 'Gần mức chấp nhận sai',
  stop_loss_breach: 'Đã thủng mức chấp nhận sai',
};

export function phaseNav(current) {
  return html`<div class="phases" role="group" aria-label="Nhịp trong ngày">${PHASES.map((p) => html`<button type="button" class="btn"
    data-phase="${p.key}" aria-pressed="${String(p.key === current)}">${p.label}<small>${p.hint}</small></button>`)}</div>`;
}

export const FEEDBACK = [
  { key: 'acted', label: 'Đã làm theo' },
  { key: 'watching', label: 'Đang theo dõi' },
  { key: 'skipped', label: 'Bỏ qua' },
];

/** "Was this brief useful?" — append-only feedback; `sent` = outcome already sent this session. */
export function feedbackView(id, sent = null) {
  if (!id) return '';
  if (sent) {
    return html`<p class="feedback muted" role="status">Đã ghi nhận: ${FEEDBACK.find((f) => f.key === sent)?.label ?? sent}.</p>`;
  }
  return html`<div class="feedback" role="group" aria-labelledby="fb-${id}"><span id="fb-${id}" class="muted">Bạn làm gì với brief này?</span>
    ${FEEDBACK.map((f) => html`<button type="button" class="btn btn--quiet" data-feedback="${f.key}" data-brief="${id}">${f.label}</button>`)}</div>`;
}

export function briefView(brief, phase, { sent = null } = {}) {
  const which = phase === 'eod' ? 'cuối phiên' : 'sáng nay';
  if (!brief || !(brief.headline || brief.summary)) {
    return html`<div class="card"><header><h2 id="h-brief">Brief ${which}</h2></header><div class="in state">
      <strong>Chưa có brief ${which}.</strong>
      <span>Brief do AI viết từ số liệu đã tính; tạo sẽ tốn một lượt gọi AI.</span>
      <button class="btn" type="button" data-generate="${phase === 'eod' ? 'eod' : 'morning'}">Tạo brief (AI)</button></div></div>`;
  }
  const list = (title, items) => (items.length ? html`<h3>${title}</h3><ul>${items.map((i) => html`<li>${i}</li>`)}</ul>` : '');
  return html`<div class="card brief"><header><h2 id="h-brief">${brief.headline || `Brief ${which}`}</h2>
      ${brief.created_at ? html`<span class="meta">lúc ${fmtTime(brief.created_at)} · ${fmtDate(brief.created_at)}</span>` : ''}</header>
    <div class="in">
      ${brief.summary ? html`<p class="story">${brief.summary}</p>` : ''}
      ${list('Mã đáng chú ý', brief.key_movers)}
      ${list('Cảnh báo trong danh sách theo dõi', brief.watchlist_alerts)}
      ${list('Việc nên làm', brief.action_items)}
      <p class="ai-note"><a href="#/danh-muc">xem số liệu</a></p>
      ${feedbackView(brief.id, sent)}
    </div></div>`;
}

export function attentionView(items) {
  return html`<div class="card"><header><h2 id="h-att">Việc cần làm hôm nay</h2><span class="meta">${items.length} việc</span></header><div class="in">
    ${items.length ? html`<ul class="todo">${items.map((i) => html`<li>
        <div><a class="tk" href="#/ma/${i.ticker}">${i.ticker}</a> <span class="chip ${(URGENCY[i.urgency] ?? URGENCY.medium)[0]}">${(URGENCY[i.urgency] ?? URGENCY.medium)[1]}</span></div>
        <p><b>${KIND[i.kind] ?? i.kind}.</b> ${i.message}</p></li>`)}</ul>`
      : html`<p class="muted">Không có việc gì cần làm ngay.</p>`}</div></div>`;
}

export function plansView(plans, { all = false } = {}) {
  const watch = plans.filter((p) => p.light === 'do' || p.light === 'vang' || p.light == null);
  const rows = all ? plans : watch;
  const ok = plans.length - watch.length;
  return html`<div class="card"><header><h2 id="h-plans">${all ? 'Đèn kế hoạch' : 'Kế hoạch cần xem'}</h2>
      <span class="meta">${plans.length} kế hoạch đang mở</span></header><div class="in">
    ${rows.length ? html`<ul class="todo">${rows.map((p) => html`<li>
        <div><a class="tk" href="#/ma/${p.ticker}">${p.ticker}</a> ${planChip(p.light ?? 'unchecked')}</div>
        ${p.summary ? html`<p>${p.summary}</p>` : ''}</li>`)}</ul>`
      : html`<p class="muted">${plans.length ? 'Mọi kế hoạch đang đúng hướng.' : 'Chưa có kế hoạch nào đang mở.'}</p>`}
    ${!all && ok ? html`<p class="footnote">${ok} kế hoạch khác đang đúng kế hoạch.</p>` : ''}</div></div>`;
}

export function decisionsView(decisions) {
  return html`<div class="card"><header><h2 id="h-dec">Quyết định hôm nay</h2></header><div class="in">
    ${decisions.length ? html`<ol class="journal">${decisions.map((d) => html`<li>
        <div><a class="tk" href="#/ma/${d.ticker}">${d.ticker}</a> <b>${DECISION_LABELS[d.type] ?? d.type}</b>
          <span class="muted">${fmtTime(d.at)}${d.price ? html` · <span class="num">${fmtPrice(d.price)}</span>` : ''}</span></div>
        <p>${d.rationale}</p></li>`)}</ol>`
      : html`<p class="muted">Hôm nay chưa ghi quyết định nào. Ghi từ trang chi tiết của mỗi mã.</p>`}</div></div>`;
}

const PARTIAL = { brief: 'Chưa tải được brief.', attention: 'Chưa tải được việc cần làm.', plans: 'Chưa tải được kế hoạch.', decisions: 'Chưa tải được quyết định hôm nay.' };

export function todayView({ data, meta }, { sent = {} } = {}) {
  const p = data.phase;
  const notices = (meta.partial ?? []).map((k) => html`<p class="notice" role="status">${PARTIAL[k] ?? 'Một phần số liệu chưa tải được.'}</p>`);
  let body;
  if (p === 'morning') {
    body = html`<div class="span-7">${briefView(data.brief, p, { sent: sent[data.brief?.id] ?? null })}</div>
      <div class="span-5 stack">${attentionView(data.attention)}${plansView(data.plans)}</div>`;
  } else if (p === 'session') {
    body = html`<div class="span-7">${attentionView(data.attention)}</div>
      <div class="span-5">${plansView(data.plans)}</div>`;
  } else {
    body = html`<div class="span-7">${briefView(data.brief, p, { sent: sent[data.brief?.id] ?? null })}</div>
      <div class="span-5 stack">${plansView(data.plans, { all: true })}${decisionsView(data.decisions)}</div>`;
  }
  return html`${notices}<div class="tk-grid">${body}</div>`;
}
