import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  absenceStarts, appealClosesAt, appealTextError, attendanceWindow, canAppeal, countsAsAbsence, standingFrom,
  standingNotice, type AttendanceRecord,
} from './attendance.ts';

const NOW = new Date('2026-12-14T15:00:00Z');
const daysAgo = (d: number) => new Date(NOW.getTime() - d * 86_400_000).toISOString();
const post = (startH: number, endH: number) => ({
  startsAt: new Date(NOW.getTime() + startH * 3_600_000).toISOString(),
  endsAt: new Date(NOW.getTime() + endH * 3_600_000).toISOString(),
});
const absent = (sessionId: string, days: number, attendeeId = 'me'): AttendanceRecord =>
  ({ sessionId, attendeeId, attended: false, sessionStartsAt: daysAgo(days) });

test('la ventana se abre al empezar y se cierra 48 h después del fin', () => {
  assert.equal(attendanceWindow(post(1, 2), undefined, NOW), 'before');
  assert.equal(attendanceWindow(post(-0.5, 0.5), undefined, NOW), 'open');
  assert.equal(attendanceWindow(post(-48, -47), undefined, NOW), 'open');
  assert.equal(attendanceWindow(post(-50, -49), undefined, NOW), 'closed');
});

test('si el servidor manda el cierre, se usa ese', () => {
  assert.equal(attendanceWindow(post(-3, -2), daysAgo(0.01), NOW), 'closed');
});

test('una inasistencia no cuenta si otra persona dijo que sí asistió', () => {
  const records = [absent('s1', 1), { ...absent('s1', 1), attended: true }, absent('s2', 2)];
  assert.deepEqual(absenceStarts(records, 'me', new Date(0)), [daysAgo(2)]);
});

test('dos reportes de la misma tutoría cuentan como una inasistencia', () => {
  assert.equal(absenceStarts([absent('s1', 1), absent('s1', 1)], 'me', new Date(0)).length, 1);
});

test('tres inasistencias en 30 días bloquean hasta que la más antigua cumple 30 días', () => {
  const s = standingFrom([absent('a', 1), absent('b', 2), absent('c', 3), absent('old', 40)], 'me', NOW);
  assert.equal(s.absences, 3);
  assert.equal(s.blockedUntil, new Date(Date.parse(daysAgo(3)) + 30 * 86_400_000).toISOString());
});

test('dos inasistencias no bloquean, pero se avisa', () => {
  const s = standingFrom([absent('a', 1), absent('b', 2), absent('x', 1, 'otra')], 'me', NOW);
  assert.equal(s.blockedUntil, null);
  assert.equal(standingNotice(s, (x) => x)?.tone, 'info');
  assert.equal(standingNotice(standingFrom([], 'me', NOW), (x) => x), null);
});

// --- Issue #93, punto 2: apelación de una marca «no asistió» ---

test('una marca en revisión o retirada no cuenta como ausencia; mantenida sí', () => {
  const pending = { ...absent('p', 1), appealStatus: 'PENDING' as const };
  const revoked = { ...absent('r', 1), appealStatus: 'REVOKED' as const };
  const upheld = { ...absent('u', 1), appealStatus: 'UPHELD' as const };
  assert.equal(absenceStarts([pending], 'me', new Date(0)).length, 0);
  assert.equal(absenceStarts([revoked], 'me', new Date(0)).length, 0);
  assert.equal(absenceStarts([upheld], 'me', new Date(0)).length, 1);
  assert.equal(countsAsAbsence({ appealStatus: null }), true);
});

test('con una apelación pendiente, las tres inasistencias bajan a dos y no hay bloqueo', () => {
  const records = [absent('a', 1), absent('b', 2), { ...absent('c', 3), appealStatus: 'PENDING' as const }];
  const s = standingFrom(records, 'me', NOW);
  assert.equal(s.absences, 2);
  assert.equal(s.blockedUntil, null);
});

test('con la apelación mantenida cuentan las tres y hay bloqueo', () => {
  const records = [absent('a', 1), absent('b', 2), { ...absent('c', 3), appealStatus: 'UPHELD' as const }];
  const s = standingFrom(records, 'me', NOW);
  assert.equal(s.absences, 3);
  assert.notEqual(s.blockedUntil, null);
});

test('con la apelación retirada no cuentan y no hay bloqueo', () => {
  const records = [absent('a', 1), absent('b', 2), { ...absent('c', 3), appealStatus: 'REVOKED' as const }];
  assert.equal(standingFrom(records, 'me', NOW).absences, 2);
  assert.equal(standingFrom(records, 'me', NOW).blockedUntil, null);
});

test('otra persona que sí la vio anula la marca, apelada o no', () => {
  const records = [{ ...absent('s1', 1), appealStatus: 'UPHELD' as const }, { ...absent('s1', 1), attended: true }];
  assert.deepEqual(absenceStarts(records, 'me', new Date(0)), []);
});

test('la apelación es posible una vez, dentro de 7 días desde la marca', () => {
  const markedAt = daysAgo(6);
  assert.equal(canAppeal({ attended: false, markedAt }, NOW), true);
  assert.equal(canAppeal({ attended: false, markedAt: daysAgo(8) }, NOW), false);
  assert.equal(canAppeal({ attended: false, markedAt, appealStatus: 'PENDING' }, NOW), false);
  assert.equal(canAppeal({ attended: false, markedAt, appealStatus: 'UPHELD' }, NOW), false);
  assert.equal(canAppeal({ attended: true, markedAt }, NOW), false);
  assert.equal(appealClosesAt(markedAt), new Date(Date.parse(markedAt) + 7 * 86_400_000).toISOString());
});

test('el texto de la apelación va de 10 a 300 caracteres sin contar espacios de los extremos', () => {
  assert.notEqual(appealTextError('corto'), null);
  assert.notEqual(appealTextError('         corto       '), null);
  assert.equal(appealTextError('    Sí estuve en la clase    '), null);
  assert.notEqual(appealTextError('x'.repeat(301)), null);
  assert.equal(appealTextError('x'.repeat(300)), null);
});
