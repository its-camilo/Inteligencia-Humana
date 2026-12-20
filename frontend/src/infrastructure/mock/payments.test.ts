/**
 * Flujos de pago sin apartado de cupo (regla nueva): el cupo se confirma solo cuando el pago se aprueba,
 * revisando la capacidad en ese momento. Estos tests deben fallar si se reintroduce el apartado.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import type { Account, Post, PostResponse, Subject, Category, TutoringSession } from '../../domain/types.ts';
import type { MockContext } from './mockContext.ts';
import { createPostsMock } from './posts.ts';
import { createPaymentsMock } from './extras.ts';

const CATEGORY: Category = { id: 'cat1', name: 'Académico' };
const SUBJECT: Subject = { id: 'sub1', categoryId: 'cat1', name: 'Cálculo' };

function makeCtx(): { ctx: MockContext; db: MockContext['db'] } {
  let seq = 0;
  const db: MockContext['db'] = {
    categories: [CATEGORY], subjects: [SUBJECT], accounts: [], posts: [], responses: [],
    sessions: [], reviews: [], payouts: [], pendingPayments: [], currentAccountId: null, seq: 0,
  };
  const now = () => '2026-12-10T12:00:00.000Z';
  const account = (id: string): Account => {
    const a = db.accounts.find((x) => x.id === id);
    if (!a) throw new Error(`cuenta ${id}`);
    return a as unknown as Account;
  };
  const getPost = (id: string): Post => {
    const p = db.posts.find((x) => x.id === id);
    if (!p) throw new Error(`post ${id}`);
    return p;
  };
  const viewPost = (p: Post) => ({
    ...p, author: { id: p.authorId, fullName: account(p.authorId).fullName, hasTutorProfile: false },
    subject: SUBJECT, category: CATEGORY,
    responseCount: db.responses.filter((r) => r.postId === p.id && r.status !== 'WITHDRAWN').length,
    acceptedCount: db.responses.filter((r) => r.postId === p.id && r.status === 'ACCEPTED').length,
  });
  const ctx = {
    db,
    seedAccountIds: new Set<string>(),
    save: () => {},
    delay: async <T,>(v: T) => v,
    nextId: (p: string) => `${p}-${++seq}`,
    now,
    reviews: () => (db.reviews ??= []),
    attendance: () => (db.attendance ??= []),
    // Sin inasistencias en estas pruebas: nadie está bloqueado (RF-34).
    standing: () => ({ absences: 0, limit: 3, periodDays: 30, blockedUntil: null }),
    assertCanSchedule: () => {},
    stored: (id: string) => account(id) as never,
    account,
    withReputation: (a: unknown) => a as never,
    toPublic: (a: { id: string; fullName: string }) => ({ id: a.id, fullName: a.fullName, hasTutorProfile: false }),
    toReputed: (a: { id: string; fullName: string }) => ({ id: a.id, fullName: a.fullName, hasTutorProfile: false, completedTutorings: 0, ratingAvg: null, ratingCount: 0 }),
    viewPost,
    getPost,
  } as unknown as MockContext;
  return { ctx, db };
}

const learner = (id: string, fullName: string): Account => ({
  id, fullName, institutionalEmail: `${id}@unal.edu.co`, activeRole: 'LEARNER', interestCategoryIds: [],
  createdAt: '2026-01-01T00:00:00Z', isAdmin: false, completedTutorings: 0, ratingAvg: null, ratingCount: 0,
}) as Account;

const tutorAcc = (id: string, fullName: string): Account => ({
  ...learner(id, fullName), activeRole: 'TUTOR',
  tutorProfile: { id: `${id}-tp`, accountId: id, bio: '', active: true, approvalStatus: 'APPROVED', subjectIds: ['sub1'], availability: [] },
}) as Account;

/** Oferta con precio y cupo. */
function paidOffer(db: MockContext['db'], tutorId: string, capacity = 1, price = 20000): Post {
  const p: Post = {
    id: 'offer1', authorId: tutorId, type: 'OFFER', subjectId: 'sub1', title: 'Clase de cálculo', description: '',
    modality: 'VIRTUAL', price, capacity, startsAt: '2026-12-20T15:00:00.000Z', endsAt: '2026-12-20T16:00:00.000Z',
    status: 'OPEN', publishedAt: '2026-12-01T00:00:00Z',
  };
  db.posts.push(p);
  return p;
}

test('abandono: tomar un cupo con precio no crea postulación ni tutoría (solo pago PENDING = NOT_PAID)', async () => {
  const { ctx, db } = makeCtx();
  db.accounts.push(tutorAcc('t1', 'Tutor Uno'), learner('l1', 'Aprendiz Uno'));
  paidOffer(db, 't1');
  const posts = createPostsMock(ctx);
  const payments = createPaymentsMock(ctx);
  db.currentAccountId = 'l1';

  // Postularse a una oferta con precio no toma el cupo: exige pago.
  await assert.rejects(posts.respond('l1', 'offer1', ''), (e: { code?: string }) => e.code === 'PAYMENT_REQUIRED');

  // El checkout no crea postulación ni tutoría; si el usuario vuelve atrás, el estado queda limpio.
  await payments.checkoutOffer('offer1');
  assert.equal(db.responses.length, 0, 'no debe haber postulación');
  assert.equal(db.sessions.length, 0, 'no debe haber tutoría');
  const status = await payments.postStatus('offer1');
  assert.equal(status.myStatus, 'NOT_PAID');
  assert.equal(status.sessionId, null);
});

test('reintento: se puede pagar de nuevo sin cupo apartado', async () => {
  const { ctx, db } = makeCtx();
  db.accounts.push(tutorAcc('t1', 'Tutor Uno'), learner('l1', 'Aprendiz Uno'));
  paidOffer(db, 't1');
  const payments = createPaymentsMock(ctx);
  db.currentAccountId = 'l1';

  await payments.checkoutOffer('offer1');
  await payments.checkoutOffer('offer1'); // segundo intento: nada bloquea
  assert.equal((db.pendingPayments ?? []).filter((x) => x.postId === 'offer1' && x.payerId === 'l1').length, 1, 'no se duplica el pago en curso');
  assert.equal(db.sessions.length, 0);
  const status = await payments.postStatus('offer1');
  assert.equal(status.myStatus, 'NOT_PAID');
});

test('aprobación con cupo: se confirma y la tutoría queda agendada', async () => {
  const { ctx, db } = makeCtx();
  db.accounts.push(tutorAcc('t1', 'Tutor Uno'), learner('l1', 'Aprendiz Uno'));
  paidOffer(db, 't1');
  const payments = createPaymentsMock(ctx);
  db.currentAccountId = 'l1';

  await payments.checkoutOffer('offer1');
  const result = await payments.confirmPost('offer1');
  assert.equal(result.myStatus, 'PAID');
  assert.notEqual(result.sessionId, null);
  const session = db.sessions.find((s) => s.postId === 'offer1')!;
  assert.ok(session, 'debe existir la tutoría');
  assert.ok(session.participants.some((p) => p.accountId === 'l1' && p.role === 'LEARNER'));
  assert.ok(session.participants.some((p) => p.accountId === 't1' && p.role === 'TUTOR'));
});

test('aprobación sin cupo: el pago queda REFUND_PENDING y no se agenda nada', async () => {
  const { ctx, db } = makeCtx();
  db.accounts.push(tutorAcc('t1', 'Tutor Uno'), learner('l1', 'Aprendiz Uno'), learner('l2', 'Aprendiz Dos'));
  paidOffer(db, 't1', 1); // un solo cupo
  const payments = createPaymentsMock(ctx);

  // l1 paga y toma el único cupo.
  db.currentAccountId = 'l1';
  await payments.checkoutOffer('offer1');
  await payments.confirmPost('offer1');

  // l2 pagó al mismo tiempo, pero al aprobar ya no hay cupo.
  db.currentAccountId = 'l2';
  await payments.checkoutOffer('offer1');
  const result = await payments.confirmPost('offer1');
  assert.equal(result.myStatus, 'REFUND_PENDING');
  assert.equal(result.sessionId, null);
  // l2 no quedó agendado.
  const session = db.sessions.find((s) => s.postId === 'offer1')!;
  assert.ok(!session.participants.some((p) => p.accountId === 'l2'));
});

test('precio 0: tomar el cupo de una oferta gratis se confirma sin pago', async () => {
  const { ctx, db } = makeCtx();
  db.accounts.push(tutorAcc('t1', 'Tutor Uno'), learner('l1', 'Aprendiz Uno'));
  const offer = paidOffer(db, 't1', 1, 0);
  assert.equal(offer.price, 0);
  const posts = createPostsMock(ctx);
  db.currentAccountId = 'l1';
  const res = await posts.respond('l1', 'offer1', '');
  assert.equal(res.status, 'ACCEPTED');
  assert.ok(db.sessions.some((s) => s.postId === 'offer1'));
});
