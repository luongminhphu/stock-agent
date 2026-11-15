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

export function createRouter({ routes, outlet, fallback = '/hom-nay', onChange = () => {} }) {
  const table = routes.map((r) => ({ ...r, match: compile(r.path) }));
  let unmount = null;

  function resolve(path) {
    for (const r of table) {
      const params = r.match(path);
      if (params) return { route: r, params };
    }
    return null;
  }

  async function go() {
    const path = location.hash.replace(/^#/, '') || fallback;
    const hit = resolve(path);
    if (!hit) { location.replace(`#${fallback}`); return; }
    if (typeof unmount === 'function') unmount();
    outlet.replaceChildren();
    const screen = await hit.route.load();
    unmount = await screen.mount(outlet, hit.params);
    onChange(hit.route, hit.params);
    outlet.querySelector('h1')?.focus({ preventScroll: true });
  }

  return {
    start() { addEventListener('hashchange', go); go(); },
    navigate(path) { location.hash = path; },
    resolve,
  };
}
