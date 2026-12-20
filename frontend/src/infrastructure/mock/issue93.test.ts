/**
 * Issue #93 en el adaptador en memoria (la demo sin servidor): apelación de asistencia, cancelación al desactivar o
 * rechazar un tutor, edición de publicaciones con bloqueos y exportación de datos. Las reglas son las mismas que
 * en el servidor; si una cambia allá, esto debe cambiar también.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import type { StoredAccount, StoredAttendance } from './seed.ts';
import { createMockContext, type MockContext } from './mockContext.ts';
import { createSessionsMock } from './sessions.ts';
import { createAdminMock } from './admin.ts';
import { createPostsMock } from './posts.ts';
import { createProfilesMock } from './profiles.ts';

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
  const person = (id: string, name: string, extra: Record<string, unknown> = {}) => {
    db.accounts.push({
      id, fullName: name, institutionalEmail: `${id}@unal.edu.co`, faculty: 'Ingeniería', program: 'Sistemas',
      semester: 5, phone: '', activeRole: 'LEARNER', isAdmin: false, interestCategoryIds: [], dataConsent: true,
      tutorProfile: null, ...extra,
    } as unknown as StoredAccount);
  };
  person('tutor', 'Tutora Uno', { activeRole: 'TUTOR', tutorProfile: { active: true, approvalStatus: 'APPROVED', bio: 'Bio', subjectIds: [subject.id], availability: [] } });
  person('ana', 'Ana Pérez');
  person('beto', 'Beto Gómez');
  person('admin', 'Administración', { isAdmin: true, isLocalAdmin: true });
  db.currentAccountId = 'admin';

  const post = (id: string, startsIn: number, extra: Record<string, unknown> = {}) => {
    const starts = Date.now() + startsIn;
    db.posts.push({
      id, authorId: 'tutor', type: 'OFFER', subjectId: subject.id, title: 'Clase de cálculo', description: '',
      modality: 'VIRTUAL', price: 20000, capacity: 3, startsAt: new Date(starts).toISOString(),
      endsAt: new Date(starts + HOUR).toISOString(), status: 'OPEN', publishedAt: ctx.now(), ...extra,
    } as never);
  };
  const session = (id: string, postId: string, learner: string, status = 'SCHEDULED') => {
    db.sessions.push({
      id, postId, status, createdAt: ctx.now(),
      participants: [{ accountId: 'tutor', role: 'TUTOR' }, { accountId: learner, role: 'LEARNER' }],
    } as never);
  };
  return { ctx, db, post, session, subject };
}

const as = (ctx: MockContext, id: string) => { ctx.db.currentAccountId = id; };

test('desactivar a un tutor cancela sus tutorías futuras y no toca las ya empezadas', () => {
  const w = world();
  w.post('p-future', 3 * DAY);
  w.post('p-started', -HOUR / 2);
  w.session('s-future', 'p-future', 'ana');
  w.session('s-started', 'p-started', 'beto');
  as(w.ctx, 'admin');
  return createAdminMock(w.ctx).setAccountActive('tutor', false).then((row) => {
    assert.equal(row.cancelledSessions, 1);
    assert.equal(w.db.sessions.find((s) => s.id === 's-future')!.status, 'CANCELLED');
    assert.equal(w.db.sessions.find((s) => s.id === 's-started')!.status, 'SCHEDULED');
  });
});

test('rechazar a un tutor cancela sus tutorías futuras como tutor, pero no las que tiene como aprendiz', () => {
  const w = world();
  w.post('p1', 3 * DAY);
  w.session('s1', 'p1', 'ana');
  w.post('p2', 4 * DAY, { authorId: 'beto' });
  w.db.sessions.push({ id: 's2', postId: 'p2', status: 'SCHEDULED', createdAt: w.ctx.now(),
    participants: [{ accountId: 'beto', role: 'TUTOR' }, { accountId: 'tutor', role: 'LEARNER' }] } as never);
  as(w.ctx, 'admin');
  return createAdminMock(w.ctx).reviewTutor('tutor', { approve: false, reason: 'Perfil incompleto de prueba' }).then((row) => {
    assert.equal(row.cancelledSessions, 1);
    assert.equal(w.db.sessions.find((s) => s.id === 's1')!.status, 'CANCELLED');
    assert.equal(w.db.sessions.find((s) => s.id === 's2')!.status, 'SCHEDULED');
  });
});

test('la apelación: una vez, solo la persona marcada, con texto corto o largo rechazado, y el conteo RF-34 cambia', async () => {
  const w = world();
  const sessions = createSessionsMock(w.ctx);
  const admin = createAdminMock(w.ctx);
  // Tres tutorías ya pasadas, con la marca «no asistió» hecha hace 6, 5 y 4 días (dentro de la ventana de 7).
  for (const [i, markedDaysAgo] of [[1, 6], [2, 5], [3, 4]] as const) {
    w.post(`pa${i}`, -2 * DAY + i * HOUR);
    w.session(`sa${i}`, `pa${i}`, 'ana');
    w.db.attendance!.push({ sessionId: `sa${i}`, reporterId: 'tutor', attendeeId: 'ana', attended: false,
      createdAt: new Date(Date.now() - markedDaysAgo * DAY).toISOString() } as StoredAttendance);
  }
  const key = (i: number) => `sa${i}|tutor|ana`;
  const standing = () => w.ctx.standing('ana');

  as(w.ctx, 'ana');
  assert.equal(standing().absences, 3);
  await assert.rejects(sessions.appealAbsence('beto', key(1), 'Texto de prueba suficiente'), /Solo puedes apelar/);
  await assert.rejects(sessions.appealAbsence('ana', key(1), 'corto'), /caracteres/);
  await sessions.appealAbsence('ana', key(1), '  Estuve en la clase, la cámara falló.  ');
  await assert.rejects(sessions.appealAbsence('ana', key(1), 'Otra vez con más detalle aquí.'), /Ya apelaste/);
  assert.equal(standing().absences, 2, 'con la apelación en revisión la marca no cuenta');
  assert.equal(standing().blockedUntil, null);

  as(w.ctx, 'admin');
  await assert.rejects(admin.resolveAttendanceAppeal(key(1), { uphold: true, note: 'no' }), /mínimo 5/);
  await admin.resolveAttendanceAppeal(key(1), { uphold: true, note: 'El registro no lo confirma.' });
  assert.equal(standing().absences, 3, 'mantenida: vuelve a contar');

  await sessions.appealAbsence('ana', key(2), 'La clase sí fue virtual y estuve conectada.');
  await admin.resolveAttendanceAppeal(key(2), { uphold: false, note: 'La cámara del tutor lo confirma.' });
  assert.equal(standing().absences, 2, 'retirada: no cuenta');
});

test('una marca fuera de los 7 días no se puede apelar', async () => {
  const w = world();
  const sessions = createSessionsMock(w.ctx);
  w.post('px', -2 * DAY);
  w.session('sx', 'px', 'ana');
  w.db.attendance!.push({ sessionId: 'sx', reporterId: 'tutor', attendeeId: 'ana', attended: false,
    createdAt: new Date(Date.now() - 8 * DAY).toISOString() } as StoredAttendance);
  as(w.ctx, 'ana');
  await assert.rejects(sessions.appealAbsence('ana', 'sx|tutor|ana', 'Texto de prueba suficiente'), /7 días/);
});

test('publicación: sin inscritos se puede cambiar el precio; con inscritos, el precio queda bloqueado con explicación', async () => {
  const w = world();
  w.post('pe', 3 * DAY);
  const posts = createPostsMock(w.ctx);
  as(w.ctx, 'tutor');
  const updated = await posts.update('tutor', 'pe', { price: 25000, title: 'Cálculo II' });
  assert.equal(updated.price, 25000);
  assert.equal(updated.title, 'Cálculo II');

  w.db.responses.push({ id: 'r1', postId: 'pe', responderId: 'ana', status: 'ACCEPTED', message: '', createdAt: w.ctx.now() } as never);
  await assert.rejects(posts.update('tutor', 'pe', { price: 30000 }), (e: Error & { code?: string }) => {
    assert.equal(e.code, 'LOCKED');
    assert.match(e.message, /no se puede cambiar el precio/);
    return true;
  });
  // El título sigue libre aunque haya inscritos.
  assert.equal((await posts.update('tutor', 'pe', { title: 'Cálculo III' })).title, 'Cálculo III');
  // Mismo valor no es un cambio.
  await posts.update('tutor', 'pe', { price: 25000 });
});

test('publicación: solo el autor la edita', async () => {
  const w = world();
  w.post('pf', 3 * DAY);
  const posts = createPostsMock(w.ctx);
  as(w.ctx, 'ana');
  await assert.rejects(posts.update('ana', 'pf', { title: 'Mía ahora' }), /Solo quien publicó/);
});

test('exportación: el archivo trae mis tutorías y no el correo de otras personas', async () => {
  const w = world();
  w.post('pg', 3 * DAY);
  w.session('sg', 'pg', 'ana');
  as(w.ctx, 'ana');
  const profiles = createProfilesMock(w.ctx);
  const text = await (await profiles.exportMyData('json')).text();
  const data = JSON.parse(text) as { cuenta: { correo_institucional: string }; tutorias: { contraparte: string }[] };
  assert.equal(data.cuenta.correo_institucional, 'ana@unal.edu.co');
  assert.equal(data.tutorias[0]!.contraparte, 'Tutora Uno');
  assert.doesNotMatch(text, /tutor@unal\.edu\.co/);
  const csv = await (await profiles.exportMyData('csv')).text();
  assert.match(csv, /\[Tutorías\]/);
});
