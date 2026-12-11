/**
 * Permiso de Google Calendar y marcas por cuenta (caso 6): el token no pasa de una cuenta a otra,
 * logout lo borra y las marcas de sincronización son de cada cuenta. Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { accountKey, createSyncedMarks, createTokenVault, SYNCED_MARKS_KEY, type KeyValueStorage } from './calendarAccess.ts';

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
