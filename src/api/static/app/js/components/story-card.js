// story-card.js — one precedent story (StoryOut): headline, evidence line, optional numbers.
import { html } from '../core/escape.js';
import { fmtNumber, fmtPct } from '../core/format.js';
import { explainSlot } from './explain.js';

const pct = (v) => fmtPct(v);
const share = (v) => fmtPct(v, { digits: 0, sign: false });
const count = (v) => String(v);
const date = (v) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v); return m ? `${Number(m[3])}/${Number(m[2])}/${m[1]}` : null; };
// One entry per key built in src/stats/stories.py; keys not listed here are skipped.
const FIELDS = {
  n: ['Số lần tiền lệ', count], wins: ['Số lần có lãi', count],
  worst_dip: ['Lần giảm sâu nhất', pct], last_date: ['Lần gần nhất', date],
  chases: ['Số lần mua đuổi', count], open_chases: ['Số lần chưa đủ 3 tháng', count], worst_ret: ['Lần lỗ nặng nhất', pct], last_buy_date: ['Lần mua đuổi gần nhất', date],
  current_return: ['Mức tăng hiện tại', pct], pnl: ['P&L hiện tại', pct], typical_drawdown: ['Mức giảm thường gặp', pct],
  drawdown: ['Đang thấp hơn đỉnh', pct], percentile: ['Vị trí so với lịch sử', share], pe_percentile: ['Mức định giá so với lịch sử', share],
  window: ['Số phiên xét', count], exit_sessions: ['Số phiên để bán hết', count], samples: ['Số phiên lịch sử', count],
  basis: ['Basis (điểm)', (v) => fmtNumber(v, 1)],
};

/** [label, text] rows for known keys with a usable value. */
export function numberRows(numbers) {
  return Object.entries(numbers ?? {}).flatMap(([k, v]) => {
    const f = FIELDS[k];
    const text = f && v != null && typeof v !== 'object' ? f[1](v) : null;
    return text != null && text !== '—' ? [[f[0], text]] : [];
  });
}

/** "14 lần · gần nhất 3/2023 · có lần giảm thêm tới 12%"; "" without evidence.
 *  For my_habit the worst value is a chase's final return, so it reads as a loss. */
export function evidenceLine(ev, kind) {
  if (!ev) return '';
  const parts = [`${ev.n} lần`];
  const m = /^(\d{4})-(\d{2})/.exec(ev.last_date ?? '');
  if (m) parts.push(`gần nhất ${Number(m[2])}/${m[1]}`);
  if (ev.worst_dip != null && ev.worst_dip < 0) {
    const pct = Math.abs(ev.worst_dip) * 100;
    const digits = Math.abs(pct - Math.round(pct)) < 0.05 ? 0 : 1;
    const dip = fmtPct(Math.abs(ev.worst_dip), { digits, sign: false });
    parts.push(kind === 'my_habit' ? `lần lỗ nặng nhất ${dip}` : `có lần giảm thêm tới ${dip}`);
  }
  if (ev.small_sample) parts.push('ít tiền lệ');
  return parts.join(' · ');
}

export function storyCard(story, { compact = false } = {}) {
  const line = evidenceLine(story.evidence, story.kind);
  const rows = numberRows(story.numbers);
  return html`<article class="story story--${story.kind}">
    ${story.personal ? html`<p class="story-tag">Chuyện của anh/chị</p>` : ''}
    <p class="story-headline">${story.headline}</p>
    ${line ? html`<p class="story-evidence num">${line}</p>` : ''}
    ${compact ? '' : html`${rows.length ? html`<details class="story-numbers"><summary>Xem số liệu</summary>
      <dl>${rows.map(([k, v]) => html`<dt>${k}</dt><dd class="num">${String(v)}</dd>`)}</dl></details>` : ''}
      ${explainSlot(`story_${story.kind}`, story.numbers, 'Kể kỹ hơn')}`}
  </article>`;
}

export function storyList(stories) {
  if (!stories?.length) return '';
  return html`<ul class="story-list">${stories.map((s) => html`<li>${storyCard(s)}</li>`)}</ul>`;
}
