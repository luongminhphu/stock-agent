// chart-figure.js — every chart ships with a text summary and a table alternative
// (MASTER §5). The table sits in a native <details>, so it needs no script and works
// with the keyboard. The chart itself is drawn into [data-chart] by a charts/* module.
import { html } from '../core/escape.js';
import { numTable } from './num-table.js';

/**
 * @param {{id: string, summary: string|import('../core/escape.js').SafeHtml,
 *          table: {caption: string, columns: object[], rows: object[]}}} opts
 */
export function chartFigure({ id, summary, table }) {
  return html`<figure class="chart-fig">
    <div data-chart="${id}"></div>
    <figcaption>${summary}</figcaption>
    <details class="chart-table"><summary>Xem dạng bảng</summary>
      ${numTable({ id: `${id}-tbl`, caption: table.caption, columns: table.columns, rows: table.rows, stack: false })}
    </details>
  </figure>`;
}

/** Legend marks drawn exactly like the episodes chart marks (not text glyphs). */
export const winMark = html`<svg class="legend-mark" viewBox="0 0 12 12" aria-hidden="true"><circle class="win" cx="6" cy="6" r="5"></circle></svg>`;
export const lossMark = html`<svg class="legend-mark" viewBox="0 0 12 12" aria-hidden="true"><rect class="loss" x="2.5" y="2.5" width="7" height="7" rx="1" transform="rotate(45 6 6)"></rect></svg>`;
