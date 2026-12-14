import { test } from 'node:test';
import assert from 'node:assert/strict';
import { refundActions } from './refunds.ts';

test('un reembolso pendiente o en curso se puede marcar como devuelto a mano', () => {
  assert.deepEqual(refundActions('PENDING'), { canMarkByHand: true });
  assert.deepEqual(refundActions('PROCESSING'), { canMarkByHand: true });
});

test('un reembolso ya devuelto no ofrece ninguna acción: REFUNDED es terminal', () => {
  assert.deepEqual(refundActions('REFUNDED'), { canMarkByHand: false });
});

test('un estado desconocido o sin reembolso no ofrece acciones', () => {
  assert.deepEqual(refundActions('NONE'), { canMarkByHand: false });
  assert.deepEqual(refundActions(''), { canMarkByHand: false });
});
