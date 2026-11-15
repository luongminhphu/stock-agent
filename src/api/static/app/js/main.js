// main.js — app bootstrap: theme, router, shortcuts, search.
import { createRouter } from './core/router.js';
import { installShortcuts } from './core/keys.js';

const placeholder = (title) => () => import('./screens/placeholder.js').then((m) => m.screen(title));

const routes = [
  { path: '/hom-nay', nav: '/hom-nay', load: placeholder('Hôm nay') },
  { path: '/danh-muc', nav: '/danh-muc', load: placeholder('Danh mục') },
  { path: '/ma/:ticker', nav: '/danh-muc', load: placeholder('Chi tiết mã') },
  { path: '/ke-hoach', nav: '/ke-hoach', load: placeholder('Kế hoạch') },
  { path: '/thi-truong', nav: '/thi-truong', load: placeholder('Thị trường') },
  { path: '/phai-sinh', nav: '/phai-sinh', load: placeholder('Phái sinh') },
  { path: '/_thanh-phan', nav: null, load: () => import('./screens/components-demo.js') },
];

// Theme: 3 states (Tự động / Sáng / Tối) via <meta name="color-scheme"> — CSS keeps
// `color-scheme: light dark` as the base (modern-web-guidance: dark-mode-toggle).
const meta = document.querySelector('meta[name="color-scheme"]');
function setScheme(value) {
  meta.content = value;
  try {
    if (value === 'light dark') localStorage.removeItem('color-scheme');
    else localStorage.setItem('color-scheme', value);
  } catch { /* storage blocked */ }
  document.querySelectorAll('[data-scheme]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.scheme === value)));
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-scheme]');
  if (b) setScheme(b.dataset.scheme);
});
setScheme(meta.content);

const outlet = document.getElementById('screen');
const router = createRouter({
  routes,
  outlet,
  onChange(route) {
    document.querySelectorAll('[data-nav] a').forEach((a) => {
      if (a.getAttribute('href') === `#${route.nav}`) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    });
  },
});
router.start();

const search = document.getElementById('search');
search.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter') return;
  const t = search.value.trim().toUpperCase();
  if (/^[A-Z0-9]{1,10}$/.test(t)) { router.navigate(`/ma/${t}`); search.value = ''; }
});
installShortcuts({ navigate: (p) => router.navigate(p), searchInput: search });
