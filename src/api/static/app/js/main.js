// main.js — app bootstrap: theme, router, shortcuts, search.
import { createRouter } from './core/router.js';
import { installShortcuts } from './core/keys.js';
import { mountMarketStrip } from './components/market-strip.js';
import { mountSearchBox } from './components/search-box.js';
import { loadGlossary } from './core/glossary.js';
import { currentLevel, mountLevelToggle } from './core/level.js';
import { installTerms } from './components/term.js';
import { installExplain } from './components/explain.js';
import { findTerms } from './components/term-text.js';

const routes = [
  { path: '/hom-nay', nav: '/them', load: () => import('./screens/today/index.js') },
  { path: '/danh-muc', nav: '/danh-muc', load: () => import('./screens/board/index.js') },
  { path: '/kiem-tra', nav: '/kiem-tra', load: () => import('./screens/check/index.js') },
  { path: '/them', nav: '/them', load: () => import('./screens/more/index.js') },
  { path: '/ma/:ticker', nav: '/danh-muc', load: () => import('./screens/ticker/index.js') },
  { path: '/ke-hoach', nav: '/them', load: () => import('./screens/plans/index.js').then((m) => m.section('ke-hoach')) },
  { path: '/ke-hoach/nhat-ky', nav: '/them', load: () => import('./screens/plans/index.js').then((m) => m.section('nhat-ky')) },
  { path: '/ke-hoach/kiem-chung', nav: '/them', load: () => import('./screens/plans/index.js').then((m) => m.section('kiem-chung')) },
  { path: '/thi-truong', nav: '/thi-truong', load: () => import('./screens/market/index.js') },
  { path: '/phai-sinh', nav: '/phai-sinh', load: () => import('./screens/derivatives/index.js') },
  { path: '/phai-sinh/gia-lap', nav: '/phai-sinh', load: () => import('./screens/sim/index.js') },
  { path: '/thuat-ngu', nav: '/them', load: () => import('./screens/glossary/index.js') },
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

// Glossary terms (toggletip popover), "Con số này nghĩa là gì?" and the Cơ bản/Chuyên sâu level.
// The glossary loads once per session, in parallel with the first screen.
loadGlossary();
installTerms();
installExplain({ getLevel: () => currentLevel(), findTerms: (text) => findTerms(text) });
const levelGroup = document.querySelector('[data-level-toggle]');
if (levelGroup) mountLevelToggle(levelGroup);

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

// Search box: ARIA combobox over GET /api/v2/symbols; picking a ticker opens #/ma/:ticker.
const search = document.getElementById('search');
mountSearchBox({ input: search, list: document.getElementById('search-list'), onPick: (t) => router.navigate(`/ma/${t}`) });
installShortcuts({ navigate: (p) => router.navigate(p), searchInput: search });

mountMarketStrip(document.getElementById('strip'));
