import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import type { PostResponseView, PostView } from '@/domain/types';
import { canGiveUpSeat, giveUpSeatCopy } from '@/domain/seats';
import { Button, Notice } from '@/ui/components/controls';
import { useReservationCheckout } from '@/ui/hooks/useReservationCheckout';
import { firstName, formatCOP, formatTime } from '@/ui/lib/format';
import { Conditions } from './Conditions';
import s from '../PostDetailPage.module.css';

export function MyResponsePanel({ post, response, onChange }: { post: PostView; response: PostResponseView; onChange(): void }) {
  const { account } = useSession();
  const { posts, waitlist } = useRepositories();
  const withdraw = useAction(posts.withdraw);
  const giveUp = useAction(waitlist.giveUpSeat);
  const payment = useReservationCheckout();
  const [asking, setAsking] = useState(false);
  const canGiveUp = canGiveUpSeat(post, response.status, new Date());
  const giveUpCopy = giveUpSeatCopy(response.status);
  const label = {
    PENDING: 'Postulación enviada',
    AWAITING_PAYMENT: post.type === 'OFFER' ? 'Cupo apartado: falta el pago' : 'Te eligieron: falta el pago',
    ACCEPTED: post.type === 'OFFER' ? 'Tienes un cupo' : '¡Te eligieron!',
    REJECTED: 'Eligieron a otra persona',
    WITHDRAWN: 'Retiraste tu postulación',
    RELEASED: 'La reserva venció',
  }[response.status];

  return (
    <div className={s.panelBody}>
      <h2 className={s.panelTitle}>{label}</h2>
      {response.status === 'PENDING' ? (
        <p className={s.muted}>{firstName(post.author.fullName)} aún no elige. Te avisaremos en Mis tutorías.</p>
      ) : null}
      {response.status === 'AWAITING_PAYMENT' && post.type === 'OFFER' ? (
        <>
          <p className={s.muted}>
            Tu cupo está apartado hasta las {formatTime(response.paymentDueAt ?? post.startsAt)}. Paga {formatCOP(post.price)} para confirmarlo.
          </p>
          <Button tone="primary" disabled={payment.pending} onClick={() => payment.go(response.id)}>
            {payment.pending ? 'Abriendo el pago…' : `Pagar ${formatCOP(post.price)}`}
          </Button>
          {payment.error ? <Notice tone="error">{payment.error}</Notice> : null}
        </>
      ) : null}
      {response.status === 'AWAITING_PAYMENT' && post.type !== 'OFFER' ? (
        <p className={s.muted}>
          Esperando el pago de {firstName(post.author.fullName)} para agendar la tutoría. Vence a las {formatTime(response.paymentDueAt ?? post.startsAt)}.
        </p>
      ) : null}
      {response.status === 'RELEASED' ? (
        <p className={s.muted}>No hubo pago a tiempo y el cupo se liberó. Si todavía hay lugar, puedes intentarlo de nuevo.</p>
      ) : null}
      {response.status === 'ACCEPTED' ? (
        <p className={s.muted}>La tutoría quedó agendada. En <Link to="/mis-tutorias">Mis tutorías</Link> puedes llevarla a tu Google Calendar.</p>
      ) : null}
      <Conditions post={post} />
      {response.message ? <blockquote className={s.quote}>{response.message}</blockquote> : null}
      {withdraw.error ? <Notice tone="error">{withdraw.error}</Notice> : null}
      {giveUp.error ? <Notice tone="error">{giveUp.error}</Notice> : null}
      {canGiveUp ? (
        asking ? (
          <div className={s.muted}>
            <p>{giveUpCopy.explain}</p>
            <Button tone="danger" disabled={giveUp.pending}
              onClick={async () => { if ((await giveUp.run(post.id)).ok) onChange(); }}>
              {giveUp.pending ? 'Entregando…' : giveUpCopy.confirm}
            </Button>{' '}
            <Button tone="ghost" onClick={() => setAsking(false)}>Mantenerlo</Button>
          </div>
        ) : (
          <Button tone="ghost" onClick={() => setAsking(true)}>{giveUpCopy.action}</Button>
        )
      ) : null}
      {response.status === 'PENDING' && account ? (
        <Button tone="danger" disabled={withdraw.pending}
          onClick={async () => { if ((await withdraw.run(account.id, response.id)).ok) onChange(); }}>
          Retirar postulación
        </Button>
      ) : null}
    </div>
  );
}
