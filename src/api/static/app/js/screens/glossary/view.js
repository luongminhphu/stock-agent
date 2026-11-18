// screens/glossary/view.js — pure views for "Thuật ngữ" (#/thuat-ngu): the glossary with a
// search box, and the review queue of AI suggestions (Duyệt / Từ chối) plus a request form.
// AI text is always labelled "AI giải thích"; a suggestion is never shown as approved.
import { html } from '../../core/escape.js';
import { fmtDate } from '../../core/format.js';
import { fold } from '../../core/glossary.js';
import { LEVEL_LABEL } from '../../components/term.js';

export const TABS = [
  { key: 'bang', label: 'Bảng thuật ngữ' },
  { key: 'de-xuat', label: 'Đề xuất AI chờ duyệt' },
];

/** Pure: terms whose display term, key, aliases or definition match `q` (diacritics-insensitive). */
export function filterTerms(items, q) {
  const needle = fold(q);
  if (!needle) return items;
  return items.filter((t) => [t.term, t.key, ...(t.aliases ?? []), t.definition].some((s) => fold(s).includes(needle)));
}

export function tabsView(current, { terms = 0, pending = 0 } = {}) {
  const count = { bang: terms, 'de-xuat': pending };
  return html`<div class="filters gl-tabs" role="group" aria-label="Mục Thuật ngữ">${TABS.map((t) => html`<button type="button" class="btn"
    data-gl-tab="${t.key}" aria-pressed="${String(t.key === current)}">${t.label} · ${count[t.key]}</button>`)}</div>`;
}

function termItem(t) {
  return html`<li class="gl-item" id="gl-${t.key}">
    <div class="gl-head"><h2>${t.term}</h2><span class="chip chip--none">${LEVEL_LABEL[t.level] ?? t.level}</span>
      ${t.ai_explained ? html`<span class="chip term-ai">${t.label || 'AI giải thích'}</span>` : ''}</div>
    <p>${t.definition}</p>
    ${t.example ? html`<p class="term-ex"><span>Ví dụ:</span> ${t.example}</p>` : ''}
    ${t.why ? html`<p class="term-why"><span>Vì sao quan trọng:</span> ${t.why}</p>` : ''}
    ${t.aliases?.length ? html`<p class="footnote">Còn gọi là: ${t.aliases.join(', ')}</p>` : ''}</li>`;
}

export function termsList(items, q = '') {
  const shown = filterTerms(items, q);
  return shown.length ? html`<ul class="gl-list">${shown.map(termItem)}</ul>`
    : html`<div class="state"><strong>Chưa có thuật ngữ khớp “${q}”.</strong>
      <span>Có thể nhờ AI đề xuất định nghĩa; đề xuất chỉ hiện trong bảng sau khi được duyệt.</span>
      <button type="button" class="btn" data-gl-tab="de-xuat" data-gl-suggest-term="${q}">Nhờ AI đề xuất “${q}”</button></div>`;
}

export const countText = (items, q) => `${filterTerms(items, q).length} / ${items.length} thuật ngữ`;

export function termsView(items, q = '') {
  return html`<div class="gl-search">
      <label for="gl-q">Tìm thuật ngữ</label>
      <input id="gl-q" type="search" value="${q}" autocomplete="off" spellcheck="false" aria-describedby="gl-count" placeholder="vd: cắt lỗ, P10, Base rate">
      <p id="gl-count" class="muted">${countText(items, q)}</p>
    </div>
    <div data-gl-results>${termsList(items, q)}</div>`;
}

function suggestionItem(s) {
  return html`<li class="card gl-sug"><div class="in">
    <div class="gl-head"><h2>${s.term}</h2><span class="chip term-ai">${s.label || 'AI giải thích'}</span>
      <span class="chip chip--none">${LEVEL_LABEL[s.level] ?? s.level}</span>
      ${s.created_at ? html`<span class="meta">đề xuất ngày ${fmtDate(s.created_at)}</span>` : ''}</div>
    <p>${s.definition}</p>
    ${s.example ? html`<p class="term-ex"><span>Ví dụ:</span> ${s.example}</p>` : ''}
    ${s.why ? html`<p class="term-why"><span>Vì sao quan trọng:</span> ${s.why}</p>` : ''}
    <div class="row-actions"><button type="button" class="btn btn--primary" data-gl-approve="${s.id}" aria-label="Duyệt đề xuất ${s.term}">Duyệt</button>
      <button type="button" class="btn" data-gl-reject="${s.id}" aria-label="Từ chối đề xuất ${s.term}">Từ chối</button></div>
  </div></li>`;
}

export function requestForm(prefill = '', { error = '', available = true } = {}) {
  if (!available) return html`<p class="muted gl-req">Chưa bật tính năng nhờ AI đề xuất thuật ngữ.</p>`;
  return html`<form class="gl-req" data-gl-request novalidate>
    <label for="gl-term">Thuật ngữ còn thiếu</label>
    <div class="gl-req-row"><input id="gl-term" name="term" type="text" maxlength="80" required value="${prefill}" autocomplete="off"
        aria-describedby="gl-term-hint gl-term-err"${error ? html` aria-invalid="true"` : ''}>
      <button class="btn" type="submit">Nhờ AI đề xuất</button></div>
    <p id="gl-term-hint" class="footnote">AI soạn định nghĩa, gắn nhãn “AI giải thích” và chờ bạn duyệt. Tốn một lượt gọi AI.</p>
    <p id="gl-term-err" class="field-error" role="alert">${error}</p>
  </form>`;
}

export function suggestionsView(items, { prefill = '', error = '', available = true } = {}) {
  return html`${requestForm(prefill, { error, available })}
    ${items.length ? html`<ul class="gl-sugs">${items.map(suggestionItem)}</ul>`
      : html`<p class="state">Không có đề xuất AI nào chờ duyệt.</p>`}`;
}

/** Vietnamese message for a failed review / request call (never a raw exception). */
export function reviewError(err) {
  if (err?.code === 'SUGGESTION_NOT_PENDING') return 'Đề xuất này đã được xử lý trước đó.';
  if (err?.code === 'TERM_DUPLICATE') return 'Thuật ngữ này đã có trong bảng; không duyệt trùng.';
  if (err?.code === 'SUGGESTION_NOT_FOUND') return 'Không tìm thấy đề xuất này nữa.';
  if (err?.status >= 500) return `Chưa lưu được (mã ${err.status}). Thử lại sau ít phút.`;
  return err?.message || 'Chưa lưu được, thử lại sau.';
}

/** POST approve | reject for one suggestion. */
export function reviewSuggestion(id, action, { send }) {
  if (action !== 'approve' && action !== 'reject') throw new Error('bad action');
  return send(`/api/v2/glossary/suggestions/${encodeURIComponent(id)}/${action}`, {});
}

/** Validate + POST a request for an AI suggestion. Returns {ok} | {error} | {unavailable}. */
export async function requestSuggestion(termText, { send }) {
  const t = String(termText ?? '').trim();
  if (!t) return { error: 'Nhập thuật ngữ cần giải thích.' };
  if (t.length > 80) return { error: 'Thuật ngữ dài tối đa 80 ký tự.' };
  try {
    await send('/api/v2/glossary/suggestions', { term: t });
    return { ok: true };
  } catch (err) {
    if (err?.status === 404 || err?.status === 405) return { unavailable: true };
    if (err?.status === 409) return { error: err.message || 'Thuật ngữ này đã có hoặc đang chờ duyệt.' };
    if (err?.status === 429) return { error: 'AI đang bận hoặc đã hết lượt hôm nay. Thử lại sau.' };
    return { error: err?.message || 'Chưa gửi được đề xuất, thử lại sau.' };
  }
}
