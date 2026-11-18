// term.js — glossary terms in labels: `term(key, label)` renders a toggletip button; one shared
// popover (Popover API, anchor positioning with a script fallback) shows the definition.
//
// Behaviour (modern-web-guidance: interest-triggered-tooltips, toggletip pattern):
// - hover with a fine pointer opens it after a short delay, and it stays open while the pointer
//   is over the button or the popover (WCAG 1.4.13 hoverable);
// - click / tap / Enter / Space toggle it ("pinned": hover-out does not close it);
// - Esc closes it and focus stays on (or returns to) the button; light dismiss closes it too;
// - the button carries aria-expanded (synced from the popover's `toggle` event) and, while open,
//   aria-describedby → the popover, which has role="tooltip". Focus never moves into it.
// Explicit wrapping at render sites only: callers pass a known glossary key, never free text.
import { html, render } from '../core/escape.js';
import { glossaryLoaded, lookup } from '../core/glossary.js';

export const POP_ID = 'term-pop';
export const LEVEL_LABEL = { co_ban: 'Cơ bản', chuyen_sau: 'Chuyên sâu' };
const OPEN_DELAY = 250;
const CLOSE_DELAY = 200;

/**
 * A glossary term inside a label. `key` is a glossary key (or display term / alias); `label` is
 * the visible text (defaults to the glossary's display term, then the key). Once the glossary is
 * loaded, an unknown key renders as plain text.
 */
export function term(key, label) {
  const t = lookup(key);
  const text = label ?? t?.term ?? key;
  if (glossaryLoaded() && !t) return html`${text}`;
  return html`<button type="button" class="term" data-term="${t?.key ?? key}" aria-expanded="false" aria-controls="${POP_ID}">${text}</button>`;
}

/** Popover content for one term (every field escaped). `null` → "no definition yet". */
export function termCard(t) {
  if (!t) return html`<p class="term-pop-empty">Chưa có định nghĩa cho thuật ngữ này.</p>`;
  return html`<div class="term-pop-head"><strong>${t.term}</strong>
      <span class="chip chip--none">${LEVEL_LABEL[t.level] ?? t.level}</span>
      ${t.ai_explained ? html`<span class="chip term-ai">${t.label || 'AI giải thích'}</span>` : ''}</div>
    <p class="term-def">${t.definition}</p>
    ${t.example ? html`<p class="term-ex"><span>Ví dụ:</span> ${t.example}</p>` : ''}
    ${t.why ? html`<p class="term-why"><span>Vì sao quan trọng:</span> ${t.why}</p>` : ''}`;
}

const hasCss = (rule) => { try { return Boolean(globalThis.CSS?.supports?.(rule)); } catch { return false; } };

/**
 * Wire every `.term` button in `doc` to one shared popover. Returns the controller (open/close
 * are exposed for tests). `lookupFn` defaults to the session glossary.
 */
export function installTerms({ doc = document, win = window, lookupFn = lookup } = {}) {
  const pop = doc.createElement('div');
  pop.id = POP_ID;
  pop.className = 'term-pop';
  pop.setAttribute('role', 'tooltip');
  const native = typeof pop.showPopover === 'function';
  // setAttribute, not the IDL property (works the same with or without native support).
  if (native) pop.setAttribute('popover', 'auto'); else pop.hidden = true;
  doc.body.append(pop);
  const anchored = native && hasCss('anchor-name: --a') && hasCss('position-area: block-end');
  const finePointer = () => Boolean(win.matchMedia?.('(hover: hover) and (pointer: fine)').matches);

  let current = null;
  let pinned = false;
  let openTimer = 0;
  let closeTimer = 0;
  let downWasPinned = false;
  const clear = () => { win.clearTimeout(openTimer); win.clearTimeout(closeTimer); };

  const isOpen = () => {
    if (!native) return !pop.hidden;
    try { return pop.matches(':popover-open'); } catch { return current !== null; }
  };

  function reset(btn) {
    if (!btn) return;
    btn.setAttribute('aria-expanded', 'false');
    btn.removeAttribute('aria-describedby');
    if (anchored && btn.style) btn.style.anchorName = '';
  }

  function place(btn) {
    if (anchored) { btn.style.anchorName = '--term'; return; }
    const r = btn.getBoundingClientRect?.();
    if (!r) return;
    const w = pop.offsetWidth || 320;
    const h = pop.offsetHeight || 160;
    const vw = win.innerWidth || 1024;
    const vh = win.innerHeight || 768;
    const left = Math.max(8, Math.min(r.left, vw - w - 8));
    const below = r.bottom + 6;
    const top = below + h > vh - 8 && r.top - h - 6 >= 8 ? r.top - h - 6 : below;
    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  function open(btn, { pin = false } = {}) {
    clear();
    if (current && current !== btn) close();
    // Inside a modal <dialog> everything outside it is inert: host the popover in that dialog.
    const host = btn.closest?.('dialog[open]') ?? doc.body;
    if (pop.parentNode !== host) {
      if (isOpen()) { if (native) { try { pop.hidePopover(); } catch { /* closed */ } } else pop.hidden = true; }
      host.append(pop);
    }
    const key = btn.getAttribute('data-term');
    render(pop, termCard(lookupFn(key)));
    current = btn;
    pinned = pin || pinned;
    btn.setAttribute('aria-expanded', 'true');
    btn.setAttribute('aria-describedby', POP_ID);
    if (!isOpen()) {
      if (native) {
        try { pop.showPopover({ source: btn }); } catch { try { pop.showPopover(); } catch { /* detached */ } }
      } else {
        pop.hidden = false;
      }
    }
    place(btn);
  }

  function close({ returnFocus = false } = {}) {
    clear();
    const btn = current;
    current = null;
    pinned = false;
    if (isOpen()) {
      if (native) { try { pop.hidePopover(); } catch { /* already closed */ } } else pop.hidden = true;
    }
    reset(btn);
    if (returnFocus && btn?.isConnected) btn.focus();
  }

  const termOf = (e) => e.target?.closest?.('.term[data-term]') ?? null;

  const onPointerDown = (e) => {
    const btn = termOf(e);
    downWasPinned = Boolean(btn && btn === current && pinned);
    // Script fallback for light dismiss when the Popover API is missing.
    if (!native && current && !btn && !pop.contains(e.target)) close();
  };
  const onClick = (e) => {
    const btn = termOf(e);
    if (!btn) return;
    e.preventDefault();
    if (downWasPinned || (btn === current && pinned && isOpen())) { downWasPinned = false; close({ returnFocus: true }); return; }
    downWasPinned = false;
    open(btn, { pin: true });
  };
  const onKey = (e) => {
    if (e.key !== 'Escape' || !current) return;
    // Native popovers get Esc from the browser (topmost close watcher first, so an enclosing
    // dialog stays open); `toggle` then syncs the trigger. Script fallback: close it here.
    if (native && isOpen()) return;
    e.preventDefault();
    close({ returnFocus: true });
  };
  const onOver = (e) => {
    const btn = termOf(e);
    if (!btn || e.pointerType === 'touch' || !finePointer()) return;
    win.clearTimeout(closeTimer);
    if (btn === current) return;
    win.clearTimeout(openTimer);
    openTimer = win.setTimeout(() => open(btn), current ? 0 : OPEN_DELAY);
  };
  const scheduleClose = () => {
    win.clearTimeout(openTimer);
    if (!current || pinned) return;
    win.clearTimeout(closeTimer);
    closeTimer = win.setTimeout(() => { if (!pinned) close(); }, CLOSE_DELAY);
  };
  const onOut = (e) => {
    const btn = termOf(e);
    if (!btn) return;
    if (e.relatedTarget && btn.contains?.(e.relatedTarget)) return;
    scheduleClose();
  };
  const onToggle = (e) => {
    // Light dismiss / Esc handled by the browser: keep the trigger's state in sync.
    if (e.newState === 'closed' && current) { const btn = current; current = null; pinned = false; reset(btn); }
  };

  doc.addEventListener('pointerdown', onPointerDown, true);
  doc.addEventListener('click', onClick);
  doc.addEventListener('keydown', onKey);
  doc.addEventListener('pointerover', onOver);
  doc.addEventListener('pointerout', onOut);
  pop.addEventListener('toggle', onToggle);
  pop.addEventListener('pointerenter', () => win.clearTimeout(closeTimer));
  pop.addEventListener('pointerleave', scheduleClose);
  win.addEventListener('hashchange', () => close());

  return { pop, open, close, get current() { return current; }, get pinned() { return pinned; } };
}
