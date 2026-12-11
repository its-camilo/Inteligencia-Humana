import { test } from 'node:test';
import assert from 'node:assert/strict';
import { summarizeRatings } from './reputation.ts';

test('sin reseñas visibles no hay promedio ni conteo', () => {
  assert.deepEqual(summarizeRatings([]), { ratingAvg: null, ratingCount: 0 });
});

test('una reseña oculta no cuenta en el promedio ni en el conteo', () => {
  const rows = [{ rating: 5, status: 'VISIBLE' as const }, { rating: 1, status: 'HIDDEN' as const }];
  assert.deepEqual(summarizeRatings(rows), { ratingAvg: 5, ratingCount: 1 });
});

test('al restaurarla vuelve a contar', () => {
  const restored = [{ rating: 5, status: 'VISIBLE' as const }, { rating: 1, status: 'VISIBLE' as const }];
  assert.deepEqual(summarizeRatings(restored), { ratingAvg: 3, ratingCount: 2 });
});

test('el promedio redondea a un decimal', () => {
  const rows = [4, 4, 5].map((rating) => ({ rating, status: 'VISIBLE' as const }));
  assert.deepEqual(summarizeRatings(rows), { ratingAvg: 4.3, ratingCount: 3 });
});
