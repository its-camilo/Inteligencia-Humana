/**
 * Precio mínimo pagado de $15.000 y reparto 70/30 en el adaptador en memoria (la demo sin servidor).
 * Las mismas reglas están en backend/tutoring/limits.py y backend/payments/models.py.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import type { StoredAccount } from './seed.ts';
import { createMockContext, type MockContext } from './mockContext.ts';
import { createPostsMock } from './posts.ts';
import type { PostDraft } from '@/domain/rules';

const HOUR = 3_600_000;
const DAY = 24 * HOUR;

function world() {
  const ctx: MockContext = createMockContext();
  const db = ctx.db;
  const subject = db.subjects[0]!;
  db.accounts = [];
  db.posts = [];
  db.sessions = [];
  db.responses = [];
  db.reviews = [];
  db.attendance = [];
  db.pendingPayments = [];
  db.accounts.push({
    id: 'tutor', fullName: 'Tutora Uno', institutionalEmail: 'tutor@unal.edu.co', faculty: 'Ingeniería',
    program: 'Sistemas', semester: 5, phone: '3001234567', activeRole: 'TUTOR', isAdmin: false,
    interestCategoryIds: [], dataConsent: true,
    tutorProfile: { active: true, approvalStatus: 'APPROVED', bio: 'Bio', subjectIds: [subject.id], availability: [] },
  } as unknown as StoredAccount);
  db.currentAccountId = 'tutor';
  const starts = Date.now() + 3 * DAY;
  db.posts.push({
    id: 'legacy', authorId: 'tutor', type: 'OFFER', subjectId: subject.id, title: 'Clase de cálculo', description: '',
    modality: 'VIRTUAL', price: 2000, capacity: 3, startsAt: new Date(starts).toISOString(),
    endsAt: new Date(starts + HOUR).toISOString(), status: 'OPEN', publishedAt: ctx.now(),
  } as never);
  return { ctx, subject };
}

/** Borrador de una oferta dentro de tres días, a las 10:00 hora local. */
function draft(subjectId: string, price: number): PostDraft {
  const day = new Date(Date.now() + 3 * DAY).toLocaleDateString('en-CA');
  return {
    type: 'OFFER', subjectId, title: 'Clase de prueba', description: '', modality: 'VIRTUAL', place: '',
    price, capacity: 2, date: day, startTime: '10:00', endTime: '11:00',
  };
}

test('publicar pagada por debajo de $15.000 se rechaza con mensaje claro', async () => {
  const { ctx, subject } = world();
  const posts = createPostsMock(ctx);
  await assert.rejects(posts.create('tutor', draft(subject.id, 14999)), (e: Error & { code?: string }) => {
    assert.equal(e.code, 'PRICE_RANGE');
    assert.match(e.message, /mínimo de una tutoría paga es \$15\.000 COP/);
    return true;
  });
});

test('publicar pagada en $15.000 y gratis se permite', async () => {
  const { ctx, subject } = world();
  const posts = createPostsMock(ctx);
  assert.equal((await posts.create('tutor', draft(subject.id, 15000))).price, 15000);
  assert.equal((await posts.create('tutor', draft(subject.id, 0))).price, 0);
});

test('editar una publicación de $2.000 sin cambiar el precio no la rompe', async () => {
  const { ctx } = world();
  const posts = createPostsMock(ctx);
  const updated = await posts.update('tutor', 'legacy', { title: 'Cálculo con precio anterior' });
  assert.equal(updated.title, 'Cálculo con precio anterior');
  assert.equal(updated.price, 2000);
});

test('subir el precio de una publicación de $2.000 a $14.999 se rechaza', async () => {
  const { ctx } = world();
  const posts = createPostsMock(ctx);
  await assert.rejects(posts.update('tutor', 'legacy', { price: 14999 }), (e: Error & { code?: string }) => {
    assert.equal(e.code, 'PRICE_RANGE');
    return true;
  });
  assert.equal((await posts.get('legacy')).price, 2000);
});

test('cambiar el precio de la publicación de $2.000 a $15.000 o a gratis sí se permite', async () => {
  const { ctx } = world();
  const posts = createPostsMock(ctx);
  assert.equal((await posts.update('tutor', 'legacy', { price: 15000 })).price, 15000);
  assert.equal((await posts.update('tutor', 'legacy', { price: 0 })).price, 0);
});
