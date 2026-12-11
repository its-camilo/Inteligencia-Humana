/**
 * Adaptador del asistente en la demo: propuesta, confirmación única, cancelación e historial borrado.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createAssistantMock } from './assistant.ts';

const CALC = { id: 'sub-calc', name: 'Cálculo diferencial', categoryId: 'c1' };
const ANA = { id: 'ana', fullName: 'Ana Calculo', tutorProfile: { active: true, subjectIds: ['sub-calc'], approvalStatus: 'APPROVED' } };

function harness(opts: { sessions?: unknown[]; offers?: unknown[]; meIsTutor?: boolean } = {}) {
  const db = {
    subjects: [CALC],
    accounts: [ANA, {
      id: 'me', fullName: 'Yo',
      tutorProfile: opts.meIsTutor ? { active: true, subjectIds: ['sub-calc'], approvalStatus: 'APPROVED' } : undefined,
    }],
    posts: [], currentAccountId: 'me', seq: 0,
  };
  const created: unknown[] = [];
  let n = 0;
  const ctx = {
    db,
    delay: async <T,>(v: T) => v,
    nextId: (p: string) => `${p}-${++n}`,
    account: (id: string) => db.accounts.find((a) => a.id === id)!,
    toReputed: (a: unknown) => a,
    viewPost: (p: unknown) => p,
  };
  const counts = { cancel: 0, payments: 0, created };
  const session = {
    id: 's1', status: 'SCHEDULED', paymentRequired: false, myRole: 'LEARNER', myReview: null,
    counterparts: [ANA, { id: 'me', fullName: 'Yo' }],
    post: { id: 'p1', title: 'Tutoría de cálculo', subject: CALC, startsAt: new Date(Date.now() + 2 * 86_400_000).toISOString(), price: 0 },
  };
  const repos = {
    sessions: {
      mine: async () => opts.sessions ?? [session],
      cancel: async () => { counts.cancel += 1; },
    },
    posts: { list: async () => opts.offers ?? [], myResponses: async () => [], responses: async () => [], incoming: async () => [],
      create: async (_: string, draft: unknown) => { created.push(draft); return {}; }, respond: async () => ({ status: 'ACCEPTED' }) },
    payments: {
      checkoutOffer: async () => { counts.payments += 1; return { checkoutUrl: 'https://checkout.wompi.co/p/demo' }; },
    },
    catalog: { subjects: async () => [CALC] },
    favorites: { list: async () => [] },
    profiles: { searchTutors: async () => [ANA] },
    waitlist: { mine: async () => [] },
  };
  const assistant = createAssistantMock(ctx as never, () => repos as never);
  return { assistant, counts };
}

test('una búsqueda responde de inmediato con tutores reales y sin tarjeta', async () => {
  const { assistant } = harness();
  const r = await assistant.message({ text: 'busco tutor de cálculo' });
  assert.equal(r.type, 'search');
  if (r.type === 'search') assert.deepEqual(r.tutors.map((t) => t.fullName), ['Ana Calculo']);
});

test('una cancelación crea tarjeta y solo se ejecuta al confirmar, una sola vez', async () => {
  const { assistant, counts } = harness();
  const r = await assistant.message({ text: 'cancela mi tutoría de cálculo' });
  assert.equal(r.type, 'proposal');
  assert.equal(counts.cancel, 0);  // la tarjeta no cambió nada
  if (r.type !== 'proposal') return;
  const first = await assistant.confirm(r.card.id);
  const again = await assistant.confirm(r.card.id);
  assert.deepEqual(first, again);
  assert.equal(counts.cancel, 1);
});

test('una tarjeta cancelada no se puede confirmar y no ejecuta nada', async () => {
  const { assistant, counts } = harness();
  const r = await assistant.message({ text: 'cancela mi tutoría de cálculo' });
  if (r.type !== 'proposal') assert.fail('se esperaba una tarjeta');
  await assistant.cancel(r.card.id);
  await assert.rejects(assistant.confirm(r.card.id), (e: unknown) => (e as { code?: string }).code === 'CANCELLED');
  assert.equal(counts.cancel, 0);
});

test('borrar el historial invalida las tarjetas pendientes', async () => {
  const { assistant, counts } = harness();
  const r = await assistant.message({ text: 'cancela mi tutoría de cálculo' });
  if (r.type !== 'proposal') assert.fail('se esperaba una tarjeta');
  await assistant.clearHistory();
  await assert.rejects(assistant.confirm(r.card.id), (e: unknown) => (e as { code?: string }).code === 'NOT_FOUND');
  assert.equal(counts.cancel, 0);
});

test('pagar un cupo de oferta devuelve el enlace de la demo, sin cobrar ni apartar cupo', async () => {
  const offer = { id: 'p1', type: 'OFFER', authorId: 'ana', title: 'Clase de cálculo', subject: CALC, subjectId: CALC.id,
    price: 20000, capacity: 3, acceptedCount: 0, startsAt: new Date(Date.now() + 2 * 86_400_000).toISOString(),
    author: { fullName: 'Ana' } };
  const { assistant, counts } = harness({ offers: [offer] });
  const r = await assistant.message({ text: 'pagar mi cupo de cálculo' });
  if (r.type !== 'proposal') assert.fail('se esperaba la tarjeta de pago');
  assert.equal(r.card.checkout, true);
  assert.equal(counts.payments, 0);  // proponer no abre el pago
  const out = await assistant.confirm(r.card.id);
  assert.equal(out.type, 'checkout');
  if (out.type === 'checkout') assert.equal(out.checkoutUrl, 'https://checkout.wompi.co/p/demo');
  assert.equal(counts.payments, 1);
});

test('publicar sin decir si es clase o solicitud ofrece las dos opciones', async () => {
  const { assistant } = harness();
  const r = await assistant.message({ text: 'publicar tutoria' });
  assert.equal(r.type, 'options');
  if (r.type === 'options') assert.deepEqual(r.options.map((o) => o.pick), ['intent:publish_offer', 'intent:publish_request']);
});

test('una opción falsificada (pick inventado) se rechaza', async () => {
  const { assistant } = harness();
  const r = await assistant.message({ text: 'publicar tutoria' });
  if (r.type !== 'options') assert.fail('se esperaban opciones');
  await assert.rejects(
    assistant.message({ text: 'x', draftToken: r.draftToken, pick: 'choice:subjectId:no-existe' }),
    (e: unknown) => (e as { code?: string }).code === 'INVALID');
  await assert.rejects(
    assistant.message({ text: 'x', draftToken: r.draftToken, pick: 'session:1; DROP' }),
    (e: unknown) => (e as { code?: string }).code === 'INVALID');
});

test('una opción sin borrador vigente se rechaza con STALE', async () => {
  const { assistant } = harness();
  await assert.rejects(assistant.message({ text: 'x', pick: 'session:s1' }),
    (e: unknown) => (e as { code?: string }).code === 'STALE');
});

test('lo que no se entiende recibe ayuda y ninguna tarjeta', async () => {
  const { assistant } = harness();
  const r = await assistant.message({ text: 'hola qué tal' });
  assert.equal(r.type, 'message');
});

test('un tutor que publica con datos completos ve la tarjeta, y solo al confirmar se publica', async () => {
  const { assistant, counts } = harness({ meIsTutor: true });
  const r = await assistant.message({ text: 'publica una clase de cálculo mañana a las 3 de la tarde por 1 hora gratis virtual' });
  if (r.type !== 'proposal') assert.fail(`se esperaba tarjeta, llegó ${r.type}`);
  assert.equal(counts.created.length, 0);
  assert.equal(r.card.amount, 20000);  // «gratis» no es un precio válido: se propone 20.000
  await assistant.confirm(r.card.id);
  await assistant.confirm(r.card.id);  // repetir no publica otra vez
  assert.equal(counts.created.length, 1);
  const created = counts.created[0] as { type: string; price: number };
  assert.equal(created.type, 'OFFER');
  assert.equal(created.price, 20000);
});

test('un estudiante que no es tutor no recibe tarjeta de publicación', async () => {
  const { assistant, counts } = harness({ meIsTutor: false });
  const r = await assistant.message({ text: 'publica una clase de cálculo mañana a las 3 de la tarde por 1 hora gratis virtual' });
  assert.equal(r.type, 'message');
  assert.equal(counts.created.length, 0);
});
