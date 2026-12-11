/**
 * Qué puede usar quien ve una tutoría. Una tutoría con precio que el aprendiz real aún no pagó no da
 * calendario, chat ni reprogramación. El backend marca `paymentRequired` (ver backend/payments/guard.py);
 * aquí solo se lee esa marca.
 */
import { cancelWindowOpen } from './rules.ts';
import type { SessionView } from './types';

export interface SessionAccess {
  calendar: boolean;
  chat: boolean;
  reschedule: boolean;
}

export function sessionAccess(session: Pick<SessionView, 'paymentRequired'>): SessionAccess {
  const open = session.paymentRequired !== true;
  return { calendar: open, chat: open, reschedule: open };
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
