// glossary.js — client copy of GET /api/v2/glossary, loaded once per session.
//
// Lookup mirrors the server's lookup rules (src/glossary/terms.py `fold`), minimally: no case,
// no Vietnamese diacritics (đ → d), "-", "_", dashes and repeated spaces collapsed to one space.
// It accepts the key, the display term or any alias. Detection in free text is NOT done here:
// long paragraphs go through POST /api/v2/glossary/find, which knows the server's word rules.
import { get } from './api.js';

const STORAGE_KEY = 'glossary:v1';
const SEPARATORS = /[\s\-_‐-―]+/g;

/** Lookup form: "Cắt lỗ" → "cat lo", "STOP-LOSS" → "stop loss", "stop_loss" → "stop loss". */
export function fold(text) {
  return String(text ?? '')
    .normalize('NFC')
    .replace(/đ/g, 'd').replace(/Đ/g, 'D')
    .normalize('NFD')
    .replace(/\p{Mn}/gu, '')
    .toLowerCase()
    .replace(SEPARATORS, ' ')
    .trim();
}

/** Pure: items from the API → Map(folded form → term). The key and display term win over aliases. */
export function buildIndex(items) {
  const map = new Map();
  const add = (form, t) => { const k = fold(form); if (k && !map.has(k)) map.set(k, t); };
  for (const t of items ?? []) if (t?.key) { add(t.key, t); add(t.term, t); }
  for (const t of items ?? []) for (const a of t?.aliases ?? []) add(a, t);
  return map;
}

let index = null; // Map once loaded
let loading = null;
const listeners = new Set();

function readCache(storage) {
  try {
    const items = JSON.parse(storage?.getItem(STORAGE_KEY) ?? 'null');
    return Array.isArray(items) ? items : null;
  } catch { return null; }
}

function writeCache(storage, items) {
  try { storage?.setItem(STORAGE_KEY, JSON.stringify(items)); } catch { /* storage full or blocked */ }
}

function sessionStore() {
  try { return globalThis.sessionStorage ?? null; } catch { return null; }
}

/** Use these terms (tests, or after a suggestion is approved). Notifies `onGlossary` listeners. */
export function setGlossary(items) {
  index = buildIndex(items);
  listeners.forEach((fn) => fn(index));
  return index;
}

/** Forget the in-memory and session copies (next `loadGlossary` fetches again). */
export function resetGlossary({ storage = sessionStore() } = {}) {
  index = null;
  loading = null;
  try { storage?.removeItem(STORAGE_KEY); } catch { /* blocked */ }
}

/**
 * Load the glossary once: session cache first, else GET /api/v2/glossary. Never rejects:
 * a failure leaves the index empty-but-unloaded so `term()` still renders its buttons.
 */
export function loadGlossary({ fetcher = get, storage = sessionStore(), force = false } = {}) {
  if (force) resetGlossary({ storage });
  if (index && !force) return Promise.resolve(index);
  if (loading) return loading;
  const cached = readCache(storage);
  if (cached) return Promise.resolve(setGlossary(cached));
  loading = (async () => {
    try {
      const res = await fetcher('/api/v2/glossary');
      const items = res?.data?.items ?? [];
      writeCache(storage, items);
      return setGlossary(items);
    } catch {
      return null;
    } finally {
      loading = null;
    }
  })();
  return loading;
}

export const glossaryLoaded = () => index !== null;

/** Term by key, display term or alias (case- and diacritics-insensitive); null if unknown. */
export function lookup(query) {
  if (!index) return null;
  return index.get(fold(query)) ?? null;
}

/** All loaded terms, each once, in API order. */
export function allTerms() {
  return index ? [...new Set(index.values())] : [];
}

export function onGlossary(fn) { listeners.add(fn); return () => listeners.delete(fn); }
