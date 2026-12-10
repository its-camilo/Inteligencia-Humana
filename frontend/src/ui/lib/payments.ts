import type { PaymentState } from '@/domain/types';

const KEY = 'ih-pago-sesion';

/**
 * Wompi devuelve a la persona a una sola dirección, sin decir de qué tutoría venía.
 * Antes de salir se guarda cuál era para mostrar su resultado al volver.
 */
export const rememberPaying = (sessionId: string) => {
  try { sessionStorage.setItem(KEY, sessionId); } catch { /* sin almacenamiento: se muestra el resultado general */ }
};
export const recallPaying = (): string | null => {
  try { return sessionStorage.getItem(KEY); } catch { return null; }
};
export const forgetPaying = () => {
  try { sessionStorage.removeItem(KEY); } catch { /* noop */ }
};

/** Solo se sale hacia direcciones https que dio el servidor. */
export const isSafeCheckoutUrl = (url: string): boolean => {
  try { return new URL(url).protocol === 'https:'; } catch { return false; }
};

export const paymentLabel: Record<PaymentState, string> = {
  NOT_PAID: 'Sin pagar',
  PENDING: 'Pago en proceso',
  PAID: 'Pagado',
  DECLINED: 'El pago no se aprobó',
  REFUND_PENDING: 'Te estamos devolviendo tu dinero',
  REFUNDED: 'Dinero devuelto',
};
