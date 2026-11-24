// screens/more/view.js — "Thêm": links to the screens kept out of the five-item nav.
import { html } from '../../core/escape.js';

export const MORE_LINKS = [
  { href: '#/hom-nay', label: 'Hôm nay' },
  { href: '#/ke-hoach', label: 'Kế hoạch' },
  { href: '#/ke-hoach/nhat-ky', label: 'Nhật ký & Kiểm chứng' },
  { href: '#/thuat-ngu', label: 'Thuật ngữ' },
];

export function moreView() {
  return html`<section class="more">
    <h1 class="page-title" tabindex="-1">Thêm</h1>
    <ul class="more-list">${MORE_LINKS.map((l) => html`<li><a href="${l.href}">${l.label}</a></li>`)}</ul>
  </section>`;
}
