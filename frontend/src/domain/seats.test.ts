import { test } from 'node:test';
import assert from 'node:assert/strict';
import { canGiveUpSeat, giveUpSeatCopy } from './seats.ts';
import type { PostView } from './types.ts';

const now = new Date('2026-12-10T13:00:00-05:00');
const offer = (startsAt = '2026-12-14T10:00:00-05:00') => ({ type: 'OFFER' as const, startsAt }) as Pick<PostView, 'type' | 'startsAt'>;

test('se puede entregar un cupo aceptado o apartado de una oferta futura', () => {
  assert.equal(canGiveUpSeat(offer(), 'ACCEPTED', now), true);
  assert.equal(canGiveUpSeat(offer(), 'AWAITING_PAYMENT', now), true);
});

test('una postulación pendiente, rechazada, retirada o vencida no tiene cupo que entregar', () => {
  for (const status of ['PENDING', 'REJECTED', 'WITHDRAWN', 'RELEASED'] as const) {
    assert.equal(canGiveUpSeat(offer(), status, now), false, status);
  }
});

test('no se entrega un cupo de una clase que ya empezó, ni de una solicitud', () => {
  assert.equal(canGiveUpSeat(offer('2026-12-10T12:00:00-05:00'), 'ACCEPTED', now), false);
  assert.equal(canGiveUpSeat({ type: 'REQUEST', startsAt: '2026-12-14T10:00:00-05:00' }, 'ACCEPTED', now), false);
});

test('el texto de la reserva apartada habla de liberar, sin prometer dinero', () => {
  const copy = giveUpSeatCopy('AWAITING_PAYMENT');
  assert.match(copy.action, /Liberar/);
  assert.match(copy.explain, /no tendrás que pagar/);
});

test('entregar un cupo pagado dice que la administración revisa la devolución, no que es automática', () => {
  const copy = giveUpSeatCopy('ACCEPTED');
  assert.equal(copy.confirm, 'Sí, entregar mi cupo');
  assert.match(copy.explain, /la administración revisará la devolución/);
  assert.doesNotMatch(copy.explain, /te devolvemos|te devolveremos|se devuelve automáticamente|reembolso completo/i);
});
