import { test } from 'node:test';
import assert from 'node:assert/strict';
import { planCalendarSync } from './calendar.ts';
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
