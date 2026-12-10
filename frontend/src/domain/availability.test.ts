import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fitsAvailability } from './rules.ts';
import type { AvailabilitySlot } from './types.ts';

// 2026-12-14 es lunes; 2026-12-15 martes. Fechas locales, sin depender de la zona del equipo.
const at = (day: number, h: number, m = 0) => new Date(2026, 11, day, h, m);
const slot = (weekday: number | null, startTime: string, endTime: string): AvailabilitySlot =>
  ({ id: `${weekday}-${startTime}`, weekday, startTime, endTime });

test('una franja de lunes cubre una tutoría de lunes dentro de sus horas', () => {
  assert.equal(fitsAvailability([slot(0, '14:00', '16:00')], at(14, 14), at(14, 15)), true);
  assert.equal(fitsAvailability([slot(0, '14:00', '16:00')], at(14, 14), at(14, 16)), true);
});

test('no cubre el mismo horario en otro día de la semana', () => {
  assert.equal(fitsAvailability([slot(0, '14:00', '16:00')], at(15, 14), at(15, 15)), false);
});

test('una franja de todos los días sirve cualquier día', () => {
  const all = [slot(null, '08:00', '12:00')];
  assert.equal(fitsAvailability(all, at(14, 9), at(14, 10)), true);
  assert.equal(fitsAvailability(all, at(16, 9), at(16, 10)), true);
});

test('la tutoría no puede pasarse del fin de la franja ni cruzar medianoche', () => {
  assert.equal(fitsAvailability([slot(0, '14:00', '16:00')], at(14, 15), at(14, 17)), false);
  assert.equal(fitsAvailability([slot(null, '22:00', '23:59')], at(14, 23), at(15, 0, 30)), false);
});
