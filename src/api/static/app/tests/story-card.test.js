// node --test — story card (pure: SafeHtml strings).
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { evidenceLine, storyCard, storyList } from '../js/components/story-card.js';

const ev = { n: 14, wins: 9, last_date: '2023-03-17', worst_dip: -0.12, small_sample: false };
const story = (o = {}) => ({ kind: 'deep_drop', headline: 'Đã từng rơi sâu', evidence: ev, personal: false, numbers: { drawdown: -0.1 }, ...o });

test('evidenceLine: count, month/year, worst dip; small sample suffix; null → empty', () => {
  assert.equal(evidenceLine(ev), '14 lần · gần nhất 3/2023 · có lần giảm thêm tới 12%');
  assert.equal(evidenceLine({ ...ev, n: 3, small_sample: true }), '3 lần · gần nhất 3/2023 · có lần giảm thêm tới 12% · ít tiền lệ');
  assert.equal(evidenceLine(null), '');
});

test('calm story has no evidence line; compact has no numbers or explain', () => {
  assert.doesNotMatch(String(storyCard(story({ kind: 'calm', evidence: null }))), /story-evidence/);
  const full = String(storyCard(story()));
  assert.match(full, /Xem số liệu/);
  assert.match(full, /Kể kỹ hơn/);
  const c = String(storyCard(story(), { compact: true }));
  assert.doesNotMatch(c, /Xem số liệu|Kể kỹ hơn|explain/);
});

test('personal label and headline escaping', () => {
  const out = String(storyCard(story({ personal: true, headline: '<script>x</script>' })));
  assert.match(out, /Chuyện của anh\/chị/);
  assert.doesNotMatch(out, /<script>/);
  assert.equal(storyList([]), '');
  assert.match(String(storyList([story()])), /<ul class="story-list"><li>/);
});

test('numbers are shown with Vietnamese labels and formatted values; unknown keys skipped', () => {
  const out = String(storyCard(story({ numbers: { worst_dip: -0.12, last_date: '2023-03-17', n: 14, vol_regime: 'wild', secret_key: 5 } })));
  assert.match(out, /Lần giảm sâu nhất/);
  assert.match(out, /−12,0%/);
  assert.match(out, /17\/3\/2023/);
  const visible = out.slice(0, out.indexOf('<details class="explain"'));
  assert.doesNotMatch(visible, /worst_dip|last_date|secret_key|vol_regime|wild/);
});

test('no worst-dip text when the dip is not negative', () => {
  assert.doesNotMatch(evidenceLine({ ...ev, worst_dip: 0 }), /giảm thêm/);
});

test('explain kind names the story kind (backend allows [A-Za-z0-9_-])', () => {
  assert.match(String(storyCard(story())), /data-explain="story_deep_drop"/);
  assert.match(String(storyCard(story({ kind: 'my_habit' }))), /data-explain="story_my_habit"/);
});

test('my_habit evidence: worst chase return reads as a loss, not a further dip', () => {
  const habit = { n: 5, wins: 2, last_date: '2024-05-01', worst_dip: -0.12, small_sample: true };
  assert.equal(evidenceLine(habit, 'my_habit'), '5 lần · gần nhất 5/2024 · lần lỗ nặng nhất 12% · ít tiền lệ');
  assert.match(String(storyCard(story({ kind: 'my_habit', evidence: habit }))), /lần lỗ nặng nhất 12%/);
  assert.equal(evidenceLine(ev), '14 lần · gần nhất 3/2023 · có lần giảm thêm tới 12%');
});

test('open chases count is labelled in the numbers', () => {
  assert.match(String(storyCard(story({ kind: 'my_habit', numbers: { open_chases: 2 } }))), /Số lần chưa đủ 3 tháng/);
});
