// screen-cache.js — the last data of each screen, kept for this tab only (no storage), so going
// back to a screen shows it at once while it refreshes (owner decision 10/12/2026).
// Any successful write clears it (api.js), so a trade never shows old numbers.
export const MAX_ENTRIES = 30;
const entries = new Map();
let gen = 0; // bumped by forget(): a load that spans a write must not remember its result

export const generation = () => gen;

export const recall = (key) => entries.get(key);

export function remember(key, data) {
  entries.delete(key); // re-insert: Map order is the eviction order (oldest first)
  entries.set(key, data);
  if (entries.size > MAX_ENTRIES) entries.delete(entries.keys().next().value);
}

export function forget() { entries.clear(); gen += 1; }
