// Placeholder until the ticker-check screen lands.
import { html, render } from '../../core/escape.js';

export function mount(el) {
  document.title = 'Kiểm tra mã · stock-agent';
  render(el, html`<section><h1 class="page-title" tabindex="-1">Kiểm tra mã</h1></section>`);
}
