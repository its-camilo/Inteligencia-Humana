import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import type { SessionView } from '@/domain/types';
import s from './Payout.module.css';

/**
 * Aviso para quien recibió una tutoría paga: su opinión es la reseña de abajo, y es lo que
 * desbloquea el pago del tutor. Sin pago o sin requisito, no muestra nada.
 */
export function LearnerPayoutNote({ session }: { session: SessionView }) {
  const { payouts } = useRepositories();
  const view = useAsync(() => payouts.learnerView(session.id), [payouts, session.id]);
  if (session.post.price <= 0 || session.status !== 'COMPLETED' || !view.data?.paid || !view.data.opinion.required) return null;
  return (
    <p className={s.note}>
      {view.data.opinion.done
        ? 'Gracias. Tu opinión ya llegó y cuenta para el pago del tutor.'
        : 'Tu opinión es necesaria para que se pague al tutor. Déjala con la reseña de abajo.'}
    </p>
  );
}
