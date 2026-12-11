import { test } from 'node:test';
import assert from 'node:assert/strict';
import { labelIndexes, linePoints, niceMax, rangeFor, yFor } from './chartMath.ts';

test('el techo del eje es un número redondo y mayor o igual al máximo', () => {
  assert.equal(niceMax(0), 1);
  assert.equal(niceMax(7), 10);
  assert.equal(niceMax(42), 50);
  assert.equal(niceMax(1200), 2000);
  assert.equal(niceMax(10), 10);
  for (const m of [3, 17, 88, 250, 9999]) assert.ok(niceMax(m) >= m);
});

test('un valor cero queda abajo y el máximo arriba', () => {
  assert.equal(yFor(0, 10, 100), 100);
  assert.equal(yFor(10, 10, 100), 0);
  assert.equal(yFor(5, 10, 100), 50);
  assert.equal(yFor(99, 10, 100), 0); // nunca sale del área del gráfico
});

test('la serie reparte los puntos de izquierda a derecha', () => {
  assert.equal(linePoints([0, 10], 10, 100, 50), '0.0,50.0 100.0,0.0');
  assert.equal(linePoints([], 10, 100, 50), '');
});

test('las etiquetas del eje incluyen la primera y la última, sin pasar del máximo', () => {
  assert.deepEqual(labelIndexes(3), [0, 1, 2]);
  const picks = labelIndexes(30, 6);
  assert.equal(picks[0], 0);
  assert.equal(picks[picks.length - 1], 29);
  assert.ok(picks.length <= 6);
  assert.deepEqual(labelIndexes(0), []);
});

test('los presets de fecha cuentan hacia atrás desde hoy', () => {
  const today = new Date(2026, 11, 10);
  assert.deepEqual(rangeFor('month', today), { from: '2026-11-10', to: '2026-12-10' });
  assert.deepEqual(rangeFor('quarter', today), { from: '2026-09-11', to: '2026-12-10' });
  assert.deepEqual(rangeFor('all', today), { from: '', to: '' });
});
