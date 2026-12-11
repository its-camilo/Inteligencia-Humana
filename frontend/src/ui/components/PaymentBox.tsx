import { useEffect, useRef } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { SessionView } from '@/domain/types';
import { Button, Notice } from './controls';
import { formatCOP } from '@/ui/lib/format';
import { isSafeCheckoutUrl, paymentLabel, rememberPaying } from '@/ui/lib/payments';
import s from './PaymentBox.module.css';

/**
 * Pago de una tutoría con Wompi. El aprendiz paga; el tutor ve cuántos ya pagaron.
 * `onPaid` se llama una vez cuando el pago pasa a aprobado mientras la página está abierta. Así la agenda se
 * vuelve a cargar y la tutoría entra al calendario sin recargar la página. No se llama al abrir una tutoría que ya estaba pagada.
 */
export function PaymentBox({ session, onPaid }: { session: SessionView; onPaid?: () => void }) {
  const { payments } = useRepositories();
  const price = session.post.price;
  const info = useAsync(() => payments.forSession(session.id), [payments, session.id]);
  const checkout = useAction(payments.checkout);
  const learner = session.myRole === 'LEARNER';
  const lastState = useRef<string | undefined>(undefined);
  const myStatus = info.data?.myStatus ?? undefined;

  useEffect(() => {
    const before = lastState.current;
    lastState.current = myStatus;
    if (before !== undefined && before !== 'PAID' && myStatus === 'PAID') onPaid?.();
  }, [myStatus, onPaid]);

  if (price <= 0) return null;
  if (info.error) return <p className={s.box}>No pudimos ver el estado del pago. <button type="button" className={s.link} onClick={info.reload}>Reintentar</button></p>;
  if (!info.data) return <p className={s.box}>Revisando el pago…</p>;

  if (!learner) {
    const paid = new Set(info.data.payments.filter((p) => p.status === 'APPROVED' && p.refundStatus === 'NONE').map((p) => p.payerId)).size;
    const learners = session.participants.filter((p) => p.role === 'LEARNER').length;
    return <p className={s.box}>{paid === 0 ? 'Nadie ha pagado todavía.' : `${paid} de ${learners} ${learners === 1 ? 'aprendiz pagó' : 'aprendices pagaron'}.`}</p>;
  }

  const state = info.data.myStatus ?? 'NOT_PAID';
  const canPay = state === 'NOT_PAID' || state === 'DECLINED' || state === 'PENDING';

  const pay = async () => {
    const r = await checkout.run(session.id);
    if (!r.ok) return;
    if (!isSafeCheckoutUrl(r.value.checkoutUrl)) return; // el servidor siempre manda https; si no, no salimos
    rememberPaying(session.id);
    window.location.assign(r.value.checkoutUrl);
  };

  return (
    <div className={s.box} data-state={state}>
      <p className={s.status}>
        <strong>{paymentLabel[state]}</strong>
        {state === 'NOT_PAID' || state === 'DECLINED' ? ` · ${formatCOP(price)}` : ''}
      </p>
      {state === 'PENDING' ? <p className={s.hint}>Si ya pagaste, el banco puede tardar unos minutos en confirmar.</p> : null}
      {state === 'REFUND_PENDING' ? <p className={s.hint}>La administración revisará la devolución. No es automática y no tienes que hacer nada.</p> : null}
      {checkout.error ? <Notice tone="error">{checkout.error}</Notice> : null}
      <div className={s.row}>
        {canPay ? (
          <Button tone="primary" size="small" disabled={checkout.pending} onClick={pay}>
            {checkout.pending ? 'Abriendo el pago…' : state === 'NOT_PAID' ? `Pagar ${formatCOP(price)}` : 'Pagar de nuevo'}
          </Button>
        ) : null}
        {state === 'PENDING' ? <Button tone="ghost" size="small" onClick={info.reload}>Ver si ya se aprobó</Button> : null}
      </div>
      {canPay ? <p className={s.hint}>Pagas en la página segura de Wompi. No guardamos los datos de tu tarjeta.</p> : null}
    </div>
  );
}
