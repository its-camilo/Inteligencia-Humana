import { Link, useNavigate } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction, useAsync } from '@/application/useAsync';
import { applyWindowOpen, cancelWindowOpen } from '@/domain/rules';
import type { PostView } from '@/domain/types';
import { Button, Notice } from '@/ui/components/controls';
import { usePostCheckout } from '@/ui/hooks/usePostCheckout';
import { firstName, formatCOP } from '@/ui/lib/format';
import { Conditions } from './Conditions';
import s from '../PostDetailPage.module.css';

/** Solicitud directa (HU-08, HU-10): quien pide espera; el tutor acepta o rechaza. Con precio, el aprendiz paga para agendar. */
export function DirectRequestPanel({ post, onChange }: { post: PostView; onChange(): void }) {
  const { account } = useSession();
  const { posts, profiles } = useRepositories();
  const tutor = useAsync(() => profiles.publicAccount(post.targetTutorId!), [profiles, post.targetTutorId]);
  const answer = useAction(posts.answer);
  const cancel = useAction(posts.cancel);
  const payment = usePostCheckout();
  const navigate = useNavigate();
  const isTutor = account?.id === post.targetTutorId;
  // El autor necesita la postulación del tutor para pagarla cuando la clase tiene precio.
  const responses = useAsync(
    () => (account ? posts.responses(account.id, post.id) : Promise.resolve([])),
    [posts, post.id, account?.id],
  );
  if (!account) return null;

  const tutorName = tutor.data ? firstName(tutor.data.fullName) : 'El tutor';
  const learner = firstName(post.author.fullName);
  // Con precio, el tutor acepta y su respuesta queda pendiente hasta que el aprendiz pague (la tutoría aún no se agenda).
  const tutorAccepted = responses.data?.find((r) => r.responderId === post.targetTutorId && r.status === 'PENDING');
  const needsPayment = post.status === 'OPEN' && post.price > 0 && !!tutorAccepted;
  const apply = applyWindowOpen(post);
  const cancelWindow = cancelWindowOpen(post);

  const title = post.status === 'FULL' ? 'Tutoría agendada'
    : post.status === 'DECLINED' ? (isTutor ? 'Rechazaste esta solicitud' : `${tutorName} no puede esta vez`)
    : needsPayment ? (isTutor ? `${learner} debe pagar para agendar` : `${tutorName} aceptó: paga para agendar`)
    : post.status === 'OPEN' ? (isTutor ? `${learner} te pide una tutoría` : `Esperando a ${tutorName}`)
    : 'Esta solicitud ya no está activa';

  return (
    <div className={s.panelBody}>
      <h2 className={s.panelTitle}>{title}</h2>
      {post.status === 'OPEN' && !isTutor && !needsPayment ? (
        <p className={s.muted}>{tutorName} verá tu solicitud en Mis tutorías y podrá aceptarla o rechazarla.</p>
      ) : null}
      {post.status === 'DECLINED' && !isTutor ? (
        <p className={s.muted}>Puedes buscar <Link to="/tutores">otro tutor</Link> o publicar la solicitud en la cartelera.</p>
      ) : null}
      {post.status === 'FULL' ? (
        <p className={s.muted}>En <Link to="/mis-tutorias">Mis tutorías</Link> la verás y se agregará sola a tu Google Calendar (calendario Tutorias) si diste permiso.</p>
      ) : null}
      <Conditions post={post} />
      {answer.error ? <Notice tone="error">{answer.error}</Notice> : null}
      {payment.error ? <Notice tone="error">{payment.error}</Notice> : null}

      {needsPayment && !isTutor ? (
        <>
          <p className={s.muted}>Pagas {formatCOP(post.price)} en Wompi. La tutoría se agenda cuando el pago se aprueba.</p>
          <Button tone="primary" disabled={payment.pending} onClick={() => payment.payRequest(post.id, tutorAccepted!.id)}>
            {payment.pending ? 'Abriendo el pago…' : `Pagar ${formatCOP(post.price)}`}
          </Button>
        </>
      ) : null}
      {needsPayment && isTutor ? (
        <p className={s.muted}>Aceptaste. La tutoría se agenda cuando {learner} pague {formatCOP(post.price)}.</p>
      ) : null}

      {post.status === 'OPEN' && isTutor && !needsPayment ? (
        apply.ok ? (
          <div className={s.row}>
            <Button tone="primary" disabled={answer.pending}
              onClick={async () => { if ((await answer.run(account.id, post.id, true)).ok) { onChange(); responses.reload(); } }}>
              {post.price > 0 ? 'Aceptar' : 'Aceptar y agendar'}
            </Button>
            <Button tone="ghost" disabled={answer.pending}
              onClick={async () => { if ((await answer.run(account.id, post.id, false)).ok) onChange(); }}>
              Rechazar
            </Button>
          </div>
        ) : (
          <p className={s.muted}>{apply.reason}</p>
        )
      ) : null}
      {post.status === 'OPEN' && !isTutor ? (
        cancelWindow.ok ? (
          <Button tone="danger" size="small" disabled={cancel.pending}
            onClick={async () => { if ((await cancel.run(account.id, post.id)).ok) navigate('/mis-tutorias'); }}>
            Retirar solicitud
          </Button>
        ) : (
          <p className={s.muted}>{cancelWindow.reason}</p>
        )
      ) : null}
    </div>
  );
}
