/**
 * Planificador de la demo del asistente: qué acción propone cada frase, con datos falsos en memoria.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { detect, fold, parseClock, parseDuration, parsePrice, parseRange, plan, SEARCH, type PlannerDeps } from './assistantPlanner.ts';
import type { Account } from '../../domain/types.ts';

const TODAY = new Date(2026, 11, 9, 9, 0); // miércoles 9 de diciembre de 2026, 9:00
const ME = { id: 'me', fullName: 'Yo Estudiante', tutorProfile: undefined } as unknown as Account;
const ANA = { id: 'ana', fullName: 'Ana Calculo' };
const BETO = { id: 'beto', fullName: 'Beto Fisica' };
const CALC = { id: 'sub-calc', name: 'Cálculo diferencial' };
const FIS = { id: 'sub-fis', name: 'Física mecánica' };

const sessionFixture = (id: string, subject = CALC, other = ANA, startsAt = new Date(2026, 11, 10, 15, 0)) => ({
  id, status: 'SCHEDULED', paymentRequired: false, myRole: 'LEARNER', myReview: null,
  counterparts: [{ ...other, id: other.id }, { id: 'me', fullName: 'Yo Estudiante' }],
  post: { id: `post-${id}`, title: `Tutoría de ${subject.name}`, subject, startsAt: startsAt.toISOString(), price: 0,
    endsAt: new Date(startsAt.getTime() + 3_600_000).toISOString(), modality: 'VIRTUAL', status: 'OPEN' },
});

function fakeDeps(opts: { sessions?: unknown[]; tutorsFound?: unknown[]; offers?: unknown[]; isTutor?: boolean } = {}) {
  const calls: string[] = [];
  const repos = {
    catalog: { subjects: async () => [CALC, FIS] },
    sessions: { mine: async () => opts.sessions ?? [] },
    posts: {
      list: async (f: { type?: string } = {}) => (f.type === 'OFFER' ? opts.offers ?? [] : []),
      myResponses: async () => [],
      responses: async () => [],
      incoming: async () => [],
    },
    favorites: { list: async () => [] },
    profiles: { searchTutors: async () => opts.tutorsFound ?? [ANA, BETO] },
    waitlist: { mine: async () => [] },
  };
  const me = opts.isTutor
    ? ({ ...ME, tutorProfile: { active: true, approvalStatus: 'APPROVED' } } as unknown as Account)
    : ME;
  const deps: PlannerDeps = { me, repos: repos as unknown as PlannerDeps['repos'], today: TODAY };
  return { deps, calls };
}

test('reconoce la acción por palabras clave y no confunde cancelar publicación con cancelar tutoría', () => {
  assert.equal(detect(fold('cancela mi tutoría de física')), 'cancel_session');
  assert.equal(detect(fold('retira mi publicación de cálculo')), 'cancel_post');
  assert.equal(detect(fold('busco tutor de cálculo')), SEARCH);
  assert.equal(detect(fold('hola qué tal')), null);
});

test('lee hora, rango, duración y precio en español', () => {
  assert.equal(parseClock(fold('mañana a las 3 de la tarde'))?.h, 15);
  assert.equal(parseClock(fold('a las 10 de la mañana'))?.h, 10);
  const r = parseRange(fold('de 3 a 5 de la tarde'));
  assert.deepEqual([r?.start.h, r?.end.h], [15, 17]);
  assert.equal(parseDuration(fold('por 2 horas')), 120);
  assert.equal(parseDuration(fold('media hora')), 30);
  assert.equal(parsePrice(fold('a 20 mil pesos')), 20000);
  assert.equal(parsePrice(fold('máximo 30.000')), 30000);
  assert.equal(parsePrice(fold('hasta 5 pesos')), null);
});

test('cancelar con una sola tutoría propone la tarjeta con materia, persona y fecha', async () => {
  const { deps } = fakeDeps({ sessions: [sessionFixture('s1')] });
  const r = await plan(deps, 'cancela mi tutoría de cálculo', 'cancel_session', {}, false);
  assert.equal(r.type, 'proposal');
  if (r.type !== 'proposal') return;
  assert.equal(r.proposal.action, 'cancel_session');
  assert.deepEqual(r.proposal.args, { sessionId: 's1' });
  const labels = r.proposal.card.details.map((d) => d.label);
  assert.ok(labels.includes('Materia') && labels.includes('Con') && labels.includes('Cuándo'));
});

test('con varias tutorías pregunta cuál, con opciones reales y no inventa', async () => {
  const { deps } = fakeDeps({ sessions: [sessionFixture('s1'), sessionFixture('s2', FIS, BETO)] });
  const r = await plan(deps, 'cancela mi tutoría', 'cancel_session', {}, false);
  assert.equal(r.type, 'options');
  if (r.type !== 'options') return;
  assert.deepEqual(r.options.map((o) => o.pick).sort(), ['session:s1', 'session:s2']);
});

test('una opción elegida (pick) decide la tutoría sin volver a preguntar', async () => {
  const { deps } = fakeDeps({ sessions: [sessionFixture('s1'), sessionFixture('s2', FIS, BETO)] });
  const r = await plan(deps, '', 'cancel_session', { entity: 'session:s2' }, true);
  assert.equal(r.type, 'proposal');
  if (r.type === 'proposal') assert.deepEqual(r.proposal.args, { sessionId: 's2' });
});

test('publicar una clase pide lo que falta, sin inventar precio ni horario', async () => {
  const { deps } = fakeDeps({ isTutor: true });
  const r = await plan(deps, 'publica una clase de cálculo', 'publish_offer', {}, false);
  assert.equal(r.type, 'clarify');
  if (r.type === 'clarify') assert.match(r.message, /día/);
});

test('el borrador de una publicación se completa con frases sueltas hasta la tarjeta', async () => {
  const { deps } = fakeDeps({ isTutor: true });
  let r = await plan(deps, 'publica una clase de cálculo', 'publish_offer', {}, false);
  assert.equal(r.type, 'clarify');
  if (r.type !== 'clarify') return;
  r = await plan(deps, 'mañana a las 3 de la tarde por 1 hora', 'publish_offer', r.slots, true);
  assert.equal(r.type, 'clarify');
  if (r.type !== 'clarify') return;
  assert.match(r.message, /cobras/);
  r = await plan(deps, 'gratis virtual', 'publish_offer', r.slots, true);
  assert.equal(r.type, 'proposal');
  if (r.type !== 'proposal') return;
  assert.equal(r.proposal.action, 'publish_offer');
  assert.equal(r.proposal.args.price, 20000);
  assert.equal(r.proposal.args.modality, 'VIRTUAL');
  assert.equal(r.proposal.card.amount, 20000);
});

test('gratis no se publica con precio 0: la tarjeta propone 20.000 y lo explica', async () => {
  const { deps } = fakeDeps({ isTutor: true });
  const r = await plan(deps, 'publica una clase de cálculo mañana a las 3 de la tarde por 1 hora gratis virtual', 'publish_offer', {}, false);
  assert.equal(r.type, 'proposal');
  if (r.type !== 'proposal') return;
  assert.equal(r.proposal.args.price, 20000);
  assert.ok(r.proposal.card.consequences.some((line) => line.includes('$20.000')), JSON.stringify(r.proposal.card.consequences));
  assert.ok(!r.proposal.card.consequences.some((line) => line.includes('Con precio 0')));
});


test('un tutor no puede publicar una clase sin tener perfil activo', async () => {
  const { deps } = fakeDeps({ isTutor: false });
  const r = await plan(deps, 'publica una clase de cálculo mañana a las 3 gratis virtual', 'publish_offer', {}, false);
  assert.equal(r.type, 'message');
});

test('agregar a favoritos sin nombre pregunta el nombre; con nombre propone la tarjeta', async () => {
  const { deps } = fakeDeps();
  const asked = await plan(deps, 'agrega a favoritos', 'favorite_add', {}, false);
  assert.equal(asked.type, 'clarify');
  const r = await plan(deps, 'agrega a Ana a favoritos', 'favorite_add', {}, false);
  assert.equal(r.type, 'proposal');
  if (r.type === 'proposal') assert.deepEqual(r.proposal.args, { tutorId: 'ana' });
});

test('un nombre que no existe no propone nada', async () => {
  const { deps } = fakeDeps({ tutorsFound: [] });
  const r = await plan(deps, 'agrega a Zoila a favoritos', 'favorite_add', {}, false);
  assert.notEqual(r.type, 'proposal');
});

test('escribir en el chat pide el mensaje y luego lo propone con el texto exacto', async () => {
  const { deps } = fakeDeps({ sessions: [sessionFixture('s1')] });
  let r = await plan(deps, 'dile a Ana que llego tarde', 'send_message', {}, false);
  assert.equal(r.type, 'proposal');
  if (r.type === 'proposal') assert.equal(r.proposal.args.body, 'llego tarde');
  r = await plan(deps, 'escribe en el chat de cálculo', 'send_message', {}, false);
  assert.equal(r.type, 'clarify');
});

test('calificar pide estrellas y luego propone la reseña', async () => {
  const session = { ...sessionFixture('s1'), status: 'COMPLETED' };
  const { deps } = fakeDeps({ sessions: [session] });
  let r = await plan(deps, 'quiero calificar la tutoría de cálculo', 'review_session', {}, false);
  assert.equal(r.type, 'clarify');
  if (r.type !== 'clarify') return;
  r = await plan(deps, '4', 'review_session', r.slots, true);
  assert.equal(r.type, 'proposal');
  if (r.type === 'proposal') assert.equal(r.proposal.args.rating, 4);
});

test('pagar propone la tarjeta de checkout sin cobrar ni apartar cupo', async () => {
  const offer = {
    id: 'o1', type: 'OFFER', authorId: 'ana', title: 'Clase de cálculo', subject: CALC, subjectId: CALC.id,
    price: 20000, capacity: 3, acceptedCount: 0, author: ANA,
    startsAt: new Date(2026, 11, 10, 15, 0).toISOString(),
  };
  const { deps } = fakeDeps({ offers: [offer] });
  const r = await plan(deps, 'pagar mi cupo de cálculo', 'pay', {}, false);
  assert.equal(r.type, 'proposal');
  if (r.type === 'proposal') {
    assert.equal(r.proposal.action, 'pay_offer');
    assert.equal(r.proposal.card.checkout, true);
    assert.equal(r.proposal.card.amount, 20000);
  }
});

test('las acciones que la demo no tiene lo dicen claro, sin fingir un resultado', async () => {
  const { deps } = fakeDeps({ sessions: [sessionFixture('s1')] });
  for (const intent of ['give_up_seat', 'reschedule', 'confirm_session']) {
    const r = await plan(deps, 'lo que sea', intent, {}, false);
    assert.equal(r.type, 'message');
    if (r.type === 'message') assert.match(r.message, /servidor real/);
  }
});

test('un dato dicho en una frase anterior no se pierde cuando falta otro', async () => {
  const { deps } = fakeDeps({ isTutor: true });
  let r = await plan(deps, 'publica una clase de cálculo mañana a las 3 de la tarde por 1 hora virtual', 'publish_offer', {}, false);
  assert.equal(r.type, 'clarify');  // falta el precio
  if (r.type !== 'clarify') return;
  assert.equal(r.slots.modality, 'VIRTUAL');  // la modalidad ya quedó
  r = await plan(deps, '20 mil', 'publish_offer', r.slots, true);
  assert.equal(r.type, 'proposal');
  if (r.type === 'proposal') assert.equal(r.proposal.args.modality, 'VIRTUAL');
});
