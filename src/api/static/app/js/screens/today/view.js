// screens/today/view.js — pure views for "Hôm nay" (unit-tested, no DOM).
// AI text is always labelled ("AI diễn giải số liệu" vs "Tóm tắt tự động") with a link to the
// numbers (MASTER §1.4). The brief never carries a market lean: `sentiment` is not rendered.
import { html } from '../../core/escape.js';
import { fmtDate, fmtPrice, fmtTime } from '../../core/format.js';
import { planChip } from '../../components/evidence.js';
import { DECISION_LABELS } from '../ticker/view.js';
import { term } from '../../components/term.js';
import { explainSlot } from '../../components/explain.js';

export const PHASES = [
  { key: 'morning', label: 'Sáng', hint: 'Trước phiên' },
  { key: 'session', label: 'Trong phiên', hint: '9:00–15:00' },
  { key: 'eod', label: 'Cuối phiên', hint: 'Sau 15:00' },
];

const URGENCY = { critical: ['chip--bad', 'Làm ngay'], high: ['chip--warn', 'Trong ngày'], medium: ['chip--none', 'Theo dõi'] };
const KIND = {
  triggered_alert: 'Alert đã kích hoạt',
  overdue_review: 'Quá hạn xem lại',
  upcoming_catalyst: 'Catalyst sắp tới',
  stop_loss_proximity: 'Gần Stop-loss',
  stop_loss_breach: 'Đã thủng Stop-loss',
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

/** Below this many sessions of history a percentile says little (owner rule: warn when n < 30). */
export const MIN_HISTORY = 30;

const BAND = {
  low: 'Thấp bất thường',
  high: 'Cao bất thường',
};

/** One metric at an extreme of its own history; falls back to the stored sentence. */
export function extremeItem(x) {
  if (!x.metric || x.value == null || !x.side) return html`<li class="extreme"><p>${x.line}</p></li>`;
  const who = x.ticker && x.ticker !== 'VNINDEX' ? html`<a class="tk" href="#/ma/${x.ticker}">${x.ticker}</a> ` : '';
  const few = x.n != null && x.n < MIN_HISTORY;
  const basis = x.frequency ?? (x.n != null ? `${x.n} phiên lịch sử${x.period ? ` ${x.period}` : ''}` : null);
  return html`<li class="extreme">
    <div class="extreme-head">${who}<span>${x.metric}</span> <b class="num">${x.value}</b>
      <span class="chip chip--none">${BAND[x.side] ?? x.side}${x.band ? ` (${x.band})` : ''}</span></div>
    ${basis ? html`<p class="muted">${basis}.</p>` : ''}
    ${few ? html`<p class="footnote warn-few">Chỉ có ${x.n} phiên lịch sử — dưới ${MIN_HISTORY}, chưa đủ để kết luận.</p>` : ''}</li>`;
}

/** "−8,5%" → −0.085, "2,10 lần" → 2.1 (display strings from the stored brief line). */
export function parseShown(value) {
  if (typeof value !== 'string') return null;
  const m = value.replace(/\u2212/g, '-').match(/-?[\d.]+(?:,\d+)?/);
  if (!m) return null;
  const n = Number(m[0].replace(/\./g, '').replace(',', '.'));
  if (!Number.isFinite(n)) return null;
  return value.includes('%') ? n / 100 : n;
}

/** Numbers behind the extremes list: value, side (1 = ≥P95, 0 = ≤P5) and history length. */
export function extremesNumbers(items) {
  const xs = items.filter((x) => x.metric && x.side).map((x) => ({ value: parseShown(x.value), high: x.side === 'high' ? 1 : 0, n: x.n }));
  return xs.length ? { count: xs.length, items: xs } : null;
}

export function extremesView(items = []) {
  return html`<section class="extremes" aria-labelledby="h-ext"><h3 id="h-ext">Chỉ số ở mức cực đoan so với lịch sử</h3>
    ${items.length ? html`<ul class="extreme-list">${items.map(extremeItem)}</ul>`
      : html`<p class="muted">Không có chỉ số nào ở mức cực đoan so với lịch sử.</p>`}
    <p class="footnote">So mỗi chỉ số với lịch sử của chính nó (${term('percentile', '≤P5 hoặc ≥P95')}) — mô tả, không phải dự báo hay khuyến nghị.</p>
    ${explainSlot('extremes', extremesNumbers(items))}</section>`;
}

export function briefView(brief, phase, { sent = null } = {}) {
  const which = phase === 'eod' ? 'cuối phiên' : 'sáng nay';
  if (!brief || !(brief.headline || brief.summary)) {
    return html`<div class="card"><header><h2 id="h-brief">Brief ${which}</h2></header><div class="in state">
      <strong>Chưa có brief ${which}.</strong>
      <span>Brief do AI viết từ số liệu đã tính; tạo sẽ tốn một lượt gọi AI.</span>
      <button class="btn" type="button" data-generate="${phase === 'eod' ? 'eod' : 'morning'}">Tạo brief (AI)</button></div></div>`;
  }
  const ai = brief.summary_source === 'ai';
  return html`<div class="card brief"><header><h2 id="h-brief">${brief.headline || `Brief ${which}`}</h2>
      ${brief.created_at ? html`<span class="meta">lúc ${fmtTime(brief.created_at)} · ${fmtDate(brief.created_at)}</span>` : ''}</header>
    <div class="in">
      ${brief.summary ? html`<p class="src-label">${ai ? 'AI diễn giải số liệu' : 'Tóm tắt tự động'}</p><p class="story">${brief.summary}</p>` : ''}
      ${brief.format === 'extremes' ? extremesView(brief.extremes ?? []) : ''}
      <p class="footnote"><a href="#/danh-muc">xem số liệu</a></p>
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
  return html`<div class="card"><header><h2 id="h-plans">${all ? term('plan_status', 'Plan status') : html`${term('plan', 'Plan')} cần xem`}</h2>
      <span class="meta">${plans.length} Plan đang mở</span></header><div class="in">
    ${rows.length ? html`<ul class="todo">${rows.map((p) => html`<li>
        <div><a class="tk" href="#/ma/${p.ticker}">${p.ticker}</a> ${planChip(p.light ?? 'unchecked')}</div>
        ${p.summary ? html`<p>${p.summary}</p>` : ''}</li>`)}</ul>`
      : html`<p class="muted">${plans.length ? 'Mọi Plan đang đúng hướng.' : 'Chưa có Plan nào đang mở.'}</p>`}
    ${!all && ok ? html`<p class="footnote">${ok} Plan khác đang đúng Plan.</p>` : ''}</div></div>`;
}

export function decisionsView(decisions) {
  return html`<div class="card"><header><h2 id="h-dec">Quyết định hôm nay</h2></header><div class="in">
    ${decisions.length ? html`<ol class="journal">${decisions.map((d) => html`<li>
        <div><a class="tk" href="#/ma/${d.ticker}">${d.ticker}</a> <b>${DECISION_LABELS[d.type] ?? d.type}</b>
          <span class="muted">${fmtTime(d.at)}${d.price ? html` · <span class="num">${fmtPrice(d.price)}</span>` : ''}</span></div>
        <p>${d.rationale}</p></li>`)}</ol>`
      : html`<p class="muted">Hôm nay chưa ghi quyết định nào. Ghi từ trang chi tiết của mỗi mã.</p>`}</div></div>`;
}

const PARTIAL = { brief: 'Chưa tải được brief.', attention: 'Chưa tải được việc cần làm.', plans: 'Chưa tải được Plan.', decisions: 'Chưa tải được quyết định hôm nay.' };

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
