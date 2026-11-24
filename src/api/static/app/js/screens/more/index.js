import { render } from '../../core/escape.js';
import { moreView } from './view.js';

export function mount(el) {
  document.title = 'Thêm · stock-agent';
  render(el, moreView());
}
