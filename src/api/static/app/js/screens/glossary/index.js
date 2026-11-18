// screens/glossary — "Thuật ngữ" (#/thuat-ngu, #/thuat-ngu?tab=de-xuat&q=…): one store that
// reads the glossary and the pending AI suggestions; writes go through POST approve / reject
// and POST /api/v2/glossary/suggestions (request a definition for a missing term).
import { get, post } from '../../core/api.js';
import { html, render } from '../../core/escape.js';
import { createStore } from '../../core/store.js';
import { loadGlossary } from '../../core/glossary.js';
import { announce, toast } from '../../components/feedback.js';
import { pending } from '../../components/form-field.js';
import { renderState } from '../../components/state-view.js';
import {
  TABS, countText, requestSuggestion, reviewError, reviewSuggestion, suggestionsView, tabsView, termsList, termsView,
} from './view.js';

const VALID = new Set(TABS.map((t) => t.key));

function readQuery() {
  const q = new URLSearchParams(location.hash.split('?')[1] ?? '');
  return { tab: VALID.has(q.get('tab')) ? q.get('tab') : 'bang', q: (q.get('q') ?? '').slice(0, 80) };
}

function writeQuery(tab, q) {
  const p = new URLSearchParams();
  if (tab !== 'bang') p.set('tab', tab);
  if (q) p.set('q', q);
  const s = p.toString();
  history.replaceState(null, '', `#/thuat-ngu${s ? `?${s}` : ''}`);
}

async function loadAll(signal) {
  const [terms, sugs] = await Promise.all([
    get('/api/v2/glossary', { signal }),
    get('/api/v2/glossary/suggestions?status=pending', { signal }).catch((err) => {
      if (err?.name === 'AbortError') throw err;
      return { data: { items: [] }, failed: true };
    }),
  ]);
  return { terms: terms?.data?.items ?? [], suggestions: sugs?.data?.items ?? [], suggestionsFailed: Boolean(sugs.failed) };
}

export function mount(el) {
  document.title = 'Thuật ngữ · stock-agent';
  render(el, html`<section class="glossary">
    <h1 class="page-title" tabindex="-1">Thuật ngữ</h1>
    <p class="muted gl-intro">Định nghĩa viết tay cho các thuật ngữ trên giao diện. Định nghĩa do AI soạn luôn gắn nhãn “AI giải thích” và chỉ hiện sau khi bạn duyệt.</p>
    <div data-body></div></section>`);
  const body = el.querySelector('[data-body]');
  let { tab, q } = readQuery();
  let prefill = '';
  let formError = '';
  let requestAvailable = true;
  let announceTimer = 0;

  const store = createStore((_, signal) => loadAll(signal), { isEmpty: () => false });

  const draw = (state) => {
    if (renderState(body, state, { onRetry: () => store.load(), rows: 6 })) return;
    const d = state.data;
    render(body, html`${tabsView(tab, { terms: d.terms.length, pending: d.suggestions.length })}
      <div class="gl-panel">${tab === 'bang' ? termsView(d.terms, q)
        : html`${d.suggestionsFailed ? html`<p class="notice" role="status">Chưa tải được danh sách đề xuất.</p>` : ''}
          ${suggestionsView(d.suggestions, { prefill, error: formError, available: requestAvailable })}`}</div>`);
  };
  const unsubscribe = store.subscribe(draw);

  const reloadFocus = async (sel) => {
    await store.load();
    (body.querySelector(sel) ?? el.querySelector('.page-title'))?.focus();
  };

  const onInput = (e) => {
    if (e.target.id !== 'gl-q') return;
    q = e.target.value.slice(0, 80);
    writeQuery(tab, q);
    const items = store.state.data?.terms ?? [];
    const results = body.querySelector('[data-gl-results]');
    if (results) render(results, termsList(items, q));
    const count = body.querySelector('#gl-count');
    if (count) count.textContent = countText(items, q);
    clearTimeout(announceTimer);
    announceTimer = setTimeout(() => announce(countText(items, q)), 400);
  };

  const onClick = async (e) => {
    const t = e.target.closest('[data-gl-tab]');
    if (t) {
      tab = t.dataset.glTab;
      if (t.dataset.glSuggestTerm !== undefined) prefill = t.dataset.glSuggestTerm;
      writeQuery(tab, q);
      draw(store.state);
      (tab === 'de-xuat' && prefill ? body.querySelector('#gl-term') : body.querySelector(`[data-gl-tab="${tab}"]`))?.focus();
      return;
    }
    const a = e.target.closest('[data-gl-approve], [data-gl-reject]');
    if (!a) return;
    const approve = a.hasAttribute('data-gl-approve');
    const id = approve ? a.dataset.glApprove : a.dataset.glReject;
    const restore = pending(a, approve ? 'Đang duyệt…' : 'Đang từ chối…');
    try {
      await reviewSuggestion(id, approve ? 'approve' : 'reject', { send: post });
      toast(approve ? 'Đã duyệt: định nghĩa hiện trong bảng thuật ngữ với nhãn “AI giải thích”.' : 'Đã từ chối đề xuất.');
      if (approve) loadGlossary({ force: true });
      await reloadFocus('[data-gl-approve], [data-gl-tab="de-xuat"]');
    } catch (err) {
      restore();
      toast(reviewError(err), { error: true });
    }
  };

  const onSubmit = async (e) => {
    const form = e.target.closest('[data-gl-request]');
    if (!form) return;
    e.preventDefault();
    const input = form.querySelector('#gl-term');
    const button = form.querySelector('[type="submit"]');
    prefill = input.value;
    const restore = pending(button, 'Đang nhờ AI…');
    const res = await requestSuggestion(input.value, { send: post });
    restore();
    if (res.ok) {
      prefill = '';
      formError = '';
      toast('Đã có đề xuất mới, chờ bạn duyệt.');
      await reloadFocus('#gl-term');
      return;
    }
    if (res.unavailable) requestAvailable = false;
    formError = res.error ?? '';
    draw(store.state);
    body.querySelector(requestAvailable ? '#gl-term' : '[data-gl-tab="de-xuat"]')?.focus();
  };

  body.addEventListener('input', onInput);
  body.addEventListener('click', onClick);
  body.addEventListener('submit', onSubmit);
  store.load();

  return () => {
    clearTimeout(announceTimer);
    body.removeEventListener('input', onInput);
    body.removeEventListener('click', onClick);
    body.removeEventListener('submit', onSubmit);
    unsubscribe();
    store.dispose();
  };
}
