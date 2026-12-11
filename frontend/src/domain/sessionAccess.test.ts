import { test } from 'node:test';
import assert from 'node:assert/strict';
import { calendarSyncable, canCancelSession, sessionAccess } from './sessionAccess.ts';

/** La tutoría de la captura: futura, de 2000 COP, aprendiz real sin pago, con Yony. */
const captured = { id: '7', paymentRequired: true };
const paid = { id: '8', paymentRequired: false };
const unmarked = { id: '9' };

test('captura: sin pago no hay calendario, chat ni reprogramación', () => {
  assert.deepEqual(sessionAccess(captured), { calendar: false, chat: false, reschedule: false });
});

test('con el pago aprobado, o sin marca de pago, todo sigue abierto', () => {
  assert.deepEqual(sessionAccess(paid), { calendar: true, chat: true, reschedule: true });
  assert.deepEqual(sessionAccess(unmarked), { calendar: true, chat: true, reschedule: true });
});

test('la sincronización automática con el calendario no incluye tutorías sin pago', () => {
  assert.deepEqual(calendarSyncable([captured, paid, unmarked]).map((s) => s.id), ['8', '9']);
});

const NOW = Date.parse('2026-12-09T09:00:00-05:00');
const later = '2026-12-10T15:00:00-05:00';
const earlier = '2026-12-08T15:00:00-05:00';
const cancelSession = (over: { myRole?: 'TUTOR' | 'LEARNER'; capacity?: number; startsAt?: string; status?: 'SCHEDULED' | 'COMPLETED' | 'CANCELLED'; authorId?: string } = {}) => ({
  status: over.status ?? 'SCHEDULED',
  myRole: over.myRole ?? 'LEARNER',
  post: {
    capacity: over.capacity ?? 3, startsAt: over.startsAt ?? later, authorId: over.authorId ?? 'tutor-1',
  },
}) as Parameters<typeof canCancelSession>[0];

test('en una clase grupal el aprendiz no cancela la clase entera; el tutor sí', () => {
  assert.equal(canCancelSession(cancelSession({ myRole: 'LEARNER' }), 'ana', NOW), false);
  assert.equal(canCancelSession(cancelSession({ myRole: 'TUTOR' }), 'tutor-1', NOW), true);
});

test('quien publicó una solicitud de una sola persona puede cancelarla', () => {
  assert.equal(canCancelSession(cancelSession({ capacity: 1, myRole: 'LEARNER', authorId: 'ana' }), 'ana', NOW), true);
});

test('nadie cancela una tutoría que ya empezó o ya terminó', () => {
  assert.equal(canCancelSession(cancelSession({ myRole: 'TUTOR', startsAt: earlier }), 'tutor-1', NOW), false);
  assert.equal(canCancelSession(cancelSession({ myRole: 'TUTOR', status: 'COMPLETED' }), 'tutor-1', NOW), false);
  assert.equal(canCancelSession(cancelSession({ myRole: 'TUTOR', status: 'CANCELLED' }), 'tutor-1', NOW), false);
});

test('nadie cancela dentro de los 15 minutos previos al inicio', () => {
  const insideWindow = '2026-12-09T09:12:00-05:00';
  assert.equal(canCancelSession(cancelSession({ myRole: 'TUTOR', startsAt: insideWindow }), 'tutor-1', NOW), false);
});
