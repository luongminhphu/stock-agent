// screens/check — "Kiểm tra mã" (#/kiem-tra): a large ticker search; picking opens #/ma/:ticker.
// No API call of its own: suggestions come from the shared search box (GET /api/v2/symbols).
import { render } from '../../core/escape.js';
import { mountSearchBox } from '../../components/search-box.js';
import { checkView, pushRecent, readRecent } from './view.js';

export function mount(el) {
  document.title = 'Kiểm tra mã · stock-agent';
  render(el, checkView(readRecent()));
  mountSearchBox({
    input: el.querySelector('#check-q'),
    list: el.querySelector('#check-list'),
    idPrefix: 'check-opt',
    onPick: (t) => { pushRecent(t); location.hash = `/ma/${t}`; },
  });
  return () => { document.title = 'stock-agent'; };
}
