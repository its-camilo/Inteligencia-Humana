/** Issue #93, punto 6: reglas de edición de una publicación (espejo de backend/tutoring/services.py). */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { changedLocked, editBlock, lockExplanation, lockedFields } from './postEdit.ts';

const NOW = new Date('2026-12-14T15:00:00Z');
const at = (min: number) => new Date(NOW.getTime() + min * 60_000).toISOString();

test('sin inscritos ni pagos no hay nada bloqueado', () => {
  assert.deepEqual(lockedFields({ type: 'OFFER' }, false), []);
  assert.deepEqual(lockedFields({ type: 'REQUEST' }, false), []);
});

test('con inscritos, una oferta bloquea precio, horario y cupo', () => {
  assert.deepEqual(lockedFields({ type: 'OFFER' }, true), ['price', 'startsAt', 'endsAt', 'capacity']);
});

test('con inscritos, una solicitud bloquea precio y horario (el cupo es siempre uno)', () => {
  assert.deepEqual(lockedFields({ type: 'REQUEST' }, true), ['price', 'startsAt', 'endsAt']);
});

test('solo cuentan como cambio los campos bloqueados que realmente cambian', () => {
  const current = { price: 20000, startsAt: 'a', endsAt: 'b', capacity: 3 };
  const locked = lockedFields({ type: 'OFFER' }, true);
  assert.deepEqual(changedLocked(current, { price: 20000, capacity: 3 }, locked), []);
  assert.deepEqual(changedLocked(current, { price: 25000, capacity: 3 }, locked), ['price']);
  assert.deepEqual(changedLocked(current, { title: 'solo título' }, locked), []);
});

test('la explicación nombra cada campo bloqueado y dice qué sí se puede cambiar', () => {
  const text = lockExplanation(['price', 'capacity']);
  assert.match(text, /no se puede cambiar el precio y el cupo/);
  assert.match(text, /Sí puedes cambiar el título, la descripción, el lugar y la materia/);
  assert.match(lockExplanation(['startsAt']), /la fecha y hora de inicio/);
});

test('se puede editar abierta o agendada, y no a menos de 15 minutos del inicio', () => {
  assert.equal(editBlock({ status: 'OPEN', startsAt: at(120) }, NOW), null);
  assert.equal(editBlock({ status: 'FULL', startsAt: at(120) }, NOW), null);
  assert.match(editBlock({ status: 'CANCELLED', startsAt: at(120) }, NOW) ?? '', /ya no se puede editar/);
  assert.match(editBlock({ status: 'OPEN', startsAt: at(10) }, NOW) ?? '', /15 minutos/);
  assert.match(editBlock({ status: 'OPEN', startsAt: at(-5) }, NOW) ?? '', /ya empezó/);
});
