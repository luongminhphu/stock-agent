// node --test — evidence components (pure: build SafeHtml strings, no DOM).
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { freq, leanChip, planChip, tally, tallyCells } from '../js/components/evidence.js';

const count = (cells, c) => cells.filter((x) => x === c).length;

test('tally: fewer than 5 episodes is neutral, never drawn as losses', () => {
  const { cells, insufficient, per } = tallyCells(0, 3);
  assert.deepEqual(cells, ['n', 'n', 'n']);
  assert.equal(insufficient, true);
  assert.equal(per, 1);
  const out = String(tally(0, 3));
  assert.match(out, /3 đợt — chưa đủ để kết luận/);
  assert.doesNotMatch(out, /class="l"/);
  assert.match(String(freq(0, 3)), /quá ít để kết luận/);
});

test('tally: one cell per episode from 5 to 30', () => {
  const { cells, insufficient } = tallyCells(9, 14);
  assert.equal(insufficient, false);
  assert.equal(cells.length, 14);
  assert.equal(count(cells, 'w'), 9);
  assert.equal(count(cells, 'l'), 5);
  assert.equal(tallyCells(30, 30).cells.length, 30);
  assert.match(String(tally(9, 14)), /aria-label="9 trên 14 đợt có lãi"/);
});

test('tally: above 30 episodes cells are grouped and the grouping is stated', () => {
  const { cells, per } = tallyCells(31, 46);
  assert.equal(per, 2);
  assert.equal(cells.length, 23);
  assert.equal(count(cells, 'w'), 16);
  const out = String(tally(31, 46));
  assert.match(out, /1 ô ≈ 2 đợt/);
  assert.match(out, /aria-label="31 trên 46 đợt có lãi"/); // exact counts for screen readers
  for (const [w, n] of [[0, 31], [31, 31], [100, 100], [1, 61]]) {
    const r = tallyCells(w, n);
    assert.ok(r.cells.length <= 30 && count(r.cells, 'w') <= r.cells.length, `${w}/${n}`);
  }
});

test('tally: no episodes', () => {
  assert.deepEqual(tallyCells(0, 0).cells, []);
  assert.match(String(tally(0, 0)), /Chưa có đợt tiền lệ/);
});

test('lean chips are neutral (shape + text), plan lights keep status classes', () => {
  assert.equal(String(leanChip('NGHIENG_MUA')), '<span class="chip chip--lean-buy">Nghiêng mua</span>');
  assert.equal(String(leanChip('NGHIENG_TRANH')), '<span class="chip chip--lean-avoid">Nghiêng tránh</span>');
  assert.equal(String(leanChip('???')), '<span class="chip chip--lean-none">Không kết luận</span>');
  assert.equal(String(planChip('do')), '<span class="chip chip--bad">Kế hoạch sai</span>');
  assert.equal(String(planChip(undefined)), '<span class="chip chip--none">Chưa có kế hoạch</span>');
});
