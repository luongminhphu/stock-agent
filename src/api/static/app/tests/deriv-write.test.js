import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildClose, buildOpen } from '../js/screens/derivatives/position-dialog.js';
import { bookView } from '../js/screens/derivatives/view.js';
import { buildSimConfig } from '../js/screens/sim/sim-dialog.js';
import { rulesText } from '../js/screens/sim/view.js';

const CODES = ['VN30F2611', 'VN30F2612'];

test('open position: valid body, decimal comma, purpose defaults to trade', () => {
  const { body } = buildOpen({ contract: 'VN30F2611', side: 'SHORT', qty: '2', price: '1348,5', note: ' phòng hộ ' }, CODES);
  assert.deepEqual(body, { contract_code: 'VN30F2611', side: 'SHORT', qty: 2, entry_price: 1348.5, purpose: 'trade', note: 'phòng hộ' });
  assert.equal(buildOpen({ contract: 'VN30F2611', side: 'LONG', qty: '1', price: '1350', purpose: 'hedge' }, CODES).body.purpose, 'hedge');
});

test('open position: errors next to the right fields', () => {
  const { errors } = buildOpen({ contract: 'XYZ', side: 'FLAT', qty: '1.5', price: '-1' }, CODES);
  assert.deepEqual(Object.keys(errors).sort(), ['contract', 'price', 'qty', 'side']);
  assert.match(buildOpen({ contract: 'VN30F2611', side: 'LONG', qty: '', price: '' }, CODES).errors.qty, /Nhập số Contract/);
});

test('close position: exit price required and positive', () => {
  assert.deepEqual(buildClose({ price: '1.360,5' }).body, { exit_price: 1360.5 });
  assert.ok(buildClose({ price: '' }).errors.price);
  assert.ok(buildClose({ price: '0' }).errors.price);
});

test('book rows carry a labelled close button', () => {
  const out = String(bookView([{ id: 7, contract_code: 'VN30F2611', side: 'LONG', qty: 1, entry_price: 1340, mark_price: 1350, unrealized_pnl: 1000000, days_to_expiry: 10 }]));
  assert.match(out, /data-pos-close="7" aria-label="Đóng Position VN30F2611 Long"/);
});

const CFG = { series: 'F1M', qty: 1, mode: 'follow', stop_points: 15, target_points: 30, stop_atr: null, target_atr: null, crowd_atr: 0.8, alert_margin_pct: null, avoid_round: true };
const FORM = { series: 'F1M', qty: '1', mode: 'follow', stop_points: '15', target_points: '30', stop_atr: '', target_atr: '', crowd_atr: '0,8', alert_margin_pct: '', avoid_round: 'on' };

test('sim config: unchanged form sends nothing', () => {
  assert.deepEqual(buildSimConfig(FORM, CFG).body, {});
});

test('sim config: only changed fields; empty clears with null; unchecked box sends false', () => {
  const { body } = buildSimConfig({ ...FORM, qty: '3', mode: 'auto', stop_points: '', stop_atr: '1,5', crowd_atr: '', avoid_round: undefined }, CFG);
  assert.deepEqual(body, { qty: 3, mode: 'auto', stop_points: null, stop_atr: 1.5, crowd_atr: null, avoid_round: false });
});

test('sim config: range errors', () => {
  const { errors } = buildSimConfig({ ...FORM, qty: '0', stop_atr: '11', alert_margin_pct: 'abc' }, CFG);
  assert.deepEqual(Object.keys(errors).sort(), ['alert_margin_pct', 'qty', 'stop_atr']);
});

test('sim rules text: ATR wins over points, off when neither', () => {
  assert.equal(rulesText({ stop_points: 15, stop_atr: 1.5, target_points: null }), 'Stop-loss 1,5×ATR · Take-profit tắt');
});
