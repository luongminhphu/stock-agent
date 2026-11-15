// format.js — Vietnamese number/date formatting. Pure functions (unit-tested).

const nf0 = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 0 });
const MINUS = '−';

/** 124600 → "124.600" (VND, grouping dot). */
export function fmtPrice(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  return nf0.format(Math.round(Number(v))).replace(/-/g, MINUS);
}

/** Plain number with fixed decimals, vi-VN grouping: (1284.564, 2) → "1.284,56". */
export function fmtNumber(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  return new Intl.NumberFormat('vi-VN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
    .format(Number(v)).replace(/-/g, MINUS);
}

/** Ratio → percent with sign: 0.0533 → "+5,33%" (digits=2). Ratios come as fractions. */
export function fmtPct(ratio, { digits = 1, sign = true } = {}) {
  if (ratio === null || ratio === undefined || Number.isNaN(Number(ratio))) return '—';
  const v = Number(ratio) * 100;
  const s = Math.abs(v).toFixed(digits).replace('.', ',');
  if (!sign) return `${v < 0 ? MINUS : ''}${s}%`;
  if (Math.abs(v) < 0.5 * 10 ** -digits) return `${(0).toFixed(digits).replace('.', ',')}%`;
  return `${v > 0 ? '+' : MINUS}${s}%`;
}

/** Natural frequency: (9, 14) → "9/14". */
export function fmtFreq(wins, n) {
  if (!n) return '—';
  return `${wins}/${n}`;
}

/** Confidence label from episode count (mirrors market.baserate._confidence). */
export function confidenceLabel(n) {
  if (!n || n < 5) return 'không đủ';
  if (n < 10) return 'thấp';
  if (n < 20) return 'vừa';
  return 'cao';
}

/** Price tone by VN convention; ceiling/floor take precedence over up/down. */
export function priceTone(price, { ref, ceil, floor } = {}) {
  if (price === null || price === undefined || ref === null || ref === undefined) return '';
  if (ceil !== undefined && ceil !== null && price >= ceil) return 'ceil';
  if (floor !== undefined && floor !== null && price <= floor) return 'floor';
  if (price > ref) return 'up';
  if (price < ref) return 'down';
  return 'ref';
}

const ICT = 'Asia/Ho_Chi_Minh';
const dfDate = new Intl.DateTimeFormat('vi-VN', { timeZone: ICT, day: '2-digit', month: '2-digit', year: 'numeric' });
const dfTime = new Intl.DateTimeFormat('vi-VN', { timeZone: ICT, hour: '2-digit', minute: '2-digit', hour12: false });

export function fmtDate(value) {
  if (!value) return '—';
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : dfDate.format(d);
}

export function fmtTime(value) {
  if (!value) return '—';
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : dfTime.format(d);
}
