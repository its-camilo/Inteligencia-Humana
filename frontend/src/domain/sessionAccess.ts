/**
 * Qué puede usar quien ve una tutoría. Una tutoría con precio que el aprendiz real aún no pagó no da
 * calendario, chat ni reprogramación. El backend marca `paymentRequired` (ver backend/payments/guard.py);
 * aquí solo se lee esa marca.
 */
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
