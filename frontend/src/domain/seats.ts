import type { PostView, ResponseStatus } from './types';

/**
 * ¿Puedo entregar mi cupo o liberar mi reserva en esta clase? Refleja `leave_offer` en backend/tutoring/scheduling.py:
 * solo ofertas, solo antes de que empiece la clase, y solo si la postulación todavía ocupa un cupo.
 */
export function canGiveUpSeat(post: Pick<PostView, 'type' | 'startsAt'>, status: ResponseStatus, now: Date): boolean {
  if (post.type !== 'OFFER') return false;
  if (new Date(post.startsAt) <= now) return false;
  return status === 'ACCEPTED' || status === 'AWAITING_PAYMENT';
}

/**
 * Textos de la acción. Ningún texto promete una devolución automática: si la persona ya pagó,
 * la administración revisa la devolución (el sistema nunca devuelve dinero por su cuenta).
 */
export function giveUpSeatCopy(status: ResponseStatus): { action: string; explain: string; confirm: string } {
  if (status === 'AWAITING_PAYMENT') {
    return {
      action: 'Liberar mi cupo apartado',
      explain: 'Tu cupo volverá a estar libre y no tendrás que pagar. Si hay alguien en la fila, pasa a esa persona.',
      confirm: 'Sí, liberar mi cupo',
    };
  }
  return {
    action: 'No puedo ir: entregar mi cupo',
    explain: 'Tu cupo pasa a la siguiente persona de la fila. Si ya pagaste, la administración revisará la devolución; no es automática.',
    confirm: 'Sí, entregar mi cupo',
  };
}
