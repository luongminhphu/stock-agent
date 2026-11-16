// decision-actions.js — act on journal entries (v1 paths, plan §3.5):
//   "Chấm kết quả":       POST /api/v1/decisions/{id}/evaluate (price comparison, no AI)
//   "Rút bài học (AI)":   GET  /api/v1/decisions/{id}/replay   (AI, opt-in; persists the lesson)
import { get, post } from '../../core/api.js';
import { html } from '../../core/escape.js';
import { fmtPct } from '../../core/format.js';
import { openDialog, toast } from '../../components/feedback.js';
import { aiErrorMessage, pending } from '../../components/form-field.js';

export const VERDICT_WORD = { CORRECT: 'đúng', INCORRECT: 'sai', MIXED: 'đúng một phần' };

/** Pure: evaluate response (outcome_pnl_pct in percent) → toast text. */
export function evaluateMessage(d) {
  const v = VERDICT_WORD[d?.outcome_verdict];
  const pnl = d?.outcome_pnl_pct != null ? ` (giá ${fmtPct(d.outcome_pnl_pct / 100, { digits: 1 })} từ lúc ghi)` : '';
  return v ? `Đã chấm ${d.ticker}: quyết định ${v}${pnl}.` : `Đã cập nhật kết quả ${d?.ticker ?? ''}${pnl}.`;
}

/** Pure: evaluate failure → Vietnamese (the route returns 404 with an internal English reason). */
export function evaluateError(err) {
  if (err?.status === 404) return 'Chưa chấm được: chưa lấy được giá hiện tại, hoặc quyết định thiếu giá lúc ghi.';
  return err?.message || 'Không chấm được kết quả, thử lại sau.';
}

export async function evaluateDecision(button, id, { onDone = () => {} } = {}) {
  const restore = pending(button, 'Đang chấm…');
  try {
    toast(evaluateMessage(await post(`/api/v1/decisions/${id}/evaluate`)));
    onDone();
  } catch (err) {
    toast(evaluateError(err), { error: true });
  } finally { restore(); }
}

/** Pure: replay response → dialog body (AI labelled; the verdict comes from prices, not AI). */
export function replayView(r) {
  const list = (title, xs) => (xs?.length ? html`<h4>${title}</h4><ul class="notes">${xs.map((x) => html`<li>${x}</li>`)}</ul>` : '');
  return html`<div class="advice"><p class="ai-note">AI nhìn lại quyết định đã có kết quả</p>
    ${r.key_lesson ? html`<p><b>Bài học:</b> ${r.key_lesson}</p>` : html`<p class="muted">AI chưa rút ra được bài học rõ ràng.</p>`}
    ${list('Điều làm đúng', r.what_went_right)}${list('Điều làm chưa đúng', r.what_went_wrong)}
    ${r.pattern_detected ? html`<p class="muted">Khuôn mẫu: ${r.pattern_detected}</p>` : ''}
    ${r.suggested_adjustment ? html`<p class="muted">Gợi ý điều chỉnh: ${r.suggested_adjustment}</p>` : ''}
    <p class="footnote">Kết quả (${VERDICT_WORD[r.outcome_verdict] ?? 'chưa chấm'}${r.outcome_pnl_pct != null ? `, ${fmtPct(r.outcome_pnl_pct / 100, { digits: 1 })}` : ''}) tính từ giá, không do AI chấm.</p></div>`;
}

export async function replayDecision(button, id, { onDone = () => {} } = {}) {
  const restore = pending(button, 'AI đang xem…');
  try {
    const r = await get(`/api/v1/decisions/${id}/replay`);
    openDialog({ title: 'Bài học từ quyết định', body: replayView(r) }).addEventListener('close', () => onDone(), { once: true });
  } catch (err) {
    toast(aiErrorMessage(err), { error: true });
  } finally { restore(); }
}
