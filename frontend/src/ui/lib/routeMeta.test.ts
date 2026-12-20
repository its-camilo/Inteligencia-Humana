import { test } from 'node:test';
import assert from 'node:assert/strict';
import { NOT_FOUND_META, routeMetaFor } from './routeMeta.ts';

test('cada ruta pública tiene su propio título y descripción', () => {
  const titles = ['/', '/cartelera', '/tutores', '/ayuda', '/privacidad', '/terminos'].map((p) => routeMetaFor(p).title);
  assert.equal(new Set(titles).size, titles.length);
  for (const p of ['/', '/cartelera', '/tutores/7', '/publicaciones/12']) {
    assert.ok(routeMetaFor(p).description.length > 20, p);
  }
});

test('las rutas con parámetro coinciden con cualquier valor', () => {
  assert.equal(routeMetaFor('/publicaciones/12').title, 'Publicación');
  assert.equal(routeMetaFor('/tutores/abc').title, 'Perfil de tutor');
  assert.equal(routeMetaFor('/cartelera/').title, 'Cartelera');
});

test('una ruta que no existe es la página 404, sin indexar', () => {
  assert.equal(routeMetaFor('/no-existe'), NOT_FOUND_META);
  assert.equal(routeMetaFor('/tutores/3/extra'), NOT_FOUND_META);
  assert.equal(NOT_FOUND_META.noindex, true);
});

test('las páginas privadas y de ingreso no se indexan', () => {
  for (const p of ['/admin', '/perfil', '/publicar', '/ingresar', '/registro']) {
    assert.equal(routeMetaFor(p).noindex, true, p);
  }
  assert.equal(routeMetaFor('/cartelera').noindex, undefined);
});
