/**
 * Qué puede usar quien ve una tutoría. Una tutoría con precio que el aprendiz real aún no pagó no da
 * calendario ni chat. El backend marca `paymentRequired` (ver backend/payments/guard.py);
 * aquí solo se lee esa marca.
 */
import { cancelWindowOpen } from './rules.ts';
import type { SessionView } from './types';

export interface SessionAccess {
  calendar: boolean;
  chat: boolean;
}

export function sessionAccess(session: Pick<SessionView, 'paymentRequired'>): SessionAccess {
  const open = session.paymentRequired !== true;
  return { calendar: open, chat: open };
}

/** Solo las tutorías que pueden ir al calendario. La sincronización automática no toca las demás. */
export function calendarSyncable<T extends Pick<SessionView, 'paymentRequired'>>(sessions: T[]): T[] {
  return sessions.filter((s) => sessionAccess(s).calendar);
}

/**
 * Quién puede cancelar la tutoría entera. Espejo de backend/tutoring/services.py (can_cancel_session):
 * solo antes de que empiece; en una clase grupal (más de un cupo), solo el tutor o quien publicó.
 * El aprendiz de una clase grupal que no puede asistir entrega su cupo.
 */
export function canCancelSession(session: Pick<SessionView, 'status' | 'myRole' | 'post'>, accountId: string, nowMs: number): boolean {
  if (session.status !== 'SCHEDULED') return false;
  if (!cancelWindowOpen(session.post, new Date(nowMs)).ok) return false;
  if (session.post.capacity <= 1) return true;
  return session.myRole === 'TUTOR' || session.post.authorId === accountId;
}

/** La tutoría está pasando ahora: ya empezó, no ha terminado y sigue programada. */
export function isInProgress(session: Pick<SessionView, 'status'> & { post: { startsAt: string; endsAt: string } },
  now: Date = new Date()): boolean {
  const t = now.getTime();
  return session.status === 'SCHEDULED' && Date.parse(session.post.startsAt) <= t && t < Date.parse(session.post.endsAt);
}

type Reviewable = Pick<SessionView, 'status' | 'myRole' | 'myAttendance' | 'myReview'> & { post: { endsAt: string } };

/** Puede calificar al tutor: aprendiz de una tutoría realizada a la que no quedó registrado como ausente (HU-21). */
export function canReview(session: Omit<Reviewable, 'myReview' | 'post'>): boolean {
  return session.status === 'COMPLETED' && session.myRole === 'LEARNER' && session.myAttendance !== false;
}

/** Días después del fin en que se recuerda calificar. Más tarde se puede calificar igual, pero ya no se insiste. */
export const REVIEW_REMINDER_DAYS = 30;

/** Tutorías recientes que la persona puede calificar y aún no calificó. */
export function pendingReviews<T extends Reviewable>(sessions: T[], now: Date = new Date()): T[] {
  const since = now.getTime() - REVIEW_REMINDER_DAYS * 86_400_000;
  return sessions.filter((x) => canReview(x) && !x.myReview && Date.parse(x.post.endsAt) >= since);
}
