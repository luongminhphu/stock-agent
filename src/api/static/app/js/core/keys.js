// keys.js — global shortcuts: "/" or Ctrl/⌘+K focuses search, "g h|d|k|t|p" jumps between screens.
const JUMPS = { h: '/hom-nay', d: '/danh-muc', k: '/ke-hoach', t: '/thi-truong', p: '/phai-sinh' };

export function installShortcuts({ navigate, searchInput }) {
  let pendingG = false;
  addEventListener('keydown', (e) => {
    const t = e.target;
    if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === 'k' && searchInput) {
      e.preventDefault(); searchInput.focus(); searchInput.select(); return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if (e.key === '/' && searchInput) { e.preventDefault(); searchInput.focus(); return; }
    if (pendingG && JUMPS[e.key]) { pendingG = false; navigate(JUMPS[e.key]); return; }
    pendingG = e.key === 'g';
  });
}
