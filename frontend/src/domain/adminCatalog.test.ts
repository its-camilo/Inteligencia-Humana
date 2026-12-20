import { test } from 'node:test';
import assert from 'node:assert/strict';
import { checkSubjectName, deleteBlockReason, SUBJECT_NAME_MAX } from './adminCatalog.ts';

test('nombre de materia: obligatorio y hasta 80 caracteres, ignorando espacios de los extremos', () => {
  assert.match(checkSubjectName('   ') ?? '', /Escribe el nombre/);
  assert.equal(checkSubjectName('  Cálculo II  '), null);
  assert.equal(checkSubjectName('x'.repeat(SUBJECT_NAME_MAX)), null);
  assert.match(checkSubjectName('x'.repeat(SUBJECT_NAME_MAX + 1)) ?? '', /hasta 80/);
});

test('borrar: solo una materia sin publicaciones ni tutores; si no, la regla dice por qué', () => {
  assert.equal(deleteBlockReason({ name: 'Física', posts: 0, tutors: 0 }), null);
  const reason = deleteBlockReason({ name: 'Cálculo', posts: 3, tutors: 1 });
  assert.match(reason ?? '', /3 publicaciones y 1 tutores/);
  assert.match(reason ?? '', /edítala/);
});
