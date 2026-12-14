/**
 * Acciones de la pantalla de reembolsos. La administración devuelve el dinero por fuera de la plataforma
 * (panel de Wompi o transferencia) y luego lo marca como devuelto. Espejo de backend/payments/services.py
 * (`mark_refunded_manually`): REFUNDED es terminal y ninguna acción lo vuelve a abrir.
 */

/** Qué puede hacer la administración con un reembolso según su estado. */
export function refundActions(refundStatus: string): { canMarkByHand: boolean } {
  return { canMarkByHand: refundStatus === 'PENDING' || refundStatus === 'PROCESSING' };
}
