/**
 * Reservas de cupo en el adaptador en memoria (demo sin cobro real).
 *
 * Refleja las reglas del backend (backend/tutoring/services.py): con precio, el cupo se aparta 30 min
 * mientras se paga; sin pago a tiempo vence; la tutoría solo se agenda al aprobarse el pago.
 * En la demo, el "pago" se aprueba al volver de la página de resultado (`demo=1`). No se cobra nada.
 */
import type { ID, Post, PostResponse, TutoringSession } from '@/domain/types';
import { DomainError, overlaps } from '@/domain/rules';
import type { MockContext } from './mockContext';

/** Mismo plazo que RESERVATION_TTL en el backend. */
export const RESERVATION_MINUTES = 30;

type Ctx = Pick<MockContext, 'db' | 'save' | 'nextId' | 'now' | 'getPost' | 'account'>;

const isLive = (r: PostResponse, nowMs: number) =>
  r.status === 'AWAITING_PAYMENT' && !!r.paymentDueAt && new Date(r.paymentDueAt).getTime() > nowMs;

/** Sesión programada de la publicación (se crea la primera vez que alguien queda agendado). */
export function sessionFor(ctx: Ctx, post: Post): TutoringSession {
  const { db, nextId, now } = ctx;
  let s = db.sessions.find((x) => x.postId === post.id && x.status === 'SCHEDULED');
  if (!s) {
    s = {
      id: nextId('ts'), postId: post.id, status: 'SCHEDULED', createdAt: now(),
      placeOrLink: post.modality === 'IN_PERSON' ? post.place : 'Enlace por definir',
      participants: [],
    };
    db.sessions.push(s);
  }
  return s;
}

/** Cupos ocupados de una oferta: aprendices agendados más reservas vigentes. */
export function seatsTaken(ctx: Ctx, post: Post): number {
  const learners = ctx.db.sessions
    .filter((s) => s.postId === post.id && s.status === 'SCHEDULED')
    .reduce((n, s) => n + s.participants.filter((p) => p.role === 'LEARNER').length, 0);
  const nowMs = Date.now();
  const live = ctx.db.responses.filter((r) => r.postId === post.id && isLive(r, nowMs)).length;
  return learners + live;
}

/** BR-10 en la demo: una reserva vigente también ocupa el horario de quien paga o de quien enseña. */
export function reservedBusy(ctx: Ctx, accountId: ID, slot: Post): boolean {
  const nowMs = Date.now();
  return ctx.db.responses.some((r) => {
    if (!isLive(r, nowMs)) return false;
    const other = ctx.getPost(r.postId);
    if (other.id === slot.id) return false;
    const involved = r.responderId === accountId || other.authorId === accountId;
    return involved && overlaps(other, slot);
  });
}

/** Pone en espera de pago la respuesta (sin tutoría todavía). */
export function hold(ctx: Ctx, r: PostResponse, post: Post): void {
  const due = Math.min(Date.now() + RESERVATION_MINUTES * 60_000, new Date(post.startsAt).getTime());
  r.status = 'AWAITING_PAYMENT';
  r.paymentDueAt = new Date(due).toISOString();
  r.respondedAt = ctx.now();
}

/**
 * Libera las reservas vencidas: el cupo vuelve a estar libre. Una solicitud abierta vuelve a dejar
 * al tutor como postulación pendiente; una oferta o una solicitud directa pasa a "reserva vencida".
 */
export function expireReservations(ctx: Ctx): void {
  const nowMs = Date.now();
  let changed = false;
  ctx.db.responses.forEach((r) => {
    if (r.status !== 'AWAITING_PAYMENT' || isLive(r, nowMs)) return;
    const post = ctx.getPost(r.postId);
    const openRequest = post.type === 'REQUEST' && !post.targetTutorId;
    r.status = openRequest ? 'PENDING' : 'RELEASED';
    delete r.paymentDueAt;
    changed = true;
  });
  if (changed) ctx.save();
}

/**
 * Confirma el cupo tras el pago aprobado: agenda a las dos personas y, en una solicitud, descarta a las demás.
 * Mismo resultado que `confirm_paid_reservation` en el backend.
 */
export function activateReservation(ctx: Ctx, r: PostResponse): void {
  const { db, now } = ctx;
  const post = ctx.getPost(r.postId);
  const session = sessionFor(ctx, post);
  if (post.type === 'OFFER') {
    r.status = 'ACCEPTED';
    r.respondedAt = now();
    delete r.paymentDueAt;
    if (!session.participants.some((p) => p.role === 'TUTOR')) session.participants.push({ accountId: post.authorId, role: 'TUTOR' });
    session.participants.push({ accountId: r.responderId, role: 'LEARNER' });
    const taken = session.participants.filter((p) => p.role === 'LEARNER').length;
    if (taken >= post.capacity) post.status = 'FULL';
    return;
  }
  // Solicitud (abierta o directa): el aprendiz queda con el tutor elegido.
  if (!post.targetTutorId) {
    db.responses.filter((x) => x.postId === post.id && x.status === 'PENDING' && x.id !== r.id)
      .forEach((x) => { x.status = 'REJECTED'; x.respondedAt = now(); });
  }
  r.status = 'ACCEPTED';
  r.respondedAt = now();
  delete r.paymentDueAt;
  session.participants = [
    { accountId: r.responderId, role: 'TUTOR' },
    { accountId: post.authorId, role: 'LEARNER' },
  ];
  post.status = 'FULL';
}

/** Quién paga una reserva: en una oferta, quien tomó el cupo; en una solicitud, quien la pidió. */
export function learnerOf(post: Post, r: PostResponse): ID {
  return post.type === 'OFFER' ? r.responderId : post.authorId;
}

export function findResponse(ctx: Ctx, responseId: ID): PostResponse {
  const r = ctx.db.responses.find((x) => x.id === responseId);
  if (!r) throw new DomainError('NOT_FOUND', 'Esa reserva ya no existe.');
  return r;
}
