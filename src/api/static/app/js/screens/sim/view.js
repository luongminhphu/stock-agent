// screens/sim/view.js — pure views for "Giả lập VN30F" (read-only on /app; controls stay on
// the legacy dashboard). Results as natural frequency: "W/N lệnh có lãi".
import { html } from '../../core/escape.js';
import { fmtDate, fmtNumber, fmtPrice, fmtTime } from '../../core/format.js';
import { kpi } from '../../components/evidence.js';
import { numTable } from '../../components/num-table.js';

const SIDE = { LONG: ['▲', 'Mua'], SHORT: ['▼', 'Bán'] };
const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : 'ref');

export function simView(s) {
  const c = s.config ?? {};
  const st = s.stats ?? {};
  const open = s.open;
  const trades = (s.trades ?? []).slice(0, 20);
  return html`<p class="sim-status">${c.active ? html`<span class="chip chip--ok">Đang chạy</span>` : html`<span class="chip chip--none">Đang tắt</span>`}
      ${c.series ?? 'F1M'} · ${c.qty ?? 1} HĐ · ${c.mode === 'atr' ? 'Stop/Target theo ATR' : `Stop ${c.stop_points ?? '—'} · Target ${c.target_points ?? '—'} điểm`}
      ${c.last_run_at ? html`<span class="muted">· chạy lần cuối ${fmtTime(c.last_run_at)} ${fmtDate(c.last_run_at)}</span>` : ''}</p>
    <div class="hero">
      ${kpi({ label: 'Lệnh đã đóng', value: st.trades ? `${st.wins}/${st.trades}` : '0', sub: st.trades ? 'lệnh có lãi' : 'chưa có lệnh nào' })}
      ${kpi({ label: 'Tổng lãi/lỗ', value: html`<span class="chg ${tone(st.total_pnl ?? 0)}">${fmtPrice(st.total_pnl ?? 0)}</span>`, sub: 'đã trừ phí' })}
      ${kpi({ label: 'Sụt giảm lớn nhất', value: fmtPrice(st.max_drawdown ?? 0), sub: st.profit_factor != null ? `profit factor ${fmtNumber(st.profit_factor, 2)}` : '' })}
    </div>
    <div class="card"><header><h2 id="h-open">Vị thế đang mở</h2></header><div class="in">
      ${open ? html`<p>${(SIDE[open.side] ?? ['', open.side])[0]} ${(SIDE[open.side] ?? ['', open.side])[1]} ${open.qty} HĐ ${open.contract_code} @ ${fmtNumber(open.entry_price, 1)}
        ${open.unrealized_pnl != null ? html` · <span class="chg ${tone(open.unrealized_pnl)}">${fmtPrice(open.unrealized_pnl)}</span>` : ''}</p>`
        : html`<p class="muted">Không có vị thế giả lập nào đang mở.</p>`}</div></div>
    <div class="card"><header><h2 id="h-trades">20 lệnh gần nhất</h2></header><div class="in">
      ${trades.length ? numTable({ id: 'sim-trades', caption: 'Lệnh giả lập gần nhất', rows: trades,
        columns: [
          { key: 'd', label: 'Vào lệnh', rowHeader: true, cell: (t) => html`${fmtDate(t.entry_at)}<small>${fmtTime(t.entry_at)}</small>` },
          { key: 's', label: 'Chiều', cell: (t) => { const [g, l] = SIDE[t.side] ?? ['', t.side]; return html`<span aria-hidden="true">${g}</span> ${l} · ${t.qty} HĐ`; } },
          { key: 'p', label: 'Giá vào → ra', align: 'r', cell: (t) => `${fmtNumber(t.entry_price, 1)} → ${t.exit_price != null ? fmtNumber(t.exit_price, 1) : '—'}` },
          { key: 'l', label: 'Lãi/lỗ', align: 'r', cell: (t) => (t.realized_pnl == null ? '—' : html`<span class="chg ${tone(t.realized_pnl)}">${fmtPrice(t.realized_pnl)}</span>`) },
          { key: 'r', label: 'Lý do đóng', cell: (t) => t.exit_reason ?? '—' },
        ] }) : html`<p class="muted">Chưa có lệnh nào.</p>`}
    </div></div>
    <p class="footnote">Bật/tắt và chỉnh tham số giả lập: dùng <a href="/dashboard">dashboard hiện tại</a>. Giả lập trên dữ liệu thật, không đặt lệnh thật.</p>`;
}
