// level.js — explanation level "Cơ bản" / "Chuyên sâu" (default Cơ bản).
//
// The level lives on <html data-level="…">; CSS hides `.adv-only` elements in Cơ bản
// (P10/P90 columns, p-values, technical detail lines). Summaries, frequencies and n stay visible.
// Source of truth: GET/PUT /api/v2/settings/level; localStorage is only a fallback/first paint.
import { get, put } from './api.js';

export const LEVELS = ['co_ban', 'chuyen_sau'];
export const DEFAULT_LEVEL = 'co_ban';
const STORAGE_KEY = 'explain-level';

const valid = (v) => (LEVELS.includes(v) ? v : null);

function localStore() {
  try { return globalThis.localStorage ?? null; } catch { return null; }
}

function readLocal(storage) {
  try { return valid(storage?.getItem(STORAGE_KEY)); } catch { return null; }
}

function writeLocal(storage, level) {
  try { storage?.setItem(STORAGE_KEY, level); } catch { /* blocked */ }
}

/** Current level as shown on the page. */
export function currentLevel(root = globalThis.document?.documentElement) {
  return valid(root?.getAttribute?.('data-level')) ?? DEFAULT_LEVEL;
}

/** Apply a level to the root and every segmented-control button (`[data-level]`). */
export function applyLevel(level, { root = globalThis.document?.documentElement, buttons = [] } = {}) {
  const l = valid(level) ?? DEFAULT_LEVEL;
  root?.setAttribute('data-level', l);
  for (const b of buttons) b.setAttribute('aria-pressed', String(b.getAttribute('data-level') === l));
  return l;
}

/** Local first (instant), then the server value. Never rejects. */
export async function loadLevel({ fetcher = get, storage = localStore() } = {}) {
  const local = readLocal(storage);
  try {
    const res = await fetcher('/api/v2/settings/level');
    const server = valid(res?.data?.level);
    if (server) { writeLocal(storage, server); return server; }
  } catch { /* offline or endpoint missing: keep the local choice */ }
  return local ?? DEFAULT_LEVEL;
}

/** Persist: localStorage at once, then PUT. Resolves true when the server saved it. */
export async function saveLevel(level, { send = put, storage = localStore() } = {}) {
  const l = valid(level) ?? DEFAULT_LEVEL;
  writeLocal(storage, l);
  try {
    await send('/api/v2/settings/level', { level: l });
    return true;
  } catch {
    return false;
  }
}

/** First paint: the level remembered on this device (before the server answers). */
export const localLevel = ({ storage = localStore() } = {}) => readLocal(storage) ?? DEFAULT_LEVEL;

/**
 * Wire the header segmented control. `group` holds `button[data-level]` children.
 * Returns a promise that settles once the server value is applied.
 */
export function mountLevelToggle(group, { root = document.documentElement, fetcher = get, send = put, storage = localStore(), onChange = () => {} } = {}) {
  const buttons = [...group.querySelectorAll('button[data-level]')];
  applyLevel(localLevel({ storage }), { root, buttons });
  let touched = false;
  group.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-level]');
    if (!b) return;
    touched = true;
    const l = applyLevel(b.getAttribute('data-level'), { root, buttons });
    onChange(l);
    saveLevel(l, { send, storage });
  });
  return loadLevel({ fetcher, storage }).then((l) => {
    if (!touched && l !== currentLevel(root)) { applyLevel(l, { root, buttons }); onChange(l); }
    return currentLevel(root);
  });
}
