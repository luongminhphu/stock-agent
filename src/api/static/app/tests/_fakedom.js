// _fakedom.js — just enough DOM for controller tests (no dependencies): attributes, events,
// closest()/matches() for simple selectors (tag, .class, [attr], [attr="v"], comma lists).
function matchOne(el, sel) {
  const m = sel.trim().match(/^([a-z]+)?((?:\.[\w-]+)*)((?:\[[^\]]+\])*)$/i);
  if (!m) return false;
  const [, tag, classes, attrs] = m;
  if (tag && el.tagName !== tag.toUpperCase()) return false;
  for (const c of classes.split('.').filter(Boolean)) if (!el.classList.contains(c)) return false;
  for (const a of attrs.match(/\[[^\]]+\]/g) ?? []) {
    const [, name, value] = a.match(/^\[([\w-]+)(?:="([^"]*)")?\]$/) ?? [];
    if (!name || !el.hasAttribute(name)) return false;
    if (value !== undefined && el.getAttribute(name) !== value) return false;
  }
  return true;
}

export class FakeEl {
  constructor(tag = 'div', doc = null) {
    this.tagName = tag.toUpperCase();
    this.ownerDocument = doc;
    this.attrs = new Map();
    this.children = [];
    this.parentNode = null;
    this.listeners = new Map();
    this.style = {};
    this.dataset = {};
    this.focused = false;
    this.innerHTML = '';
    const self = this;
    this.classList = { contains: (c) => (self.attrs.get('class') ?? '').split(/\s+/).includes(c) };
  }
  set className(v) { this.attrs.set('class', v); }
  get className() { return this.attrs.get('class') ?? ''; }
  set id(v) { this.attrs.set('id', v); }
  get id() { return this.attrs.get('id') ?? ''; }
  set hidden(v) { if (v) this.attrs.set('hidden', ''); else this.attrs.delete('hidden'); }
  get hidden() { return this.attrs.has('hidden'); }
  get isConnected() { let n = this; while (n.parentNode) n = n.parentNode; return n === this.ownerDocument?.documentElement; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  removeAttribute(k) { this.attrs.delete(k); }
  hasAttribute(k) { return this.attrs.has(k); }
  append(...cs) { for (const c of cs) { c.parentNode?.children.splice(c.parentNode.children.indexOf(c), 1); c.parentNode = this; this.children.push(c); } }
  contains(o) { for (let n = o; n; n = n.parentNode) if (n === this) return true; return false; }
  matches(sel) { return sel.split(',').some((s) => matchOne(this, s)); }
  closest(sel) { for (let n = this; n; n = n.parentNode) if (n.matches?.(sel)) return n; return null; }
  querySelector(sel) {
    for (const c of this.children) { if (c.matches(sel)) return c; const d = c.querySelector(sel); if (d) return d; }
    return null;
  }
  querySelectorAll(sel) {
    const out = [];
    for (const c of this.children) { if (c.matches(sel)) out.push(c); out.push(...c.querySelectorAll(sel)); }
    return out;
  }
  addEventListener(type, fn) { if (!this.listeners.has(type)) this.listeners.set(type, []); this.listeners.get(type).push(fn); }
  removeEventListener(type, fn) { const l = this.listeners.get(type) ?? []; const i = l.indexOf(fn); if (i >= 0) l.splice(i, 1); }
  focus() { if (this.ownerDocument) this.ownerDocument.activeElement = this; }
  getBoundingClientRect() { return { left: 100, top: 100, bottom: 120, right: 160, width: 60, height: 20 }; }
}

/** A popover-capable element (native Popover API stand-in). */
export class FakePopoverEl extends FakeEl {
  constructor(tag, doc) { super(tag, doc); this.open = false; }
  showPopover() { this.open = true; this.fire('toggle', { newState: 'open' }); }
  hidePopover() { if (!this.open) throw new Error('InvalidStateError'); this.open = false; this.fire('toggle', { newState: 'closed' }); }
  matches(sel) { return sel === ':popover-open' ? this.open : super.matches(sel); }
  fire(type, props) { for (const fn of this.listeners.get(type) ?? []) fn({ target: this, ...props }); }
}

export function fakeDocument({ popover = false } = {}) {
  const doc = { activeElement: null };
  doc.documentElement = new FakeEl('html', doc);
  doc.body = new FakeEl('body', doc);
  doc.documentElement.append(doc.body);
  doc.createElement = (tag) => (popover && tag === 'div' ? new FakePopoverEl(tag, doc) : new FakeEl(tag, doc));
  const listeners = new Map();
  doc.addEventListener = (type, fn) => { if (!listeners.has(type)) listeners.set(type, []); listeners.get(type).push(fn); };
  /** Dispatch on the document (delegated listeners); returns the event. */
  doc.dispatch = (type, props) => {
    const e = { type, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...props };
    for (const fn of listeners.get(type) ?? []) fn(e);
    return e;
  };
  return doc;
}

export function fakeWindow() {
  const timers = [];
  return {
    timers,
    innerWidth: 1440,
    innerHeight: 900,
    matchMedia: () => ({ matches: true }),
    setTimeout: (fn) => { timers.push(fn); return timers.length; },
    clearTimeout: (id) => { if (id) timers[id - 1] = null; },
    addEventListener() {},
    /** Run every pending timer once. */
    flush() { const fns = timers.splice(0); fns.forEach((fn) => fn?.()); },
  };
}
