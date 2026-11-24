// story-card.js — one precedent story (StoryOut): headline, evidence line, optional numbers.
import { html } from '../core/escape.js';
import { fmtPct } from '../core/format.js';
import { explainSlot } from './explain.js';

/** "14 lần · gần nhất 3/2023 · có lần giảm thêm tới 12%"; "" without evidence. */
export function evidenceLine(ev) {
  if (!ev) return '';
  const parts = [`${ev.n} lần`];
  const m = /^(\d{4})-(\d{2})/.exec(ev.last_date ?? '');
  if (m) parts.push(`gần nhất ${Number(m[2])}/${m[1]}`);
  if (ev.worst_dip != null) {
    const pct = Math.abs(ev.worst_dip) * 100;
    const digits = Math.abs(pct - Math.round(pct)) < 0.05 ? 0 : 1;
    parts.push(`có lần giảm thêm tới ${fmtPct(Math.abs(ev.worst_dip), { digits, sign: false })}`);
  }
  if (ev.small_sample) parts.push('ít tiền lệ');
  return parts.join(' · ');
}

export function storyCard(story, { compact = false } = {}) {
  const line = evidenceLine(story.evidence);
  const rows = Object.entries(story.numbers ?? {}).filter(([, v]) => v != null);
  return html`<article class="story story--${story.kind}">
    ${story.personal ? html`<p class="story-tag">Chuyện của anh/chị</p>` : ''}
    <p class="story-headline">${story.headline}</p>
    ${line ? html`<p class="story-evidence num">${line}</p>` : ''}
    ${compact ? '' : html`${rows.length ? html`<details class="story-numbers"><summary>Xem số liệu</summary>
      <dl>${rows.map(([k, v]) => html`<dt>${k}</dt><dd class="num">${String(v)}</dd>`)}</dl></details>` : ''}
      ${explainSlot('story', story.numbers, 'Kể kỹ hơn')}`}
  </article>`;
}

export function storyList(stories) {
  if (!stories?.length) return '';
  return html`<ul class="story-list">${stories.map((s) => html`<li>${storyCard(s)}</li>`)}</ul>`;
}
