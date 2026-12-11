import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, type ActionResult } from '@/application/useAsync';
import type { CheckoutLink, ID } from '@/domain/types';
import { isSafeCheckoutUrl, rememberPayingPost } from '@/ui/lib/payments';

/**
 * Lleva a pagar una publicación con precio: pide el checkout (de oferta o de solicitud) y redirige a
 * Wompi (o a la página de resultado en la demo). No aparta cupo: el cupo se confirma al aprobarse el pago.
 * Devuelve false si no se pudo; `error` dice por qué.
 */
export function usePostCheckout() {
  const { payments } = useRepositories();
  const offer = useAction(payments.checkoutOffer);
  const request = useAction(payments.checkoutRequest);

  const go = async (postId: ID, result: ActionResult<CheckoutLink>): Promise<boolean> => {
    if (!result.ok) return false;
    if (!isSafeCheckoutUrl(result.value.checkoutUrl)) return false; // el servidor siempre manda https; si no, no salimos
    rememberPayingPost(postId);
    window.location.assign(result.value.checkoutUrl);
    return true;
  };

  /** Oferta con precio: tomar el cupo pagando. */
  const payOffer = async (postId: ID) => go(postId, await offer.run(postId));
  /** Solicitud con precio: pagar la postulación elegida o aceptada. `postId` es la publicación de esa postulación. */
  const payRequest = async (postId: ID, responseId: ID) => go(postId, await request.run(responseId));

  const pending = offer.pending || request.pending;
  const error = offer.error ?? request.error;
  const clearError = () => { offer.clearError(); request.clearError(); };

  return { payOffer, payRequest, pending, error, clearError };
}
