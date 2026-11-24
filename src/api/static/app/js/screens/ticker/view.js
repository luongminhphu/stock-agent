// screens/ticker/view.js — pure views for "Chi tiết mã" (unit-tested, no DOM).
// Order follows "evidence first": the natural-frequency answer, then the state it is based
// on, then price and plan. AI is not used here; every number comes from the API.
import { html } from '../../core/escape.js';
import { confidenceLabel, fmtDate, fmtPct, fmtPrice, fmtTime, priceTone } from '../../core/format.js';
import { leanChip, planChip, rangeBar, rangeDomain, tally } from '../../components/evidence.js';
import { chartFigure, lossMark, winMark } from '../../components/chart-figure.js';
import { MAIN_HORIZON, MIN_EPISODES } from '../../components/evidence.js';
import { term } from '../../components/term.js';
import { explainSlot } from '../../components/explain.js';
import { storyList } from '../../components/story-card.js';

export const LOADING_TEXT = 'Đang tải lịch sử giá lần đầu, có thể mất chừng 10–20 giây.';

export const FEATURE_TITLES = {
  trend: 'Xu hướng', range_52w: 'Biên 52 tuần', momentum_3m: 'Động lượng 3 tháng', volume: 'Khối lượng',
  valuation: 'Định giá', market: 'Market', earnings: 'Lợi nhuận',
};
// Glossary keys for the state rows (labels stay as in FEATURE_TITLES).
const FEATURE_TERMS = { range_52w: 'range_52w', momentum_3m: 'momentum_3m', volume: 'volume', valuation: 'valuation', market: 'market' };
export const DECISION_LABELS = { BUY: 'Mua', SELL: 'Bán', HOLD: 'Giữ', ADD: 'Mua thêm', REDUCE: 'Bán bớt' };
const VERDICT = { CORRECT: ['chip--ok', 'Đúng'], INCORRECT: ['chip--bad', 'Sai'], MIXED: ['chip--warn', 'Một phần'] };

export const mainHorizon = (ev) => ev?.horizons?.find((h) => h.horizon === MAIN_HORIZON) ?? null;

export function headerView(t, d) {
  const q = d.quote;
  const tone = q ? priceTone(q.price, { ref: q.ref, ceil: q.ceiling, floor: q.floor }) : '';
  const word = tone === 'ceil' ? ' Ceiling' : tone === 'floor' ? ' Floor' : '';
  const pos = d.position;
  return html`<div class="tk-top">
      <p class="muted">${[d.name, d.exchange].filter(Boolean).join(' · ') || 'Ticker'}</p>
      <div class="tk-px">${q ? html`<span class="num big">${fmtPrice(q.price)}</span>
          <span class="chg ${tone} num">${fmtPct(q.change_ratio, { digits: 2 })}${word}</span>
          <small class="muted">số liệu lúc <time datetime="${q.at}">${fmtTime(q.at)}</time></small>`
        : html`<span class="muted">Chưa có giá.</span>`}</div>
    </div>
    <div class="tk-actions"><button class="btn btn--primary" type="button" data-trade="BUY">Mua</button>
      <button class="btn" type="button" data-trade="SELL"${pos?.qty > 0 ? '' : html` disabled title="Chưa nắm mã này"`}>Bán</button></div>
    ${pos ? html`<p class="tk-pos">Đang nắm <b class="num">${fmtPrice(pos.qty)}</b> cp · ${term('avg_cost', 'Avg cost')} <span class="num">${fmtPrice(pos.avg_cost)}</span>${
      pos.pnl != null ? html` · <span class="chg ${pos.pnl > 0 ? 'up' : pos.pnl < 0 ? 'down' : 'ref'} num">${fmtPct(pos.pnl, { digits: 2 })}</span>` : ''}</p>
    <div class="pos-actions" role="group" aria-label="Điều chỉnh Position ${t}">
      <button class="btn btn--quiet" type="button" data-pos="adjust">Stock dividend / Stock split</button>
      <button class="btn btn--quiet" type="button" data-pos="edit">Sửa Position</button>
      <button class="btn btn--quiet" type="button" data-pos="lock">SL bị khoá</button>
      <button class="btn btn--quiet" type="button" data-pos="history">Lịch sử giao dịch</button></div>` : ''}`;
}

export function answerView(t, ev) {
  const h = mainHorizon(ev);
  if (!ev || !h) {
    return html`<div class="card"><div class="in"><p class="answer">Chưa tính được Base rate cho ${t}.</p></div></div>`;
  }
  const enough = h.episodes >= MIN_EPISODES && h.wins != null;
  const sentence = enough
    ? html`Trong <b>${h.episodes}</b> lần ${t} ở trạng thái tương tự, <b>${h.wins}</b> lần có lãi sau ${MAIN_HORIZON} phiên (~3 tháng).`
    : html`${t} mới có <b>${h.episodes}</b> lần ở trạng thái tương tự — chưa đủ để kết luận.`;
  const others = ev.horizons.filter((x) => x.horizon !== MAIN_HORIZON && x.wins != null && x.episodes >= MIN_EPISODES);
  return html`<div class="card"><header><h2 id="h-ans">Lịch sử của chính ${t} nói gì</h2>
      <span class="meta">${term('base_rate', 'Base rate')} tới phiên ${fmtDate(ev.as_of)}</span></header>
    <div class="in answer-grid">
      <p class="answer">${sentence}</p>
      ${tally(h.wins ?? 0, h.episodes, { large: true })}
      ${enough ? html`<dl class="kv">
        <dt>${term('probability', 'Probability')} lãi (đã điều chỉnh về nền)</dt><dd>${fmtPct(h.win_prob, { sign: false, digits: 0 })} <small class="adv-only">khoảng ${fmtPct(h.prob_low, { sign: false, digits: 0 })}–${fmtPct(h.prob_high, { sign: false, digits: 0 })}</small></dd>
        <dt>${term('baseline', 'Mức nền')} của ${t} (mọi phiên)</dt><dd>${fmtPct(h.base_win, { sign: false, digits: 0 })}</dd>
        <dt>Kết quả ${term('p10_p90', '10%–90%')}</dt><dd>${fmtPct(h.p10, { digits: 0 })} … ${fmtPct(h.p90, { digits: 0 })} · trung vị ${fmtPct(h.median)}</dd>
        <dt>Mức ${term('drawdown', 'sụt')} thường gặp trong kỳ</dt><dd>${fmtPct(h.typical_drawdown)}</dd>
        <dt>${term('confidence', 'Confidence')}</dt><dd>${confidenceLabel(h.episodes)} (${h.episodes} đợt độc lập)</dd>
        ${others.map((o) => html`<dt>Sau ${o.horizon} phiên</dt><dd>${o.wins}/${o.episodes} đợt có lãi</dd>`)}
      </dl>
      ${rangeBar({ p10: h.p10, p90: h.p90, median: h.median }, rangeDomain([h]))}` : ''}
      <p class="act">${leanChip(ev.suggestion)}</p>
      <p class="footnote">Thống kê các lần chính mã này ở trạng thái tương tự — không phải dự báo, không phải khuyến nghị.</p>
      ${enough ? explainSlot('base_rate', {
        horizon: MAIN_HORIZON, episodes: h.episodes, wins: h.wins, win_prob: h.win_prob, prob_low: h.prob_low, prob_high: h.prob_high,
        base_win: h.base_win, p10: h.p10, median: h.median, p90: h.p90, typical_drawdown: h.typical_drawdown,
      }) : ''}
    </div></div>`;
}

export function stateView(ev) {
  if (!ev?.state?.length) return '';
  return html`<div class="card"><header><h2 id="h-st">Trạng thái hiện tại</h2></header><div class="in">
    <ul class="beliefs">${ev.state.map((s) => html`<li><span>${FEATURE_TERMS[s.key] ? term(FEATURE_TERMS[s.key], FEATURE_TITLES[s.key]) : FEATURE_TITLES[s.key] ?? s.key}</span>
      <span>${s.label}${s.matched ? '' : html` <small class="muted">(không dùng để so khớp)</small>`}</span></li>`)}</ul>
    ${ev.notes?.length ? html`<ul class="notes">${ev.notes.map((n) => html`<li>${n}</li>`)}</ul>` : ''}
  </div></div>`;
}

export function priceFigure(t, d) {
  if (!d.candles.length) return html`<div class="card"><div class="in"><p class="muted">Chưa có dữ liệu giá.</p></div></div>`;
  const last = d.candles[d.candles.length - 1];
  const first = d.candles[0];
  const levels = planLevels(d.plan);
  return html`<div class="card"><header><h2 id="h-px">Giá ${d.candles.length} phiên</h2></header><div class="in">${chartFigure({
    id: 'price',
    summary: `${t}: ${fmtPrice(first.close)} (${fmtDate(first.date)}) → ${fmtPrice(last.close)} (${fmtDate(last.date)})${
      levels.length ? ` · ${levels.map((l) => `${l.label} ${fmtPrice(l.value)}`).join(' · ')}` : ''}.`,
    table: {
      caption: `Close ${t}`,
      columns: [{ key: 'd', label: 'Session', cell: (c) => fmtDate(c.date) }, { key: 'c', label: 'Close', align: 'r', cell: (c) => fmtPrice(c.close) }],
      rows: d.candles.slice().reverse(),
    },
  })}${explainSlot('price_chart', priceNumbers(d.candles))}</div></div>`;
}

/** Price-chart numbers for the explainer: market prices only (no plan or position values). */
export function priceNumbers(candles) {
  const cs = (candles ?? []).filter((c) => c && Number.isFinite(c.close));
  if (cs.length < 2) return null;
  const closes = cs.map((c) => c.close);
  const first = closes[0];
  const last = closes[closes.length - 1];
  return { sessions: cs.length, first_close: first, last_close: last, change: first ? last / first - 1 : null, high: Math.max(...closes), low: Math.min(...closes) };
}

export function planLevels(plan) {
  if (!plan) return [];
  return [
    plan.stop_price && { value: plan.stop_price, label: 'Stop-loss', tone: 'down' },
    plan.target_price && { value: plan.target_price, label: 'Target', tone: 'up' },
    plan.entry_price && { value: plan.entry_price, label: 'Entry', tone: 'text-muted' },
  ].filter(Boolean);
}

export function episodesFigure(ev) {
  const h = mainHorizon(ev);
  if (!ev?.episodes?.length || !h) return '';
  const wins = ev.episodes.filter((e) => e.ret > 0).length;
  return html`<div class="card"><header><h2 id="h-ep">Kết quả từng đợt (${MAIN_HORIZON} phiên)</h2></header><div class="in">${chartFigure({
    id: 'episodes',
    summary: html`${winMark}lãi ${lossMark}lỗ · ${wins}/${ev.episodes.length} đợt trên biểu đồ có lãi · trung vị ${fmtPct(h.median)}`,
    table: {
      caption: 'Kết quả từng đợt Base rate',
      columns: [{ key: 'd', label: 'Ngày vào', cell: (e) => fmtDate(e.entry_date) }, { key: 'r', label: `Sau ${MAIN_HORIZON} phiên`, align: 'r', cell: (e) => fmtPct(e.ret) }],
      rows: ev.episodes,
    },
  })}${explainSlot('episodes', { horizon: MAIN_HORIZON, episodes: ev.episodes.length, wins, median: h.median, p10: h.p10, p90: h.p90 })}</div></div>`;
}

// Invalidation status rows ("khi nào Plan sai?"): text carries the meaning, colour only adds to it.
// Full class names are written out so PurgeCSS keeps them.
export const INVALIDATION_STATUS = {
  triggered: ['inval-status inval-status--hit', 'Đã chạm điều kiện'],
  not_triggered: ['inval-status inval-status--ok', 'Chưa chạm'],
  unknown: ['inval-status inval-status--none', 'Chưa đủ số liệu'],
  unquantified: ['inval-status inval-status--none', 'Chưa định lượng'],
};

export function invalidationView(p) {
  const rules = p.invalidation_rules ?? [];
  const checks = p.invalidation;
  let body;
  if (checks?.length) {
    body = html`<ul class="inval">${checks.map((c) => {
      const [cls, word] = INVALIDATION_STATUS[c.status] ?? INVALIDATION_STATUS.unknown;
      return html`<li><span class="${cls}">${word}</span>
        <div><b>${c.label}</b>${c.source === 'assumption' ? html` <small class="muted">(từ giả định của Plan)</small>` : ''}
          ${c.summary ? html`<p class="muted">${c.summary}</p>` : ''}
          ${c.detail?.length ? html`<ul class="notes">${c.detail.map((x) => html`<li>${x}</li>`)}</ul>` : ''}</div></li>`;
    })}</ul>`;
  } else if (rules.length) {
    body = html`<ul class="inval">${rules.map((r) => html`<li><span class="inval-status inval-status--none">Chưa kiểm hôm nay</span><div><b>${r.label}</b></div></li>`)}</ul>`;
  } else {
    body = html`<p class="muted">Chưa có luật định lượng. Thêm luật để hệ thống tự kiểm mỗi ngày bằng số liệu.</p>`;
  }
  return html`<section class="inval-wrap" aria-labelledby="h-inval"><h3 id="h-inval">Khi nào Plan sai?</h3>${body}
    <p><button class="btn btn--quiet" type="button" data-plan-rules>Luật định lượng${rules.length ? ` (${rules.length})` : ''}</button></p></section>`;
}

export function planView(t, d) {
  const p = d.plan;
  if (!p) {
    return html`<div class="card"><header><h2 id="h-plan">Plan</h2></header><div class="in">
      <p class="muted">Chưa có Plan cho ${t}.</p>
      <p><button class="btn btn--primary" type="button" data-plan-new>Lập Plan</button></p></div></div>`;
  }
  const path = d.evidence?.path;
  return html`<div class="card"><header><h2 id="h-plan">${term('plan', 'Plan')}</h2>${planChip(p.light ?? 'unchecked')}
      ${p.checked_at ? html`<span class="meta">kiểm tra lúc ${fmtDate(p.checked_at)}</span>` : ''}</header><div class="in">
    <div class="plan-actions"><button class="btn" type="button" data-plan-detail>Chi tiết</button>
      <button class="btn" type="button" data-plan-edit>Sửa mức giá</button>
      <button class="btn" type="button" data-plan-close>Đóng Plan</button></div>
    ${p.summary ? html`<p>${p.summary}</p>` : ''}
    ${p.reasons.length ? html`<ul class="notes">${p.reasons.map((r) => html`<li>${r}</li>`)}</ul>` : ''}
    <dl class="kv">
      ${p.entry_price ? html`<dt>${term('entry', 'Entry')}</dt><dd>${fmtPrice(p.entry_price)}</dd>` : ''}
      ${p.stop_price ? html`<dt>${term('stop_loss', 'Stop-loss')}</dt><dd>${fmtPrice(p.stop_price)}</dd>` : ''}
      ${p.target_price ? html`<dt>${term('target', 'Target')}</dt><dd>${fmtPrice(p.target_price)}</dd>` : ''}
      ${p.review_by ? html`<dt>Xem lại trước</dt><dd>${fmtDate(p.review_by)}</dd>` : ''}
    </dl>
    ${path && path.episodes >= MIN_EPISODES && path.target_first != null ? html`<p class="footnote">Trong ${path.episodes} đợt Base rate, giá chạm Target trước
      ${fmtPct(path.target_first, { sign: false, digits: 0 })}, chạm Stop-loss trước ${fmtPct(path.stop_first, { sign: false, digits: 0 })}${
      path.neither != null ? `, chưa chạm mức nào ${fmtPct(path.neither, { sign: false, digits: 0 })}` : ''}.</p>` : ''}
    ${invalidationView(p)}
  </div></div>`;
}

export function journalView(t, d) {
  return html`<div class="card"><header><h2 id="h-log">Nhật ký quyết định</h2>
      <button class="btn btn--primary" type="button" data-decide>Ghi quyết định</button></header><div class="in">
    ${d.journal.length ? html`<ol class="journal">${d.journal.map((j) => html`<li>
        <div><b>${DECISION_LABELS[j.type] ?? j.type}</b> <span class="muted">${fmtDate(j.at)}${
          j.price ? html` · <span class="num">${fmtPrice(j.price)}</span>` : ''}${j.quantity ? html` · ${fmtPrice(j.quantity)} cp` : ''}</span>
          ${j.verdict ? html`<span class="chip ${VERDICT[j.verdict]?.[0] ?? 'chip--none'}">${VERDICT[j.verdict]?.[1] ?? j.verdict}${
            j.pnl != null ? ` ${fmtPct(j.pnl)}` : ''}</span>` : ''}</div>
        <p>${j.rationale}</p>
        ${!j.verdict ? html`<div class="row-actions"><button class="btn btn--quiet" type="button" data-evaluate="${j.id}" aria-label="Chấm kết quả quyết định ngày ${fmtDate(j.at)}">Chấm kết quả</button></div>` : ''}</li>`)}</ol>`
      : html`<p class="muted">Chưa ghi quyết định nào cho ${t}.</p>`}
  </div></div>`;
}

const PARTIAL = {
  quote: 'Chưa lấy được giá mới.', evidence: 'Chưa tính được Base rate.', candles: 'Chưa tải được biểu đồ giá.',
  plan: 'Chưa tải được Plan.', invalidation: 'Chưa kiểm được luật định lượng hôm nay.', position: 'Chưa tải được Position.', journal: 'Chưa tải được nhật ký.',
};

export function tickerView(t, { data, meta }) {
  return html`${headerView(t, data)}
    ${storyList(data.stories)}
    ${!data.watched && !data.position && !(meta.partial ?? []).includes('watched') ? html`<p class="tk-watch"><button class="btn" type="button" data-watch>Theo dõi mã này</button></p>` : ''}
    ${(meta.partial ?? []).map((p) => html`<p class="notice" role="status">${PARTIAL[p] ?? 'Một phần số liệu chưa tải được.'}</p>`)}
    <div class="tk-grid">
      <div class="span-7">${answerView(t, data.evidence)}</div>
      <div class="span-5">${stateView(data.evidence)}</div>
      <div class="span-7">${priceFigure(t, data)}</div>
      <div class="span-5">${planView(t, data)}</div>
      <div class="span-7">${episodesFigure(data.evidence)}</div>
      <div class="span-5">${journalView(t, data)}</div>
    </div>`;
}
