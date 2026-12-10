/** Texto de reputación y calificaciones. Corre con `npm test`. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ratingLine, reputationLine, starsText } from './format.ts';

test('sin reseñas no se muestra 0 ni estrellas', () => {
  assert.equal(ratingLine(null, 0), 'Sin reseñas todavía');
  assert.equal(ratingLine(undefined, undefined), 'Sin reseñas todavía');
});

test('el promedio sale con un decimal y la cantidad en singular o plural', () => {
  assert.equal(ratingLine(5, 1), '5.0 de 5 (1 reseña)');
  assert.equal(ratingLine(4.5, 3), '4.5 de 5 (3 reseñas)');
});

test('estrellas redondeadas al entero más cercano', () => {
  assert.equal(starsText(5), '★★★★★');
  assert.equal(starsText(1), '★☆☆☆☆');
  assert.equal(starsText(3.6), '★★★★☆');
});

test('la línea de reputación junta tutorías realizadas y calificación', () => {
  assert.equal(reputationLine({ completedTutorings: 1, ratingAvg: null, ratingCount: 0 }),
    '1 tutoría realizada · Sin reseñas todavía');
  assert.equal(reputationLine({ completedTutorings: 12, ratingAvg: 4.2, ratingCount: 5 }),
    '12 tutorías realizadas · 4.2 de 5 (5 reseñas)');
});
