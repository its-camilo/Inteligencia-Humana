/**
 * Agenda y pagos de cupos en el adaptador en memoria (demo sin cobro real).
 *
 * Regla nueva (igual que backend/tutoring/services.py): no se aparta cupo. O se paga y se confirma,
 * o no se recibe nada. El cupo se confirma solo cuando el pago se aprueba, revisando la capacidad en
 * ese momento. Si ya no hay cupo (o hay cruce de horario), el pago queda por devolución del administrador
 * (REFUND_PENDING) y no se agenda nada. Precio 0 se confirma sin pago.
 * En la demo, el "pago" se aprueba al volver de la página de resultado (`demo=1`). No se cobra nada.
 */
import type { ID, Post, PostResponse, TutoringSession } from '@/domain/types';
import { DomainError, overlaps } from '../../domain/rules.ts';
import type { MockContext } from './mockContext';

type Ctx = Pick<MockContext, 'db' | 'save' | 'nextId' | 'now' | 'getPost' | 'account'>;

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

/** Cupos ocupados de una oferta: solo aprendices ya agendados (nada se aparta). */
export function seatsTaken(ctx: Ctx, post: Post): number {
  return ctx.db.sessions
    .filter((s) => s.postId === post.id && s.status === 'SCHEDULED')
    .reduce((n, s) => n + s.participants.filter((p) => p.role === 'LEARNER').length, 0);
}

/** ¿Hay cupo libre en la oferta en este momento? */
export function hasFreeSeat(ctx: Ctx, post: Post): boolean {
  return seatsTaken(ctx, post) < post.capacity;
}

/** BR-10: ¿la persona ya tiene una tutoría agendada que se cruza con este horario? */
export function scheduleBusy(ctx: Ctx, accountId: ID, slot: Post): boolean {
  return ctx.db.sessions.some((s) => {
    if (s.status !== 'SCHEDULED') return false;
    if (!s.participants.some((pp) => pp.accountId === accountId)) return false;
    const other = ctx.getPost(s.postId);
    return other.id !== slot.id && overlaps(other, slot);
  });
}

/**
 * Confirma el cupo tras el pago aprobado (o con precio 0): agenda a las dos personas y, en una
 * solicitud abierta, descarta las demás postulaciones. Mismo resultado que el backend.
 */
export function confirmSeat(ctx: Ctx, r: PostResponse): void {
  const { db, now } = ctx;
  const post = ctx.getPost(r.postId);
  const session = sessionFor(ctx, post);
  if (post.type === 'OFFER') {
    r.status = 'ACCEPTED';
    r.respondedAt = now();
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
  session.participants = [
    { accountId: r.responderId, role: 'TUTOR' },
    { accountId: post.authorId, role: 'LEARNER' },
  ];
  post.status = 'FULL';
}

/** Quién paga una publicación con precio: en una oferta, quien toma el cupo; en una solicitud, quien la pidió. */
export function learnerOf(post: Post, r: PostResponse | null): ID {
  if (post.type === 'OFFER') return r ? r.responderId : '';
  return post.authorId;
}

export function findResponse(ctx: Ctx, responseId: ID): PostResponse {
  const r = ctx.db.responses.find((x) => x.id === responseId);
  if (!r) throw new DomainError('NOT_FOUND', 'Esa postulación ya no existe.');
  return r;
}
