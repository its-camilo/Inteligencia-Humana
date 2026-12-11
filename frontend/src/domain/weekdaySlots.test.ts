import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mergeSlots, slotsForDays, slotsToPayload, validateSlotDraft } from './weekdaySlots.ts';
import type { AvailabilitySlot } from './types.ts';

const slot = (weekday: number | null, startTime: string, endTime: string): AvailabilitySlot =>
  ({ id: `${weekday}-${startTime}`, weekday, startTime, endTime });

test('se exige al menos un día marcado', () => {
  assert.match(validateSlotDraft({ days: [], from: '14:00', to: '16:00' }).days ?? '', /al menos un día/);
  assert.equal(validateSlotDraft({ days: [0], from: '14:00', to: '16:00' }).days, undefined);
});

test('la hora de fin debe ser posterior a la de inicio', () => {
  assert.ok(validateSlotDraft({ days: [1], from: '14:00', to: '14:00' }).time);
  assert.ok(validateSlotDraft({ days: [1], from: '16:00', to: '14:00' }).time);
  assert.equal(validateSlotDraft({ days: [1], from: '14:00', to: '15:00' }).time, undefined);
});

test('cada día marcado crea una franja, en orden de la semana y sin repetir', () => {
  const rows = slotsForDays([4, 0, 2, 0], '08:00', '10:00');
  assert.deepEqual(rows.map((r) => r.weekday), [0, 2, 4]);
  assert.ok(rows.every((r) => r.startTime === '08:00' && r.endTime === '10:00'));
});

test('agregar no duplica una franja que ya está en la lista', () => {
  const current = [slot(0, '14:00', '16:00')];
  const merged = mergeSlots(current, slotsForDays([0, 1], '14:00', '16:00'));
  assert.equal(merged.length, 2);
  assert.deepEqual(merged.map((x) => x.weekday), [0, 1]);
});

test('al guardar, las franjas con la misma hora van en una sola entrada con sus días', () => {
  const payload = slotsToPayload([
    slot(2, '14:00', '16:00'), slot(0, '14:00', '16:00'), slot(4, '14:00', '16:00'), slot(1, '08:00', '09:00'),
  ]);
  assert.deepEqual(payload, [
    { weekdays: [0, 2, 4], startTime: '14:00', endTime: '16:00' },
    { weekdays: [1], startTime: '08:00', endTime: '09:00' },
  ]);
});

test('las franjas de todos los días se envían con weekday null', () => {
  const payload = slotsToPayload([slot(null, '09:00', '10:00'), slot(3, '14:00', '15:00')]);
  assert.deepEqual(payload, [
    { weekday: null, startTime: '09:00', endTime: '10:00' },
    { weekdays: [3], startTime: '14:00', endTime: '15:00' },
  ]);
});

test('sin franjas se envía una lista vacía, sin error', () => {
  assert.deepEqual(slotsToPayload([]), []);
});
