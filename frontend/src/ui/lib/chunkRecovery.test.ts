import { test } from 'node:test';
import assert from 'node:assert/strict';
import { claimReloadOnce, isChunkLoadError } from './chunkRecovery.ts';

/** Mensajes reales de cada navegador cuando un chunk de una versión anterior ya no existe. */
const chromeChunk = new TypeError('Failed to fetch dynamically imported module: https://app.example/assets/BoardPage-old.js');
const safariChunk = new TypeError('error loading dynamically imported module: https://app.example/assets/BoardPage-old.js');
const firefoxChunk = new TypeError('Importing a module script failed.');

test('reconoce los errores de descarga de chunk de Chrome, Safari y Firefox', () => {
  for (const error of [chromeChunk, safariChunk, firefoxChunk]) assert.equal(isChunkLoadError(error), true, error.message);
  assert.equal(isChunkLoadError(Object.assign(new Error('x'), { name: 'ChunkLoadError' })), true);
  assert.equal(isChunkLoadError('Unable to preload CSS for /assets/a.css'), true);
});

test('un error de API o de lógica no se toma por un chunk', () => {
  assert.equal(isChunkLoadError(new Error('No pudimos completar la acción. Intenta de nuevo.')), false);
  assert.equal(isChunkLoadError(new TypeError("Cannot read properties of undefined (reading 'map')")), false);
  assert.equal(isChunkLoadError(undefined), false);
  assert.equal(isChunkLoadError(null), false);
});

function memoryStore(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => { data.set(key, value); },
  };
}

test('recarga una vez por ruta: la segunda vez no vuelve a recargar (sin bucle)', () => {
  const store = memoryStore();
  assert.equal(claimReloadOnce(store, '/cartelera'), true);
  assert.equal(claimReloadOnce(store, '/cartelera'), false, 'el segundo fallo muestra el error, no recarga otra vez');
  assert.equal(claimReloadOnce(store, '/mis-tutorias'), true, 'otra ruta sí tiene su recarga');
});

test('sin almacenamiento disponible no se recarga, para no arriesgar un bucle', () => {
  assert.equal(claimReloadOnce(null, '/cartelera'), false);
  assert.equal(claimReloadOnce(undefined, '/cartelera'), false);
});

test('si el almacenamiento falla al escribir, no se recarga', () => {
  const broken = { getItem: () => null, setItem: () => { throw new Error('QuotaExceededError'); } };
  assert.equal(claimReloadOnce(broken, '/cartelera'), false);
});

test('una marca previa de otra pestaña o visita reciente evita recargar de nuevo', () => {
  const store = memoryStore({ 'ih-chunk-reload:/publicar': '1700000000000' });
  assert.equal(claimReloadOnce(store, '/publicar'), false);
});
