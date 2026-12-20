import { cancelWindowOpen } from './rules.ts';
import type { PostView, ResponseStatus } from './types';

/**
 * ¿Puedo entregar mi cupo en esta clase? Refleja `leave_offer` en backend/tutoring/scheduling.py:
 * solo ofertas, solo antes de que empiece la clase, y solo si la inscripción todavía ocupa un cupo confirmado.
 */
export function canGiveUpSeat(post: Pick<PostView, 'type' | 'startsAt'>, status: ResponseStatus, now: Date): boolean {
  if (post.type !== 'OFFER') return false;
  if (!cancelWindowOpen(post, now).ok) return false;
  return status === 'ACCEPTED';
}

/**
 * Textos de la acción. Ningún texto promete una devolución automática: si la persona ya pagó,
 * la administración revisa la devolución (el sistema nunca devuelve dinero por su cuenta).
 */
export function giveUpSeatCopy(): { action: string; explain: string; confirm: string } {
  return {
    action: 'No puedo ir: entregar mi cupo',
    explain: 'Tu cupo pasa a la siguiente persona de la fila. Si ya pagaste, la administración revisará la devolución; no es automática.',
    confirm: 'Sí, entregar mi cupo',
  };
}

/**
 * Nota de la confirmación cuando la tutoría está en Google Calendar: al entregar el cupo se quita de ahí.
 * Sin permiso vigente no se abre la ventana de Google: queda pendiente hasta reconectar.
 */
export function giveUpCalendarNote(state: { inCalendar: boolean; hasAccess: boolean }): string | null {
  if (!state.inCalendar) return null;
  return state.hasAccess
    ? 'También se quitará de tu Google Calendar.'
    : 'Se quitará de tu Google Calendar al reconectarlo.';
}
