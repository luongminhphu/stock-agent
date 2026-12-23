// store.js — one store per screen: idle → loading → ready | empty | error.
// Re-loading aborts the previous request so a slow response can't overwrite a newer one.
// With `cacheKey`, a screen seen before shows its last data at once (`refreshing: true`) and
// refreshes in the background; a failed refresh keeps that data.
import { generation, recall, remember } from './screen-cache.js';

export function createStore(loader, { isEmpty = (d) => d == null || (Array.isArray(d) && !d.length), cacheKey = null } = {}) {
  let state = { status: 'idle', data: null, error: null };
  let controller = null;
  const subs = new Set();

  const set = (next) => {
    state = next;
    subs.forEach((fn) => fn(state));
  };

  return {
    get state() { return state; },
    subscribe(fn) { subs.add(fn); fn(state); return () => subs.delete(fn); },
    async load(params) {
      controller?.abort();
      controller = new AbortController();
      const { signal } = controller;
      const key = typeof cacheKey === 'function' ? cacheKey(params) : cacheKey;
      const cached = key ? recall(key) : undefined;
      const done = (data) => ({ status: isEmpty(data) ? 'empty' : 'ready', data, error: null, refreshing: false });
      if (cached !== undefined) set({ ...done(cached), refreshing: true });
      else set({ status: 'loading', data: state.data, error: null });
      const started = generation();
      try {
        const data = await loader(params, signal);
        if (signal.aborted) return;
        if (key && started === generation()) remember(key, data);
        set(done(data));
      } catch (error) {
        if (signal.aborted || error?.name === 'AbortError') return;
        set(cached !== undefined ? done(cached) : { status: 'error', data: null, error });
      }
    },
    dispose() { controller?.abort(); subs.clear(); },
  };
}
