import test from 'node:test';
import assert from 'node:assert/strict';
import { barWidths, formatAmount, queryPath } from '../src/utils/analytics.js';

test('display preserves large exact amounts, micro-units, zero and missing values', () => {
  assert.equal(formatAmount('9007199254740993.000003'), '9,007,199,254,740,993.000003');
  assert.equal(formatAmount('137.130000'), '137.13');
  assert.equal(formatAmount('0.000000'), '0.00');
  assert.equal(formatAmount(null), '—');
});

test('monthly bar scaling supports zero totals and six decimal places', () => {
  assert.deepEqual(barWidths([{amount:'0.000000'}]), [0]);
  assert.deepEqual(barWidths([{amount:'0.000001'}, {amount:'0.000004'}]), [25, 100]);
});

test('drill-down retains dates, currency, merchant and eligibility', () => {
  const path = queryPath('receipts', {start:'2026-11-02', end:'', currency:'USD', merchant:'A & B',
    status:'eligible', month:'2026-11', offset:0});
  assert.equal(path, '/analytics/receipts?start=2026-11-02&currency=USD&merchant=A+%26+B&status=eligible&month=2026-11&offset=0');
});
