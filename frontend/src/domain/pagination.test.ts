import { test } from 'node:test';
import assert from 'node:assert/strict';
import { MAX_PAGE_SIZE, pageCount, pageOf, parsePage } from './pagination.ts';

test('parsePage: solo enteros positivos; lo demás es la primera página', () => {
  assert.equal(parsePage('3'), 3);
  assert.equal(parsePage('1'), 1);
  for (const raw of [null, undefined, '', '0', '-2', '2.5', 'dos', '3x']) {
    assert.equal(parsePage(raw), 1, String(raw));
  }
});

test('pageCount: al menos una página, aunque no haya filas', () => {
  assert.equal(pageCount(0, 12), 1);
  assert.equal(pageCount(12, 12), 1);
  assert.equal(pageCount(13, 12), 2);
  assert.equal(pageCount(25, 12), 3);
});

test('pageOf: recorta la página pedida y conserva el total', () => {
  const rows = Array.from({ length: 5 }, (_, i) => i + 1);
  assert.deepEqual(pageOf(rows, 2, 2), { count: 5, page: 2, pageSize: 2, results: [3, 4] });
  assert.deepEqual(pageOf(rows, 3, 2).results, [5]);
  assert.deepEqual(pageOf(rows, 9, 2), { count: 5, page: 9, pageSize: 2, results: [] });
});

test('pageOf: el tamaño de página tiene mínimo 1 y máximo 50, como el backend', () => {
  const rows = Array.from({ length: 80 }, (_, i) => i);
  assert.equal(pageOf(rows, 1, 0).pageSize, 1);
  assert.equal(pageOf(rows, 1, 1000).pageSize, MAX_PAGE_SIZE);
  assert.equal(pageOf(rows, 1, 1000).results.length, MAX_PAGE_SIZE);
});
