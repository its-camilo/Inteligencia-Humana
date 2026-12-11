import type { PaymentState } from '@/domain/types';

const KEY = 'ih-pago-sesion';

/**
 * Wompi devuelve a la persona a una sola dirección, sin decir de qué tutoría o publicación venía.
 * Antes de salir se guarda cuál era para mostrar su resultado al volver.
 * Una tutoría ya agendada se guarda como su id; una publicación con precio (oferta o solicitud), como `p:<id>`.
 */
export const rememberPaying = (sessionId: string) => {
  try { sessionStorage.setItem(KEY, sessionId); } catch { /* sin almacenamiento: se muestra el resultado general */ }
};
export const rememberPayingPost = (postId: string) => rememberPaying(`p:${postId}`);
export const recallPaying = (): string | null => {
  try { return sessionStorage.getItem(KEY); } catch { return null; }
};
export const forgetPaying = () => {
  try { sessionStorage.removeItem(KEY); } catch { /* noop */ }
};

/** Qué guardó `rememberPaying`: una tutoría agendada (id) o una publicación con precio (`p:<id>`). */
export type PayingTarget = { kind: 'session' | 'post'; id: string };
export const parsePaying = (raw: string | null): PayingTarget | null => {
  if (!raw) return null;
  return raw.startsWith('p:') ? { kind: 'post', id: raw.slice(2) } : { kind: 'session', id: raw };
};

/**
 * Solo se sale hacia direcciones que dio el servidor: https (checkout de Wompi) o una ruta de esta misma
 * app (la demo sin cobro). Cualquier otra cosa se descarta.
 */
export const isSafeCheckoutUrl = (url: string): boolean => {
  if (url.startsWith('/') && !url.startsWith('//')) return true;
  try { return new URL(url).protocol === 'https:'; } catch { return false; }
};

export const paymentLabel: Record<PaymentState, string> = {
  NOT_PAID: 'Sin pagar',
  PENDING: 'Pago en proceso',
  PAID: 'Pagado',
  DECLINED: 'El pago no se aprobó',
  REFUND_PENDING: 'Devolución en revisión de la administración',
  REFUNDED: 'Dinero devuelto',
};
