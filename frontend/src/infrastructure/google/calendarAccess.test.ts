/**
 * Permiso de Google Calendar y marcas por cuenta (caso 6): el token no pasa de una cuenta a otra,
 * logout lo borra y las marcas de sincronización son de cada cuenta. Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  accountKey, createCredentialStore, createSyncedMarks, createTokenVault, CREDENTIAL_ERROR_KEY, recordCalendarOutcome,
  SYNCED_MARKS_KEY, type KeyValueStorage,
} from './calendarAccess.ts';

/** localStorage en memoria para las pruebas. */
function memoryStorage(initial: Record<string, string> = {}): KeyValueStorage & { data: Map<string, string> } {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => { data.set(k, v); },
    removeItem: (k) => { data.delete(k); },
  };
}

const ANA = 'ana@unal.edu.co';
const BETO = 'beto@unal.edu.co';
const NOW = 1_000_000_000_000;
const HOUR = 3_600_000;

test('la cuenta se normaliza: mayúsculas y espacios no cambian de cuenta', () => {
  assert.equal(accountKey('  Ana@UNAL.edu.co '), 'ana@unal.edu.co');
});

test('el token de una cuenta no se usa para otra', () => {
  const vault = createTokenVault();
  vault.set(ANA, { value: 'token-ana', expiresAt: NOW + HOUR });
  assert.equal(vault.get(ANA, NOW), 'token-ana');
  assert.equal(vault.get(BETO, NOW), null);
});

test('un token nuevo de otra cuenta reemplaza al anterior y no se mezclan', () => {
  const vault = createTokenVault();
  vault.set(ANA, { value: 'token-ana', expiresAt: NOW + HOUR });
  vault.set(BETO, { value: 'token-beto', expiresAt: NOW + HOUR });
  assert.equal(vault.get(BETO, NOW), 'token-beto');
  assert.equal(vault.get(ANA, NOW), null);
});

test('un token por vencer (menos de 30 segundos) no se reutiliza', () => {
  const vault = createTokenVault();
  vault.set(ANA, { value: 'tok', expiresAt: NOW + 20_000 });
  assert.equal(vault.get(ANA, NOW), null);
});

test('al cerrar sesión se olvida el token de la cuenta', () => {
  const vault = createTokenVault();
  vault.set(ANA, { value: 'tok', expiresAt: NOW + HOUR });
  vault.clear();
  assert.equal(vault.get(ANA, NOW), null);
});

test('limpiar el token de otra cuenta no borra el de la actual', () => {
  const vault = createTokenVault();
  vault.set(ANA, { value: 'tok', expiresAt: NOW + HOUR });
  vault.clear(BETO);
  assert.equal(vault.get(ANA, NOW), 'tok');
});

test('cada cuenta ve solo sus propias marcas de sincronización', () => {
  const storage = memoryStorage();
  const marks = createSyncedMarks(storage);
  marks.save(ANA, 'sesion-1', 'https://calendar/ana-1');
  assert.equal(marks.link(ANA, 'sesion-1'), 'https://calendar/ana-1');
  assert.equal(marks.link(BETO, 'sesion-1'), null, 'otra cuenta en el mismo navegador no la ve como sincronizada');
});

test('las marcas se guardan por cuenta dentro de la clave versionada', () => {
  const storage = memoryStorage();
  createSyncedMarks(storage).save(ANA, 'sesion-1', 'L1');
  createSyncedMarks(storage).save(BETO, 'sesion-1', 'L2');
  const raw = JSON.parse(storage.data.get(SYNCED_MARKS_KEY) ?? '{}') as Record<string, Record<string, string>>;
  assert.deepEqual(raw, { [ANA]: { 'sesion-1': 'L1' }, [BETO]: { 'sesion-1': 'L2' } });
});

test('quitar una marca solo afecta a la cuenta que la quitó', () => {
  const storage = memoryStorage();
  const marks = createSyncedMarks(storage);
  marks.save(ANA, 'sesion-1', 'L1');
  marks.save(BETO, 'sesion-1', 'L2');
  marks.drop(ANA, 'sesion-1');
  assert.equal(marks.link(ANA, 'sesion-1'), null);
  assert.equal(marks.link(BETO, 'sesion-1'), 'L2');
});

test('las marcas de la versión anterior (globales) no se atribuyen a ninguna cuenta', () => {
  const legacy = memoryStorage({ 'ih-calendar-synced-v2': JSON.stringify({ 'sesion-1': 'L-old' }) });
  assert.equal(createSyncedMarks(legacy).link(ANA, 'sesion-1'), null);
});

test('una clave corrupta se trata como vacía en vez de romper la pantalla', () => {
  const storage = memoryStorage({ [SYNCED_MARKS_KEY]: '{no json' });
  const marks = createSyncedMarks(storage);
  assert.equal(marks.link(ANA, 'sesion-1'), null);
  marks.save(ANA, 'sesion-1', 'L1');
  assert.equal(marks.link(ANA, 'sesion-1'), 'L1');
});

test('quitar la última marca de una cuenta deja la cuenta sin entradas', () => {
  const storage = memoryStorage();
  const marks = createSyncedMarks(storage);
  marks.save(ANA, 'sesion-1', 'L1');
  marks.drop(ANA, 'sesion-1');
  assert.deepEqual(JSON.parse(storage.data.get(SYNCED_MARKS_KEY) ?? '{}'), {});
});

// --- Issue #93, punto 7: credencial de Calendar rechazada ---

test('una cuenta rechazada por Google queda marcada y no afecta a otra', () => {
  const store = createCredentialStore(memoryStorage(), CREDENTIAL_ERROR_KEY);
  assert.equal(store.isBroken(ANA), false);
  store.markBroken('  Ana@UNAL.edu.co ', '2026-12-14T10:00:00.000Z');
  assert.equal(store.isBroken(ANA), true);
  assert.equal(store.isBroken(BETO), false);
});

test('reconectar (clear) quita la marca solo de esa cuenta', () => {
  const storage = memoryStorage();
  const store = createCredentialStore(storage);
  store.markBroken(ANA, 'x');
  store.markBroken(BETO, 'y');
  store.clear(ANA);
  assert.equal(store.isBroken(ANA), false);
  assert.equal(store.isBroken(BETO), true);
  store.clear(ANA); // quitar dos veces no falla
  assert.equal(store.isBroken(ANA), false);
});

test('la marca sobrevive a recargar la página (se guarda en el almacenamiento)', () => {
  const storage = memoryStorage();
  createCredentialStore(storage).markBroken(ANA, 'z');
  assert.equal(createCredentialStore(storage).isBroken(ANA), true);
});

test('un almacenamiento con basura no revienta: la cuenta cuenta como sin marca', () => {
  const store = createCredentialStore(memoryStorage({ [CREDENTIAL_ERROR_KEY]: '{no es json' }));
  assert.equal(store.isBroken(ANA), false);
  store.markBroken(ANA, 'w');
  assert.equal(store.isBroken(ANA), true);
});

test('un 401 o un 403 de Google marca la cuenta como rechazada, una sola vez', () => {
  const store = createCredentialStore(memoryStorage());
  assert.equal(recordCalendarOutcome(store, ANA, { ok: false, status: 401 }, 'a'), 'marked');
  assert.equal(recordCalendarOutcome(store, ANA, { ok: false, status: 403 }, 'b'), 'unchanged');
  assert.equal(store.isBroken(ANA), true);
  const beto = createCredentialStore(memoryStorage());
  assert.equal(recordCalendarOutcome(beto, BETO, { ok: false, status: 403 }, 'c'), 'marked');
});

test('un error de red, del servidor o un 404 no dicen nada del permiso', () => {
  const store = createCredentialStore(memoryStorage());
  for (const status of [404, 410, 429, 500, 503]) {
    assert.equal(recordCalendarOutcome(store, ANA, { ok: false, status }, 'x'), 'unchanged', String(status));
  }
  assert.equal(store.isBroken(ANA), false);
});

test('una llamada que sale bien quita la marca de una cuenta rechazada, y solo de esa cuenta', () => {
  const store = createCredentialStore(memoryStorage());
  recordCalendarOutcome(store, ANA, { ok: false, status: 401 }, 'x');
  recordCalendarOutcome(store, BETO, { ok: false, status: 401 }, 'x');
  assert.equal(recordCalendarOutcome(store, ANA, { ok: true }, 'y'), 'cleared');
  assert.equal(store.isBroken(ANA), false);
  assert.equal(store.isBroken(BETO), true);
  assert.equal(recordCalendarOutcome(store, ANA, { ok: true }, 'z'), 'unchanged');
});

test('las tutorías sincronizadas de una cuenta se listan sin mezclarlas con las de otra', () => {
  const marks = createSyncedMarks(memoryStorage());
  marks.save(ANA, 'sesion-1', 'L1');
  marks.save(ANA, 'sesion-2', 'L2');
  marks.save(BETO, 'sesion-9', 'L9');
  assert.deepEqual(marks.sessionIds(ANA).sort(), ['sesion-1', 'sesion-2']);
  assert.deepEqual(marks.sessionIds(BETO), ['sesion-9']);
  assert.deepEqual(marks.sessionIds('nadie@unal.edu.co'), []);
});

test('quitar una marca la saca de la lista de tutorías sincronizadas', () => {
  const marks = createSyncedMarks(memoryStorage());
  marks.save(ANA, 'sesion-1', 'L1');
  marks.drop(ANA, 'sesion-1');
  assert.deepEqual(marks.sessionIds(ANA), []);
});
