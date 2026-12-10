import { test } from 'node:test';
import assert from 'node:assert/strict';
import { calendarSyncable, sessionAccess } from './sessionAccess.ts';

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
