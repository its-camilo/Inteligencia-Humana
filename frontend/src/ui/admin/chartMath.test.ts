import { test } from 'node:test';
import assert from 'node:assert/strict';
import { rangeFor } from './chartMath.ts';

test('los presets de fecha cuentan hacia atrás desde hoy', () => {
  const today = new Date(2026, 11, 10);
  assert.deepEqual(rangeFor('month', today), { from: '2026-11-10', to: '2026-12-10' });
  assert.deepEqual(rangeFor('quarter', today), { from: '2026-09-11', to: '2026-12-10' });
  assert.deepEqual(rangeFor('all', today), { from: '', to: '' });
});
