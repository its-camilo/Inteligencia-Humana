import { test } from 'node:test';
import assert from 'node:assert/strict';
import { canGiveUpSeat, giveUpCalendarNote, giveUpSeatCopy } from './seats.ts';
import type { PostView } from './types.ts';

const now = new Date('2026-12-10T13:00:00-05:00');
const offer = (startsAt = '2026-12-14T10:00:00-05:00') => ({ type: 'OFFER' as const, startsAt }) as Pick<PostView, 'type' | 'startsAt'>;

test('se puede entregar un cupo confirmado de una oferta futura', () => {
  assert.equal(canGiveUpSeat(offer(), 'ACCEPTED', now), true);
});

test('una postulación pendiente, rechazada, retirada o liberada no tiene cupo que entregar', () => {
  for (const status of ['PENDING', 'REJECTED', 'WITHDRAWN', 'RELEASED'] as const) {
    assert.equal(canGiveUpSeat(offer(), status, now), false, status);
  }
});

test('no se entrega un cupo de una clase que ya empezó, ni de una solicitud', () => {
  assert.equal(canGiveUpSeat(offer('2026-12-10T12:00:00-05:00'), 'ACCEPTED', now), false);
  assert.equal(canGiveUpSeat({ type: 'REQUEST', startsAt: '2026-12-14T10:00:00-05:00' }, 'ACCEPTED', now), false);
});

test('no se entrega cupo dentro de los 15 minutos previos al inicio', () => {
  const soon = new Date('2026-12-10T13:08:00-05:00');
  assert.equal(canGiveUpSeat(offer('2026-12-10T13:15:00-05:00'), 'ACCEPTED', soon), false);
});

test('entregar un cupo dice que la administración revisa la devolución, no que es automática', () => {
  const copy = giveUpSeatCopy();
  assert.equal(copy.confirm, 'Sí, entregar mi cupo');
  assert.match(copy.explain, /la administración revisará la devolución/);
  assert.doesNotMatch(copy.explain, /te devolvemos|te devolveremos|se devuelve automáticamente|reembolso completo/i);
});

test('la confirmación dice que el evento se quita de Google Calendar, o que se quitará al reconectar', () => {
  assert.equal(giveUpCalendarNote({ inCalendar: true, hasAccess: true }), 'También se quitará de tu Google Calendar.');
  assert.equal(giveUpCalendarNote({ inCalendar: true, hasAccess: false }), 'Se quitará de tu Google Calendar al reconectarlo.');
});

test('si la tutoría no está en Google Calendar la confirmación no dice nada de calendario', () => {
  assert.equal(giveUpCalendarNote({ inCalendar: false, hasAccess: true }), null);
  assert.equal(giveUpCalendarNote({ inCalendar: false, hasAccess: false }), null);
});
