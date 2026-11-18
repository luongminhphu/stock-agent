// num-table.js — accessible data table; stacks into labelled rows at ≤ 760px.
import { html } from '../core/escape.js';
import { term } from './term.js';

/**
 * columns: [{ key, label, align: 'r'|'l', cell?: (row) => SafeHtml|string, rowHeader?: true,
 *             term?: glossary key (header becomes a term button), head?: SafeHtml header,
 *             adv?: true (column only in "Chuyên sâu") }]
 * `label` stays plain text: it is also the stacked-row label (data-label attribute).
 */
const cls = (base, c) => [base, c.adv ? 'adv-only' : ''].filter(Boolean).join(' ');

export function numTable({ id, caption, columns, rows, stack = true }) {
  return html`<div class="table-wrap" tabindex="0" role="region" aria-labelledby="${id}-cap">
    <table class="num-table${stack ? ' num-table--stack' : ''}">
      <caption id="${id}-cap" class="sr-only">${caption}</caption>
      <thead><tr>${columns.map((c) => html`<th scope="col" class="${cls(c.align === 'r' ? 'r' : '', c)}">${c.head ?? (c.term ? term(c.term, c.label) : c.label)}</th>`)}</tr></thead>
      <tbody>${rows.map((r) => html`<tr>${columns.map((c) => {
        const v = c.cell ? c.cell(r) : r[c.key];
        return c.rowHeader
          ? html`<th scope="row">${v}</th>`
          : html`<td class="${cls(c.align === 'r' ? 'r num' : '', c)}" data-label="${c.label}">${v}</td>`;
      })}</tr>`)}</tbody>
    </table></div>`;
}
