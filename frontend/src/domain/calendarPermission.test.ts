/**
 * Cuándo se abre la ventana de permiso de Google: solo si falta, hay algo que sincronizar y no fue rechazada.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { shouldAskPermission } from './calendar.ts';

test('sin pendientes no se pide permiso', () => {
  assert.equal(shouldAskPermission({ pending: 0, hasAccess: false, refused: false }), false);
});

test('con permiso vigente no se pide otra vez', () => {
  assert.equal(shouldAskPermission({ pending: 3, hasAccess: true, refused: false }), false);
});

test('con pendientes y sin permiso se pide', () => {
  assert.equal(shouldAskPermission({ pending: 1, hasAccess: false, refused: false }), true);
});

test('si Google rechazó o se cerró la ventana, no se vuelve a pedir sola (sin bucle)', () => {
  assert.equal(shouldAskPermission({ pending: 2, hasAccess: false, refused: true }), false);
});
