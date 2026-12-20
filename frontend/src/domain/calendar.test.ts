import { test } from 'node:test';
import assert from 'node:assert/strict';
import { calendarOrphans, canUseCalendar, planAgendaSync, planCalendarSync, syncSummary } from './calendar.ts';
import { calendarSyncable } from './sessionAccess.ts';
import type { SessionView } from './types.ts';

const NOW = Date.parse('2026-12-10T12:00:00-05:00');
const FUTURE = '2026-12-14T14:00:00-05:00';
const PAST = '2026-12-01T14:00:00-05:00';

const session = (id: string, status: SessionView['status'], startsAt: string, paymentRequired = false): SessionView =>
  ({ id, status, post: { title: `Tutoría ${id}`, startsAt, endsAt: startsAt }, paymentRequired } as unknown as SessionView);

const noStart = () => null;

test('una tutoría programada y futura que no está en el calendario se agrega', () => {
  const plan = planCalendarSync([session('1', 'SCHEDULED', FUTURE)], () => false, noStart, NOW);
  assert.deepEqual(plan.create.map((x) => x.id), ['1']);
  assert.deepEqual(plan.update, []);
  assert.deepEqual(plan.remove, []);
});

test('una tutoría ya sincronizada no se vuelve a agregar: sincronizar dos veces no repite trabajo', () => {
  const synced = new Set(['1']);
  const plan = planCalendarSync([session('1', 'SCHEDULED', FUTURE)], (id) => synced.has(id), () => FUTURE, NOW);
  assert.deepEqual(plan, { create: [], update: [], remove: [] });
});

test('una tutoría reprogramada se actualiza en el calendario', () => {
  const moved = '2026-12-15T14:00:00-05:00';
  const plan = planCalendarSync([session('1', 'SCHEDULED', moved)], () => true, () => FUTURE, NOW);
  assert.deepEqual(plan.update.map((x) => x.id), ['1']);
  assert.deepEqual(plan.create, []);
});

test('una tutoría cancelada que sí está en el calendario se quita', () => {
  const plan = planCalendarSync([session('2', 'CANCELLED', FUTURE)], () => true, noStart, NOW);
  assert.deepEqual(plan.remove.map((x) => x.id), ['2']);
  assert.deepEqual(plan.create, []);
});

test('una tutoría cancelada que nunca se sincronizó no hace nada', () => {
  const plan = planCalendarSync([session('2', 'CANCELLED', FUTURE)], () => false, noStart, NOW);
  assert.deepEqual(plan, { create: [], update: [], remove: [] });
});

test('una tutoría ya pasada no se agrega al calendario', () => {
  const plan = planCalendarSync([session('3', 'SCHEDULED', PAST)], () => false, noStart, NOW);
  assert.deepEqual(plan.create, []);
});

test('una tutoría con pago pendiente del aprendiz no entra a la sincronización', () => {
  const sessions = [session('4', 'SCHEDULED', FUTURE, true), session('5', 'SCHEDULED', FUTURE)];
  const plan = planCalendarSync(calendarSyncable(sessions), () => false, noStart, NOW);
  assert.deepEqual(plan.create.map((x) => x.id), ['5']);
});

test('una tutoría gratuita agendada (sin pago pendiente) sí entra a la sincronización', () => {
  const free = session('6', 'SCHEDULED', FUTURE, false);
  const plan = planCalendarSync(calendarSyncable([free]), () => false, noStart, NOW);
  assert.deepEqual(plan.create.map((x) => x.id), ['6']);
});

// --- Huérfanos: sincronizadas que ya no están en la agenda (entregó cupo o pidió devolución) ---

const ALL_SYNCED = () => true;
const syncedAt = (x: string) => () => x;

test('una tutoría sincronizada que ya no está en la agenda es huérfana y se quita', () => {
  const plan = planAgendaSync([session('1', 'SCHEDULED', FUTURE)], ALL_SYNCED, syncedAt(FUTURE), ['1', 'entregada'], NOW);
  assert.deepEqual(plan.orphans, ['entregada']);
  assert.deepEqual(plan.create, []);
  assert.deepEqual(plan.remove, []);
});

test('una tutoría pasada o completada que sigue en la agenda NO se quita', () => {
  const past = session('pasada', 'COMPLETED', PAST);
  const plan = planAgendaSync([past], ALL_SYNCED, syncedAt(PAST), ['pasada'], NOW);
  assert.deepEqual(plan.orphans, []);
});

test('una tutoría cancelada que sigue en la agenda se quita por cancelada, no por huérfana', () => {
  const plan = planAgendaSync([session('2', 'CANCELLED', FUTURE)], ALL_SYNCED, syncedAt(FUTURE), ['2'], NOW);
  assert.deepEqual(plan.remove.map((x) => x.id), ['2']);
  assert.deepEqual(plan.orphans, []);
});

test('una tutoría con pago pendiente que sigue en la agenda no es huérfana, aunque no se sincronice', () => {
  const pending = session('4', 'SCHEDULED', FUTURE, true);
  const plan = planAgendaSync([pending], ALL_SYNCED, syncedAt(FUTURE), ['4'], NOW);
  assert.deepEqual(plan.orphans, []);
  assert.deepEqual(plan.remove, []);
});

test('sin agenda, todo lo sincronizado es huérfano (p. ej. la única tutoría se entregó)', () => {
  assert.deepEqual(calendarOrphans([], ['a', 'b']), ['a', 'b']);
  assert.deepEqual(calendarOrphans([{ id: 'a' }], ['a']), []);
});

test('sin permiso o sin marcas no hay huérfanos', () => {
  assert.deepEqual(planAgendaSync([], () => false, () => null, [], NOW).orphans, []);
});

test('el calendario no se usa en cuentas de demostración ni si está apagado', () => {
  assert.equal(canUseCalendar(true, { institutionalEmail: 'ana@unal.edu.co' }), true);
  assert.equal(canUseCalendar(true, { institutionalEmail: 'demo.tutor@unal.edu.co' }), false);
  assert.equal(canUseCalendar(false, { institutionalEmail: 'ana@unal.edu.co' }), false);
});

test('el resumen cuenta los huérfanos aparte y en singular o plural', () => {
  const none = { created: 0, updated: 0, removed: 0, orphaned: 0, errors: 0 };
  assert.equal(syncSummary(none, false), null);
  assert.equal(syncSummary({ ...none, orphaned: 1 }, false),
    '1 tutoría quitada de Google Calendar porque ya no están en tu agenda.');
  assert.equal(syncSummary({ ...none, orphaned: 2, removed: 1 }, false),
    '1 cancelada quitada de Google Calendar; 2 tutorías quitadas de Google Calendar porque ya no están en tu agenda.');
});

test('el resumen de una resincronización pedida dice cuando ya estaba al día, pero no si hubo errores', () => {
  const none = { created: 0, updated: 0, removed: 0, orphaned: 0, errors: 0 };
  assert.equal(syncSummary(none, true), 'Tus tutorías ya están al día en Google Calendar.');
  assert.equal(syncSummary({ ...none, errors: 1 }, true), null);
});
