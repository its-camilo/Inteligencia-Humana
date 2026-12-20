import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  applyWindowOpen, cancelWindowOpen, isOnBoard, telephoneHref, validateAccountDetails, validatePostDraft, type PostDraft,
} from './rules.ts';
import type { Post } from './types.ts';

// Lunes 14 de diciembre de 2026, 10:00. La sesión de prueba es el día siguiente, así que es futura.
const NOW = new Date(2026, 11, 14, 10, 0);

const base = (over: Partial<PostDraft> = {}): PostDraft => ({
  type: 'OFFER', subjectId: 's1', title: 'Integrales por partes', description: '', modality: 'VIRTUAL',
  price: 20000, capacity: 4, date: '2026-12-15', startTime: '14:00', endTime: '16:00', ...over,
});

test('el precio mínimo pagado es 15000 y el máximo 500000 pesos', () => {
  assert.equal(validatePostDraft(base({ price: 15000 }), NOW).price, undefined);
  assert.equal(validatePostDraft(base({ price: 500000 }), NOW).price, undefined);
  assert.match(validatePostDraft(base({ price: 14999 }), NOW).price ?? '', /mínimo de una tutoría paga es \$15\.000/);
  assert.match(validatePostDraft(base({ price: 1500 }), NOW).price ?? '', /gratuita/i);
  assert.match(validatePostDraft(base({ price: 500001 }), NOW).price ?? '', /máximo es \$500.000/);
});

test('gratis (precio 0) se puede publicar', () => {
  assert.equal(validatePostDraft(base({ price: 0 }), NOW).price, undefined);
});

test('el precio debe ser entero en pesos', () => {
  assert.ok(validatePostDraft(base({ price: 2000.5 }), NOW).price);
  assert.ok(validatePostDraft(base({ price: Number.NaN }), NOW).price);
});

test('una oferta admite de 1 a 40 cupos', () => {
  assert.equal(validatePostDraft(base({ capacity: 1 }), NOW).capacity, undefined);
  assert.equal(validatePostDraft(base({ capacity: 40 }), NOW).capacity, undefined);
  assert.match(validatePostDraft(base({ capacity: 0 }), NOW).capacity ?? '', /de 1 a 40/);
  assert.match(validatePostDraft(base({ capacity: 41 }), NOW).capacity ?? '', /de 1 a 40/);
});

test('una solicitud siempre es para una persona', () => {
  assert.equal(validatePostDraft(base({ type: 'REQUEST', capacity: 1 }), NOW).capacity, undefined);
  assert.ok(validatePostDraft(base({ type: 'REQUEST', capacity: 2 }), NOW).capacity);
});

test('un precio fuera de rango no afecta a los demás campos válidos', () => {
  const errors = validatePostDraft(base({ price: 900 }), NOW);
  assert.deepEqual(Object.keys(errors), ['price']);
});

test('no se aceptan postulaciones con menos de 30 minutos para el inicio', () => {
  const post = { startsAt: new Date(NOW.getTime() + 20 * 60_000).toISOString() } as Pick<Post, 'startsAt'>;
  assert.equal(applyWindowOpen(post, NOW).ok, false);
  const ok = { startsAt: new Date(NOW.getTime() + 45 * 60_000).toISOString() } as Pick<Post, 'startsAt'>;
  assert.equal(applyWindowOpen(ok, NOW).ok, true);
});

test('no se puede cancelar ni entregar cupo con menos de 15 minutos para el inicio', () => {
  const closed = { startsAt: new Date(NOW.getTime() + 10 * 60_000).toISOString() } as Pick<Post, 'startsAt'>;
  assert.equal(cancelWindowOpen(closed, NOW).ok, false);
  const open = { startsAt: new Date(NOW.getTime() + 20 * 60_000).toISOString() } as Pick<Post, 'startsAt'>;
  assert.equal(cancelWindowOpen(open, NOW).ok, true);
});

test('las ofertas de un tutor rechazado salen de la cartelera; sus solicitudes no', () => {
  assert.equal(isOnBoard({ type: 'OFFER' }, 'REJECTED'), false);
  assert.equal(isOnBoard({ type: 'OFFER' }, 'APPROVED'), true);
  assert.equal(isOnBoard({ type: 'OFFER' }, 'PENDING'), true);
  assert.equal(isOnBoard({ type: 'REQUEST' }, 'REJECTED'), true);
});

const details = (over: Partial<{ program: string; semester: number | null; phone: string }> = {}) => ({
  program: 'Ingeniería de Sistemas', semester: 5, phone: '300 123 4567', ...over,
});

test('el teléfono es obligatorio al guardar el perfil: vacío o solo espacios no pasan', () => {
  for (const phone of ['', '   ']) {
    const err = validateAccountDetails(details({ phone })).phone;
    assert.match(err ?? '', /Escribe tu teléfono/);
  }
});

test('el teléfono debe tener formato válido: 7 a 20 caracteres de dígitos, espacios, guiones o paréntesis', () => {
  for (const phone of ['hola', '12', '3001234567abc']) {
    assert.match(validateAccountDetails(details({ phone })).phone ?? '', /teléfono válido/);
  }
  for (const phone of ['3001234567', '+57 (300) 123-4567', ' 300 123 4567 ']) {
    assert.equal(validateAccountDetails(details({ phone })).phone, undefined, phone);
  }
});

test('un teléfono inválido o vacío no quita los errores de programa y semestre, ni al revés', () => {
  const errors = validateAccountDetails({ program: 'x'.repeat(121), semester: 25, phone: '' });
  assert.ok(errors.program && errors.semester && errors.phone);
  assert.deepEqual(validateAccountDetails(details()), {});
});

test('telephoneHref arma el enlace tel: sin espacios ni guiones, y vacío si no hay teléfono', () => {
  assert.equal(telephoneHref('300 123 4567'), 'tel:3001234567');
  assert.equal(telephoneHref('+57 (300) 123-4567'), 'tel:+573001234567');
  assert.equal(telephoneHref(''), '');
});
