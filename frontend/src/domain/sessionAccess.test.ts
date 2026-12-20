import { test } from 'node:test';
import assert from 'node:assert/strict';
import { calendarSyncable, canCancelSession, canReview, isInProgress, pendingReviews, sessionAccess } from './sessionAccess.ts';

/** La tutoría de la captura: futura, de 2000 COP, aprendiz real sin pago, con Yony. */
const captured = { id: '7', paymentRequired: true };
const paid = { id: '8', paymentRequired: false };
const unmarked = { id: '9' };

test('captura: sin pago no hay calendario ni chat', () => {
  assert.deepEqual(sessionAccess(captured), { calendar: false, chat: false });
});

test('con el pago aprobado, o sin marca de pago, todo sigue abierto', () => {
  assert.deepEqual(sessionAccess(paid), { calendar: true, chat: true });
  assert.deepEqual(sessionAccess(unmarked), { calendar: true, chat: true });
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

test('en curso: solo entre la hora de inicio y la de fin, y si sigue programada', () => {
  const post = { startsAt: '2026-12-14T15:00:00Z', endsAt: '2026-12-14T16:00:00Z' };
  const at = (iso: string) => new Date(iso);
  assert.equal(isInProgress({ status: 'SCHEDULED', post }, at('2026-12-14T14:59:00Z')), false);
  assert.equal(isInProgress({ status: 'SCHEDULED', post }, at('2026-12-14T15:00:00Z')), true);
  assert.equal(isInProgress({ status: 'SCHEDULED', post }, at('2026-12-14T15:59:00Z')), true);
  assert.equal(isInProgress({ status: 'SCHEDULED', post }, at('2026-12-14T16:00:00Z')), false);
  assert.equal(isInProgress({ status: 'CANCELLED', post }, at('2026-12-14T15:30:00Z')), false);
});

test('reseñas: solo el aprendiz de una tutoría realizada, y no si quedó como ausente', () => {
  const base = { status: 'COMPLETED' as const, myRole: 'LEARNER' as const, myAttendance: null };
  assert.equal(canReview(base), true);
  assert.equal(canReview({ ...base, myAttendance: true }), true);
  assert.equal(canReview({ ...base, myAttendance: false }), false);
  assert.equal(canReview({ ...base, myRole: 'TUTOR' }), false);
  assert.equal(canReview({ ...base, status: 'SCHEDULED' }), false);
});

test('por calificar: recientes y sin reseña', () => {
  const now = new Date('2026-12-14T12:00:00Z');
  const s = (id: string, endsAt: string, extra = {}) =>
    ({ id, status: 'COMPLETED' as const, myRole: 'LEARNER' as const, myAttendance: null, myReview: null, post: { endsAt }, ...extra });
  const list = [
    s('ayer', '2026-12-13T12:00:00Z'),
    s('vieja', '2026-10-01T12:00:00Z'),
    s('ya', '2026-12-12T12:00:00Z', { myReview: { id: 'r', rating: 5, comment: '', status: 'VISIBLE', createdAt: '' } }),
    s('ausente', '2026-12-12T12:00:00Z', { myAttendance: false }),
  ];
  assert.deepEqual(pendingReviews(list, now).map((x) => x.id), ['ayer']);
});
