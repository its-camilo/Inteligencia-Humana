import { useRepositories } from '@/application/RepositoriesContext';
import { useAction } from '@/application/useAsync';
import type { ID } from '@/domain/types';
import { isSafeCheckoutUrl, rememberPayingReservation } from '@/ui/lib/payments';

/**
 * Lleva a pagar un cupo apartado: pide el checkout de la reserva y redirige a Wompi (o a la página de
 * resultado en la demo). Devuelve false si no se pudo; `error` dice por qué.
 */
export function useReservationCheckout() {
  const { payments } = useRepositories();
  const checkout = useAction(payments.checkoutReservation);

  const go = async (responseId: ID): Promise<boolean> => {
    const r = await checkout.run(responseId);
    if (!r.ok) return false;
    if (!isSafeCheckoutUrl(r.value.checkoutUrl)) return false; // el servidor siempre manda https; si no, no salimos
    rememberPayingReservation(responseId);
    window.location.assign(r.value.checkoutUrl);
    return true;
  };

  return { go, pending: checkout.pending, error: checkout.error, clearError: checkout.clearError };
}
