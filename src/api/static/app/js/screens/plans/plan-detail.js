// plan-detail.js — one plan's details in a side drawer (reads + writes keep v1 paths, plan §3.5):
//   read:   GET /api/v1/thesis/{id} (beliefs = assumptions, events = catalysts),
//           GET /api/v1/thesis/{id}/reviews/latest, GET /api/v1/thesis/{id}/recommendations
//   beliefs POST|PATCH|DELETE /api/v1/thesis/{id}/assumptions[/{aid}]
//   events  POST|PATCH|DELETE /api/v1/thesis/{id}/catalysts[/{cid}]
//   AI      POST /api/v1/plans/{id}/explain · POST /api/v1/thesis/{id}/review (opt-in, labelled AI)
//           POST /api/v1/thesis/{id}/recommendations/{rid}/apply {action: accept|reject}
//   status  POST /api/v1/thesis/{id}/invalidate · DELETE /api/v1/thesis/{id} (confirmed)
// Closed plans: GET /api/v1/thesis?status=closed|invalidated → POST …/{id}/reactivate or DELETE.
import { get, post, request } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { fmtDate, fmtPct, fmtPrice } from '../../core/format.js';
import { openDialog, toast } from '../../components/feedback.js';
import { aiErrorMessage, confirmDialog, field, formDialog, pending, showFieldErrors, wireSummary } from '../../components/form-field.js';

export const BELIEF_STATUS = {
  pending: ['chip--none', 'Chưa kiểm'], valid: ['chip--ok', 'Đang đúng'], uncertain: ['chip--warn', 'Chưa chắc'],
  needs_monitoring: ['chip--warn', 'Cần theo dõi'], invalid: ['chip--bad', 'Đã sai'],
};
export const EVENT_STATUS = {
  pending: ['chip--none', 'Đang chờ'], triggered: ['chip--ok', 'Đã xảy ra'], expired: ['chip--warn', 'Quá hạn'], cancelled: ['chip--bad', 'Đã huỷ'],
};
const VERDICT = { BULLISH: 'Nghiêng tích cực', BEARISH: 'Nghiêng tiêu cực', NEUTRAL: 'Trung tính', WATCHLIST: 'Chỉ theo dõi' };
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const chip = (map, k) => html`<span class="chip ${(map[k] ?? map.pending)[0]}">${(map[k] ?? map.pending)[1]}</span>`;

function textErrors(v) {
  const errors = {};
  const description = String(v.description ?? '').trim();
  const note = String(v.note ?? '').trim();
  if (!description) errors.description = 'Ghi nội dung — một câu ngắn là đủ.';
  else if (description.length > 1000) errors.description = 'Nội dung dài quá 1.000 ký tự.';
  if (note.length > 2000) errors.note = 'Ghi chú dài quá 2.000 ký tự.';
  return { errors, description, note };
}

/** Pure: belief (assumption) form → POST body, or PATCH body with only changes when `current` is given. */
export function buildBelief(v, current = null) {
  const { errors, description, note } = textErrors(v);
  if (!BELIEF_STATUS[v.status]) errors.status = 'Chọn trạng thái.';
  if (Object.keys(errors).length) return { errors };
  if (!current) return { body: { description, status: v.status, ...(note ? { note } : {}) } };
  const body = {};
  if (description !== current.description) body.description = description;
  if (v.status !== current.status) body.status = v.status;
  if (note !== (current.note ?? '')) body.note = note;
  return { body };
}

/** Pure: event (catalyst) form → POST / PATCH body. Date input "YYYY-MM-DD" → midnight datetime. */
export function buildEvent(v, current = null) {
  const { errors, description, note } = textErrors(v);
  if (!EVENT_STATUS[v.status]) errors.status = 'Chọn trạng thái.';
  if (v.expected_date && !DATE_RE.test(v.expected_date)) errors.expected_date = 'Chọn ngày hợp lệ.';
  if (Object.keys(errors).length) return { errors };
  const date = v.expected_date ? `${v.expected_date}T00:00:00` : null;
  if (!current) return { body: { description, status: v.status, ...(date ? { expected_date: date } : {}), ...(note ? { note } : {}) } };
  const body = {};
  if (description !== current.description) body.description = description;
  if (v.status !== current.status) body.status = v.status;
  if (date && v.expected_date !== String(current.expected_date ?? '').slice(0, 10)) body.expected_date = date;
  if (note !== (current.note ?? '')) body.note = note;
  return { body };
}

// ── pure views ────────────────────────────────────────────────────────────────

export function beliefsView(items) {
  return html`<section class="detail-sec" aria-labelledby="pd-beliefs"><header><h3 id="pd-beliefs">Điều tôi tin</h3>
      <button class="btn" type="button" data-add="belief">Thêm điều tôi tin</button></header>
    ${items.length ? html`<ul class="todo">${items.map((a) => html`<li><div>${chip(BELIEF_STATUS, a.status)}<span>${a.description}</span></div>
        ${a.note ? html`<p class="muted">${a.note}</p>` : ''}
        <div class="row-actions"><button class="btn btn--quiet" type="button" data-edit-belief="${a.id}">Sửa</button>
          <button class="btn btn--quiet" type="button" data-del-belief="${a.id}" aria-label="Xoá điều tôi tin: ${a.description}">Xoá</button></div></li>`)}</ul>`
      : html`<p class="muted">Chưa ghi điều gì. Ghi điều bạn tin để sau đối chiếu.</p>`}</section>`;
}

export function eventsView(items) {
  return html`<section class="detail-sec" aria-labelledby="pd-events"><header><h3 id="pd-events">Sự kiện đang chờ</h3>
      <button class="btn" type="button" data-add="event">Thêm sự kiện</button></header>
    ${items.length ? html`<ul class="todo">${items.map((c) => html`<li><div>${chip(EVENT_STATUS, c.status)}<span>${c.description}</span>
          ${c.expected_date ? html`<span class="muted">dự kiến ${fmtDate(c.expected_date)}</span>` : ''}</div>
        ${c.note ? html`<p class="muted">${c.note}</p>` : ''}
        <div class="row-actions"><button class="btn btn--quiet" type="button" data-edit-event="${c.id}">Sửa</button>
          <button class="btn btn--quiet" type="button" data-del-event="${c.id}" aria-label="Xoá sự kiện: ${c.description}">Xoá</button></div></li>`)}</ul>`
      : html`<p class="muted">Chưa có sự kiện nào.</p>`}</section>`;
}

export function explainView(d) {
  const list = (title, xs) => (xs?.length ? html`<h4>${title}</h4><ul class="notes">${xs.map((x) => html`<li>${x}</li>`)}</ul>` : '');
  return html`<div class="advice"><p class="ai-note">AI đọc các số liệu đã tính của kế hoạch</p>
    ${d.tom_tat ? html`<p>${d.tom_tat}</p>` : ''}${list('Vì sao', d.vi_sao)}${list('Điều nên xem', d.dieu_can_xem)}
    <p class="footnote">${d.luu_y || 'AI chỉ diễn giải số liệu đã tính, không phải lời khuyên mua bán.'}</p></div>`;
}

export function reviewView(r, recs = []) {
  if (!r) return html`<p class="muted">Chưa có lần AI xem lại nào.</p>`;
  const list = (title, xs) => (xs?.length ? html`<h4>${title}</h4><ul class="notes">${xs.map((x) => html`<li>${x}</li>`)}</ul>` : '');
  return html`<div class="advice"><p class="ai-note">${VERDICT[r.verdict] ?? r.verdict} · lúc ${fmtDate(r.reviewed_at)}${
      r.reviewed_price ? ` · giá ${fmtPrice(r.reviewed_price)}` : ''}</p>
    <p>${r.reasoning}</p>
    ${list('Tín hiệu rủi ro', r.risk_signals)}${list('Cần theo dõi tiếp', r.next_watch_items)}
    ${r.confidence != null ? html`<p class="footnote">Độ chắc do AI tự chấm: ${fmtPct(r.confidence, { sign: false, digits: 0 })} — không phải xác suất từ tiền lệ.</p>` : ''}
    ${recs.length ? html`<h4>AI đề xuất đổi trạng thái</h4><ul class="todo">${recs.map((x) => html`<li>
      <div><span>${x.target_description}</span> → ${chip(x.target_type === 'catalyst' ? EVENT_STATUS : BELIEF_STATUS, x.recommended_status)}</div>
      <p class="muted">${x.reason}</p>
      <div class="row-actions"><button class="btn btn--quiet" type="button" data-rec="${x.id}" data-action="accept">Áp dụng</button>
        <button class="btn btn--quiet" type="button" data-rec="${x.id}" data-action="reject">Bỏ qua</button></div></li>`)}</ul>` : ''}</div>`;
}

export function detailView(t, { review = null, recs = [] } = {}) {
  return html`<div class="detail">
    <dl class="kv">
      ${t.entry_price ? html`<dt>Giá vào</dt><dd>${fmtPrice(t.entry_price)}</dd>` : ''}
      ${t.stop_loss ? html`<dt>Mức chấp nhận sai</dt><dd>${fmtPrice(t.stop_loss)}</dd>` : ''}
      ${t.target_price ? html`<dt>Mục tiêu</dt><dd>${fmtPrice(t.target_price)}</dd>` : ''}
      <dt>Lập ngày</dt><dd>${fmtDate(t.created_at)}</dd>
    </dl>
    ${beliefsView(t.assumptions ?? [])}
    ${eventsView(t.catalysts ?? [])}
    <section class="detail-sec" aria-labelledby="pd-ai"><header><h3 id="pd-ai">AI diễn giải</h3></header>
      <p class="muted">Chỉ chạy khi bấm; mỗi lần tốn một lượt gọi AI. AI không đổi số liệu hay kế hoạch.</p>
      <div class="row-actions"><button class="btn" type="button" data-ai="explain">Giải thích kế hoạch (AI)</button>
        <button class="btn" type="button" data-ai="review">AI xem lại kế hoạch</button></div>
      <div data-ai-out aria-live="polite"></div>
      <h4>Lần AI xem lại gần nhất</h4><div data-review>${reviewView(review, recs)}</div></section>
    <section class="detail-sec" aria-labelledby="pd-status"><header><h3 id="pd-status">Kết thúc kế hoạch</h3></header>
      <div class="row-actions"><button class="btn" type="button" data-status="invalidate">Đánh dấu kế hoạch đã sai</button>
        <button class="btn btn--danger" type="button" data-status="delete">Xoá kế hoạch</button></div>
      <p class="footnote">“Đóng kế hoạch” nằm ở thẻ kế hoạch. Xoá sẽ xoá luôn điều tôi tin, sự kiện và các lần AI xem lại.</p></section>
  </div>`;
}

// ── dialogs ──────────────────────────────────────────────────────────────────

function itemDialog({ kind, thesisId, current = null, onSaved }) {
  const isBelief = kind === 'belief';
  const P = isBelief ? 'pdb' : 'pde';
  const map = isBelief ? BELIEF_STATUS : EVENT_STATUS;
  const what = isBelief ? 'điều tôi tin' : 'sự kiện';
  const d = formDialog(P, `${current ? 'Sửa' : 'Thêm'} ${what}`, html`<form class="in form" novalidate>
    <div class="error-summary" role="alert" tabindex="-1" hidden></div>
    ${field(P, 'description', isBelief ? 'Điều tôi tin' : 'Sự kiện', html`<textarea id="${P}-description" name="description" rows="2" maxlength="1000" required
      aria-describedby="${P}-description-err">${current?.description ?? ''}</textarea>`)}
    <div class="field-row">
      ${field(P, 'status', 'Trạng thái', html`<select id="${P}-status" name="status" aria-describedby="${P}-status-err">${Object.entries(map).map(([k, [, label]]) => html`<option value="${k}"${
        (current?.status ?? 'pending') === k ? html` selected` : ''}>${label}</option>`)}</select>`)}
      ${isBelief ? '' : field(P, 'expected_date', 'Ngày dự kiến', html`<input id="${P}-expected_date" name="expected_date" type="date"
        value="${String(current?.expected_date ?? '').slice(0, 10)}" aria-describedby="${P}-expected_date-err">`)}
    </div>
    ${field(P, 'note', 'Ghi chú (tuỳ chọn)', html`<textarea id="${P}-note" name="note" rows="2" maxlength="2000" aria-describedby="${P}-note-err">${current?.note ?? ''}</textarea>`)}
    <div class="form-actions"><button class="btn btn--primary" type="submit">${current ? 'Lưu thay đổi' : `Thêm ${what}`}</button></div></form>`);
  const form = d.querySelector('form');
  const summary = d.querySelector('.error-summary');
  const submit = form.querySelector('[type="submit"]');
  wireSummary(d, summary);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(form));
    const { body, errors } = (isBelief ? buildBelief : buildEvent)(v, current);
    if (errors) { showFieldErrors(form, summary, P, errors); return; }
    if (!Object.keys(body).length) { d.close(); return; }
    showFieldErrors(form, summary, P, {});
    const restore = pending(submit, 'Đang lưu…');
    const base = `/api/v1/thesis/${thesisId}/${isBelief ? 'assumptions' : 'catalysts'}`;
    try {
      if (current) await request(`${base}/${current.id}`, { method: 'PATCH', body });
      else await post(base, body);
      d.close();
      toast(current ? `Đã lưu ${what}.` : `Đã thêm ${what}.`);
      onSaved();
    } catch (err) {
      showFieldErrors(form, summary, P, { description: err?.message || 'Không lưu được, thử lại sau.' });
    } finally { restore(); }
  });
  d.showModal();
  form.elements.description.focus();
  return d;
}

/** Plan details drawer. `plan` = {id, ticker}. `onChanged` runs once on close if anything changed. */
export function openPlanDetail({ plan, onChanged = () => {} }) {
  let changed = false;
  let thesis = null;
  const drawer = openDialog({ title: `Chi tiết kế hoạch · ${plan.ticker}`, body: html`<div data-detail><div class="skeleton" role="status"><span class="sr-only">Đang tải…</span><i></i><i></i><i></i></div></div>`, drawer: true });
  drawer.setAttribute('closedby', 'closerequest');
  const box = drawer.querySelector('[data-detail]');
  drawer.addEventListener('close', () => { if (changed) onChanged(); });

  async function load(focusSel = null) {
    try {
      const [t, review, recs] = await Promise.all([
        get(`/api/v1/thesis/${plan.id}`),
        get(`/api/v1/thesis/${plan.id}/reviews/latest`).catch(() => null),
        get(`/api/v1/thesis/${plan.id}/recommendations`).then((r) => r.items ?? []).catch(() => []),
      ]);
      thesis = t;
      render(box, detailView(t, { review, recs }));
      if (focusSel) (box.querySelector(focusSel) ?? drawer.querySelector('[data-close]'))?.focus();
    } catch (err) {
      render(box, html`<div class="state state--error" role="alert"><strong>Không tải được chi tiết kế hoạch.</strong><span>${err?.message ?? ''}</span>
        <button class="btn" type="button" data-retry>Thử lại</button></div>`);
    }
  }
  const after = (focusSel) => () => { changed = true; load(focusSel); };

  box.addEventListener('click', async (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.matches('[data-retry]')) { load(); return; }
    const find = (list, id) => (thesis?.[list] ?? []).find((x) => String(x.id) === id);
    if (b.dataset.add) { itemDialog({ kind: b.dataset.add, thesisId: plan.id, onSaved: after(`[data-add="${b.dataset.add}"]`) }); return; }
    if (b.dataset.editBelief) { itemDialog({ kind: 'belief', thesisId: plan.id, current: find('assumptions', b.dataset.editBelief), onSaved: after(`[data-edit-belief="${b.dataset.editBelief}"]`) }); return; }
    if (b.dataset.editEvent) { itemDialog({ kind: 'event', thesisId: plan.id, current: find('catalysts', b.dataset.editEvent), onSaved: after(`[data-edit-event="${b.dataset.editEvent}"]`) }); return; }
    const delB = b.dataset.delBelief, delE = b.dataset.delEvent;
    if (delB || delE) {
      const item = delB ? find('assumptions', delB) : find('catalysts', delE);
      const what = delB ? 'điều tôi tin' : 'sự kiện';
      confirmDialog({
        prefix: 'pdx', title: `Xoá ${what}?`, body: html`<p>“${item?.description ?? ''}” sẽ bị xoá khỏi kế hoạch ${plan.ticker}.</p>`,
        confirmLabel: `Xoá ${what}`, pendingLabel: 'Đang xoá…',
        onConfirm: async () => {
          await request(`/api/v1/thesis/${plan.id}/${delB ? 'assumptions' : 'catalysts'}/${delB || delE}`, { method: 'DELETE' });
          toast(`Đã xoá ${what}.`);
          after(`[data-add="${delB ? 'belief' : 'event'}"]`)();
        },
      });
      return;
    }
    if (b.dataset.ai) {
      const out = box.querySelector('[data-ai-out]');
      const restore = pending(b, 'AI đang đọc…');
      try {
        if (b.dataset.ai === 'explain') {
          render(out, explainView(await post(`/api/v1/plans/${plan.id}/explain`, {})));
        } else {
          await post(`/api/v1/thesis/${plan.id}/review`);
          changed = true;
          toast('AI đã xem lại kế hoạch.');
          restore();
          await load('[data-ai="review"]');
          return;
        }
      } catch (err) {
        render(out, html`<p class="field-error" role="alert">${aiErrorMessage(err)}</p>`);
      } finally { if (b.isConnected) restore(); }
      return;
    }
    if (b.dataset.rec) {
      const restore = pending(b, 'Đang lưu…');
      try {
        await post(`/api/v1/thesis/${plan.id}/recommendations/${b.dataset.rec}/apply`, { action: b.dataset.action });
        toast(b.dataset.action === 'accept' ? 'Đã áp dụng đề xuất của AI.' : 'Đã bỏ qua đề xuất.');
        after('[data-ai="review"]')();
      } catch (err) {
        restore();
        toast(err?.message || 'Không lưu được, thử lại sau.', { error: true });
      }
      return;
    }
    if (b.dataset.status === 'invalidate') {
      confirmDialog({
        prefix: 'pdi', title: `Đánh dấu kế hoạch ${plan.ticker} đã sai?`,
        body: html`<p>Kế hoạch chuyển sang “đã sai” và ngừng kiểm tra hằng ngày. Nhật ký và bài học vẫn được giữ; có thể mở lại sau.</p>`,
        confirmLabel: 'Đánh dấu đã sai', pendingLabel: 'Đang lưu…',
        onConfirm: async () => {
          await post(`/api/v1/thesis/${plan.id}/invalidate`);
          changed = true;
          toast(`Đã đánh dấu kế hoạch ${plan.ticker} là đã sai.`);
          drawer.close();
        },
      });
      return;
    }
    if (b.dataset.status === 'delete') {
      confirmDialog({
        prefix: 'pdd', title: `Xoá hẳn kế hoạch ${plan.ticker}?`,
        body: html`<p>Kế hoạch, điều tôi tin, sự kiện và các lần AI xem lại sẽ bị xoá vĩnh viễn. Không hoàn tác được.</p>
          <p class="muted">Nếu chỉ muốn ngừng theo dõi, dùng “Đóng kế hoạch”.</p>`,
        confirmLabel: 'Xoá vĩnh viễn', pendingLabel: 'Đang xoá…',
        onConfirm: async () => {
          await request(`/api/v1/thesis/${plan.id}`, { method: 'DELETE' });
          changed = true;
          toast(`Đã xoá kế hoạch ${plan.ticker}.`);
          drawer.close();
        },
      });
    }
  });
  load();
  return drawer;
}

// ── closed plans ─────────────────────────────────────────────────────────────

const CLOSED_LABEL = { closed: 'Đã đóng', invalidated: 'Đã sai', paused: 'Tạm dừng' };

export function closedListView(items) {
  if (!items.length) return html`<p class="muted">Chưa có kế hoạch nào đã đóng.</p>`;
  return html`<ul class="todo">${items.map((t) => html`<li><div><a class="tk" href="#/ma/${t.ticker}">${t.ticker}</a>
      <span class="chip chip--none">${CLOSED_LABEL[t.status] ?? t.status}</span>
      ${t.closed_at ? html`<span class="muted">${fmtDate(t.closed_at)}</span>` : ''}</div>
    ${t.title ? html`<p>${t.title}</p>` : ''}
    <div class="row-actions"><button class="btn btn--quiet" type="button" data-reopen="${t.id}" aria-label="Mở lại kế hoạch ${t.ticker}">Mở lại</button>
      <button class="btn btn--quiet" type="button" data-purge="${t.id}" aria-label="Xoá kế hoạch ${t.ticker}">Xoá</button></div></li>`)}</ul>`;
}

export async function openClosedPlans(button, { onChanged = () => {} } = {}) {
  const restore = pending(button, 'Đang tải…');
  let items;
  try {
    const lists = await Promise.all(['closed', 'invalidated', 'paused'].map((s) => get(`/api/v1/thesis?status=${s}`).then((r) => r.items ?? [])));
    items = lists.flat().sort((a, b) => String(b.closed_at ?? b.updated_at).localeCompare(String(a.closed_at ?? a.updated_at)));
  } catch (err) {
    toast(err?.message || 'Không tải được kế hoạch đã đóng.', { error: true });
    return;
  } finally { restore(); }
  let changed = false;
  const drawer = openDialog({ title: 'Kế hoạch đã đóng', body: html`<div data-closed>${closedListView(items)}</div>`, drawer: true });
  const box = drawer.querySelector('[data-closed]');
  drawer.addEventListener('close', () => { if (changed) onChanged(); });
  const drop = (id) => { items = items.filter((t) => String(t.id) !== id); render(box, closedListView(items)); drawer.querySelector('[data-close]').focus(); };
  box.addEventListener('click', (e) => {
    const b = e.target.closest('[data-reopen], [data-purge]');
    if (!b) return;
    const id = b.dataset.reopen ?? b.dataset.purge;
    const t = items.find((x) => String(x.id) === id);
    if (b.dataset.reopen) {
      confirmDialog({
        prefix: 'pdr', title: `Mở lại kế hoạch ${t.ticker}?`, danger: false,
        body: html`<p>Kế hoạch quay lại trạng thái đang mở và được kiểm tra hằng ngày; lịch sử được giữ nguyên.</p>`,
        confirmLabel: 'Mở lại', pendingLabel: 'Đang mở…',
        onConfirm: async () => {
          await post(`/api/v1/thesis/${id}/reactivate`);
          changed = true;
          toast(`Đã mở lại kế hoạch ${t.ticker}.`);
          drop(id);
        },
      });
    } else {
      confirmDialog({
        prefix: 'pdp', title: `Xoá hẳn kế hoạch ${t.ticker}?`,
        body: html`<p>Kế hoạch và mọi dữ liệu kèm theo sẽ bị xoá vĩnh viễn. Không hoàn tác được.</p>`,
        confirmLabel: 'Xoá vĩnh viễn', pendingLabel: 'Đang xoá…',
        onConfirm: async () => {
          await request(`/api/v1/thesis/${id}`, { method: 'DELETE' });
          toast(`Đã xoá kế hoạch ${t.ticker}.`);
          drop(id);
        },
      });
    }
  });
  return drawer;
}

/** "Kiểm tra ngay": POST /api/v1/plans/check (no AI) → toast with the lights that changed. */
const LIGHT = { xanh: 'đúng kế hoạch', vang: 'cần xem lại', do: 'sai kế hoạch', xam: 'chưa đủ dữ liệu' };
export function checkMessage(res) {
  const ch = res?.changed ?? [];
  if (!ch.length) return 'Đã kiểm tra — không kế hoạch nào đổi đèn.';
  return `Đèn đổi: ${ch.map((c) => `${c.ticker} → ${LIGHT[c.to] ?? c.to ?? 'chưa kiểm'}`).join(', ')}.`;
}

export async function runPlanCheck(button, { onDone = () => {} } = {}) {
  const restore = pending(button, 'Đang kiểm tra…');
  try {
    toast(checkMessage(await post('/api/v1/plans/check', {})));
    onDone();
  } catch (err) {
    toast(err?.message || 'Kiểm tra không thành công.', { error: true });
  } finally { restore(); }
}
