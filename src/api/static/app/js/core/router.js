// router.js — hash router with deep links (#/ma/FPT). Each route mounts a screen
// module exposing mount(el, params) → optional unmount(). Focus moves to the new
// page heading so screen readers announce the change.

export function compile(pattern) {
  const keys = [];
  const re = new RegExp(
    '^' + pattern.replace(/\//g, '\\/').replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '$',
  );
  return (path) => {
    const m = re.exec(path);
    if (!m) return null;
    return Object.fromEntries(keys.map((k, i) => [k, decodeURIComponent(m[i + 1])]));
  };
}

export function createRouter({ routes, outlet, fallback = '/danh-muc', onChange = () => {} }) {
  const table = routes.map((r) => ({ ...r, match: compile(r.path) }));
  let unmount = null;

  function resolve(path) {
    for (const r of table) {
      const params = r.match(path);
      if (params) return { route: r, params };
    }
    return null;
  }

  let seq = 0; // navigation counter: a slower, older navigation must not overwrite a newer one

  async function go() {
    const mine = ++seq;
    // Screens may keep UI state in a query (#/danh-muc?loc=held); routes match the path only.
    const path = location.hash.replace(/^#/, '').split('?')[0] || fallback;
    const hit = resolve(path);
    if (!hit) { location.replace(`#${fallback}`); return; }
    const screen = await hit.route.load();
    if (mine !== seq) return;
    if (typeof unmount === 'function') unmount();
    unmount = null;
    outlet.replaceChildren();
    const dispose = await screen.mount(outlet, hit.params);
    if (mine !== seq) { if (typeof dispose === 'function') dispose(); return; }
    unmount = dispose;
    onChange(hit.route, hit.params);
    outlet.querySelector('h1')?.focus({ preventScroll: true });
  }

  return {
    start() { addEventListener('hashchange', go); go(); },
    navigate(path) { location.hash = path; },
    resolve,
  };
}
