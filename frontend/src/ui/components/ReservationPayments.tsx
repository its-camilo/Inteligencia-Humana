import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import type { PaidReservation } from '@/domain/types';
import { useReservationCheckout } from '@/ui/hooks/useReservationCheckout';
import { Button, Notice } from './controls';
import { firstName, formatCOP, formatDay, formatTime } from '@/ui/lib/format';
import s from './ReservationPayments.module.css';

/** Cupos apartados que esperan pago. El aprendiz paga; el tutor solo ve que está esperando. Sin acciones de sesión. */
export function ReservationPayments() {
  const { payments } = useRepositories();
  const list = useAsync(() => payments.myReservations(), [payments]);
  const checkout = useReservationCheckout();
  if (!list.data?.length) return null;

  return (
    <section className={s.section} aria-labelledby="pendientes-pago">
      <h2 id="pendientes-pago" className={s.h2}>Pendientes de pago</h2>
      <p className={s.hint}>
        El cupo está apartado mientras se paga. Si no hay pago antes del vencimiento, se libera para otras personas.
      </p>
      {checkout.error ? <Notice tone="error">{checkout.error}</Notice> : null}
      <ul className={s.list}>
        {list.data.map((r) => (
          <ReservationItem key={r.id} reservation={r} paying={checkout.pending} onPay={() => checkout.go(r.id)} />
        ))}
      </ul>
    </section>
  );
}

function ReservationItem({ reservation: r, paying, onPay }: {
  reservation: PaidReservation; paying: boolean; onPay(): Promise<boolean>;
}) {
  const learner = r.myRole === 'LEARNER';
  const due = `Vence ${formatDay(r.paymentDueAt)} a las ${formatTime(r.paymentDueAt)}`;
  const canPay = learner && r.myStatus !== 'PAID';

  return (
    <li className={s.item} data-role={r.myRole}>
      <div>
        <p className={s.title}><Link to={`/publicaciones/${r.post.id}`}>{r.post.title}</Link></p>
        <p className={s.meta}>
          {r.post.subject.name} · {formatDay(r.post.startsAt)}, {formatTime(r.post.startsAt)} · {formatCOP(r.price)}
        </p>
        <p className={s.meta}>
          {learner ? `Con ${firstName(r.tutorName)}` : `${firstName(r.learnerName)} debe pagar para confirmar la tutoría`}
        </p>
        <p className={s.due}>
          <strong>{learner ? 'Falta el pago' : 'Pago pendiente'}</strong> · {due}
        </p>
        {learner && r.myStatus === 'PENDING' ? (
          <p className={s.hint}>Si ya pagaste, el banco puede tardar unos minutos en confirmar.</p>
        ) : null}
      </div>
      {canPay ? (
        <div className={s.row}>
          <Button tone="primary" size="small" disabled={paying} onClick={() => { void onPay(); }}>
            {paying ? 'Abriendo el pago…' : r.myStatus === 'DECLINED' ? 'Pagar de nuevo' : `Pagar ${formatCOP(r.price)}`}
          </Button>
        </div>
      ) : null}
    </li>
  );
}
