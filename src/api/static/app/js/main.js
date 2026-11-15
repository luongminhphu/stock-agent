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

// Theme via <meta name="color-scheme"> — CSS keeps `color-scheme: light dark` as the base
// (modern-web-guidance: dark-mode-toggle). Desktop shows the 3-state group (Tự động / Sáng /
// Tối); phones get one 2-state toggle: follow the system ↔ the opposite of what is shown.
const meta = document.querySelector('meta[name="color-scheme"]');
const systemDark = matchMedia('(prefers-color-scheme: dark)');
const toggle = document.querySelector('[data-scheme-toggle]');
const toggleLabel = toggle?.querySelector('[data-scheme-label]');

const rendered = () => (meta.content === 'light dark' ? (systemDark.matches ? 'dark' : 'light') : meta.content);

function setScheme(value) {
  meta.content = value;
  try {
    if (value === 'light dark') localStorage.removeItem('color-scheme');
    else localStorage.setItem('color-scheme', value);
  } catch { /* storage blocked */ }
  document.querySelectorAll('[data-scheme]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.scheme === value)));
  if (toggleLabel) toggleLabel.textContent = rendered() === 'dark' ? 'Chuyển sang nền sáng' : 'Chuyển sang nền tối';
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-scheme]');
  if (b) { setScheme(b.dataset.scheme); return; }
  if (e.target.closest('[data-scheme-toggle]')) {
    // Target the opposite of what the user sees; if that equals the system preference the
    // user is undoing an override, so drop it instead of pinning the scheme.
    const target = rendered() === 'dark' ? 'light' : 'dark';
    const system = systemDark.matches ? 'dark' : 'light';
    setScheme(target === system ? 'light dark' : target);
  }
});
systemDark.addEventListener('change', () => setScheme(meta.content));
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

// Search: a ticker (1–10 letters/digits) opens #/ma/:ticker; anything else gets a native
// validation message next to the field instead of silently doing nothing.
const search = document.getElementById('search');
search.addEventListener('input', () => search.setCustomValidity(''));
search.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter' || e.isComposing) return;
  const t = search.value.trim().toUpperCase();
  if (/^[A-Z0-9]{1,10}$/.test(t)) {
    router.navigate(`/ma/${t}`);
    search.value = '';
  } else {
    search.setCustomValidity('Nhập mã cổ phiếu, ví dụ FPT.');
    search.reportValidity();
  }
});
installShortcuts({ navigate: (p) => router.navigate(p), searchInput: search });
