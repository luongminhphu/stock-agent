// num-table.js — accessible data table; stacks into labelled rows at ≤ 760px.
import { html } from '../core/escape.js';

/**
 * columns: [{ key, label, align: 'r'|'l', cell?: (row) => SafeHtml|string, rowHeader?: true }]
 */
export function numTable({ id, caption, columns, rows, stack = true }) {
  return html`<div class="table-wrap" tabindex="0" role="region" aria-labelledby="${id}-cap">
    <table class="num-table${stack ? ' num-table--stack' : ''}">
      <caption id="${id}-cap" class="sr-only">${caption}</caption>
      <thead><tr>${columns.map((c) => html`<th scope="col" class="${c.align === 'r' ? 'r' : ''}">${c.label}</th>`)}</tr></thead>
      <tbody>${rows.map((r) => html`<tr>${columns.map((c) => {
        const v = c.cell ? c.cell(r) : r[c.key];
        return c.rowHeader
          ? html`<th scope="row">${v}</th>`
          : html`<td class="${c.align === 'r' ? 'r num' : ''}" data-label="${c.label}">${v}</td>`;
      })}</tr>`)}</tbody>
    </table></div>`;
}
