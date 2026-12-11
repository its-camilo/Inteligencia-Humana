/**
 * Marca de ingreso con Google: solo la cuenta que entró con Google activa la sincronización de calendario.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { forgetGoogleSignIn, GOOGLE_SIGN_IN_KEY, isGoogleSignIn, markGoogleSignIn, type SignInStorage } from './calendarSignIn.ts';

function memoryStorage(): SignInStorage & { data: Map<string, string> } {
  const data = new Map<string, string>();
  return {
    data,
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => { data.set(k, v); },
    removeItem: (k) => { data.delete(k); },
  };
}

test('una cuenta que entró con Google queda marcada', () => {
  const s = memoryStorage();
  markGoogleSignIn('acc-1', s);
  assert.equal(isGoogleSignIn('acc-1', s), true);
});

test('otra cuenta en el mismo navegador no hereda la marca', () => {
  const s = memoryStorage();
  markGoogleSignIn('acc-1', s);
  assert.equal(isGoogleSignIn('acc-2', s), false);
});

test('un ingreso por otro medio (correo de desarrollo, administración) quita la marca', () => {
  const s = memoryStorage();
  markGoogleSignIn('acc-1', s);
  markGoogleSignIn(null, s);
  assert.equal(isGoogleSignIn('acc-1', s), false);
});

test('al cerrar sesión se quita la marca y la preferencia antigua de esa cuenta', () => {
  const s = memoryStorage();
  markGoogleSignIn('acc-1', s);
  s.setItem('ih-calendar-auto-v1:acc-1', '1');
  forgetGoogleSignIn('acc-1', s);
  assert.equal(s.data.has(GOOGLE_SIGN_IN_KEY), false);
  assert.equal(s.data.has('ih-calendar-auto-v1:acc-1'), false);
});

test('sin almacenamiento o sin cuenta no hay sincronización ni error', () => {
  assert.equal(isGoogleSignIn('acc-1', null), false);
  assert.equal(isGoogleSignIn('', memoryStorage()), false);
  assert.doesNotThrow(() => forgetGoogleSignIn(undefined, null));
});
