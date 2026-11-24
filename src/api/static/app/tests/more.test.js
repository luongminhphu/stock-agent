// node --test — "Thêm" screen lists the screens hidden from the main nav.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MORE_LINKS, moreView } from '../js/screens/more/view.js';

test('moreView renders all four links', () => {
  const out = String(moreView());
  assert.equal(MORE_LINKS.length, 4);
  for (const l of MORE_LINKS) assert.ok(out.includes(`href="${l.href}"`) && out.includes(l.label.replace('&', '&amp;')), l.href);
});
