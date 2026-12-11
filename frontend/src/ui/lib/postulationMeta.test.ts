import assert from 'node:assert/strict';
import test from 'node:test';
import { postulationMetaLine } from './postulationMeta.ts';

test('postulationMetaLine incluye estado y fecha en es-CO', () => {
  const line = postulationMetaLine('ACCEPTED', '2026-12-11T13:40:00-05:00');
  assert.match(line, /^Confirmada · /);
  assert.match(line, /diciembre/);
  assert.match(line, /p\. m\./);
});