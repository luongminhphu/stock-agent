// store.js — one store per screen: idle → loading → ready | empty | error.
// Re-loading aborts the previous request so a slow response can't overwrite a newer one.

export function createStore(loader, { isEmpty = (d) => d == null || (Array.isArray(d) && !d.length) } = {}) {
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
      set({ status: 'loading', data: state.data, error: null });
      try {
        const data = await loader(params, signal);
        if (signal.aborted) return;
        set({ status: isEmpty(data) ? 'empty' : 'ready', data, error: null });
      } catch (error) {
        if (signal.aborted || error?.name === 'AbortError') return;
        set({ status: 'error', data: null, error });
      }
    },
    dispose() { controller?.abort(); subs.clear(); },
  };
}
