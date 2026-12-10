import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { AdminRefund } from '@/domain/types';
import { Button, Notice } from '@/ui/components/controls';
import { formatCOP, formatDayShort } from '@/ui/lib/format';
import s from './Admin.module.css';

/**
 * Devoluciones a estudiantes. Ningún cambio de estado en la plataforma devuelve dinero por su cuenta:
 * cancelar, entregar un cupo, un cobro duplicado o uno tardío solo dejan el pago aquí, pendiente.
 * El administrador decide: ejecutar la devolución con Wompi o marcarla como hecha si ya la hizo por fuera.
 */
export function RefundsPanel() {
  const { admin } = useRepositories();
  const list = useAsync(() => admin.refunds(), [admin]);

  return (
    <section aria-labelledby="reembolsos-title" className={s.stack}>
      <h2 id="reembolsos-title" className={s.h2}>Reembolsos</h2>
      <p className={s.muted}>
        Son los pagos que hay que devolver a estudiantes por una tutoría cancelada, un cupo entregado,
        un cobro repetido o un pago que llegó tarde. Wompi no devuelve nada hasta que pulses el botón de la tarjeta.
      </p>
      {list.error ? <Notice tone="error">{list.error.message}</Notice> : null}
      {list.loading && !list.data ? <p className={s.muted}>Cargando…</p> : null}
      {list.data?.length === 0 ? <p className={s.muted}>No hay reembolsos pendientes.</p> : null}
      <ul className={s.cards}>
        {list.data?.map((refund) => <RefundCard key={refund.id} refund={refund} onDone={list.reload} />)}
      </ul>
    </section>
  );
}

function RefundCard({ refund: r, onDone }: { refund: AdminRefund; onDone(): void }) {
  const { admin } = useRepositories();
  const retry = useAction(admin.retryRefund);
  const markDone = useAction(admin.markRefunded);
  const [confirming, setConfirming] = useState(false);
  const busy = retry.pending || markDone.pending;
  const processing = r.refundStatus === 'PROCESSING';

  const doRetry = async () => {
    setConfirming(false);
    const result = await retry.run(r.id);
    if (result.ok) onDone();
  };
  const doMark = async () => {
    if ((await markDone.run(r.id)).ok) onDone();
  };

  return (
    <li className={s.card}>
      <div>
        <h3 className={s.name}>{r.payerName}</h3>
        <p className={s.muted}>
          Pago {r.reference} · {formatDayShort(r.createdAt)} · {processing ? 'Reembolso en curso con Wompi' : 'Pendiente de revisión'}
        </p>
      </div>
      <p><strong>Monto a devolver:</strong> {formatCOP(r.amount)}</p>
      {r.refundError ? <Notice tone="error">El último intento con Wompi no se completó: {r.refundError}</Notice> : null}
      {retry.error ? <Notice tone="error">{retry.error}</Notice> : null}
      {markDone.error ? <Notice tone="error">{markDone.error}</Notice> : null}

      <div className={s.row}>
        {confirming ? (
          <>
            <p className={s.muted}>Esto envía la devolución completa a Wompi. ¿Confirmas?</p>
            <Button tone="danger" size="small" disabled={busy} onClick={doRetry}>
              {retry.pending ? 'Devolviendo…' : 'Sí, devolver con Wompi'}
            </Button>
            <Button tone="ghost" size="small" disabled={busy} onClick={() => setConfirming(false)}>Cancelar</Button>
          </>
        ) : (
          <Button tone="primary" size="small" disabled={busy || processing} onClick={() => setConfirming(true)}>
            Devolver con Wompi
          </Button>
        )}
        <Button tone="ghost" size="small" disabled={busy} onClick={doMark}>
          {markDone.pending ? 'Guardando…' : 'Marcar como devuelto a mano'}
        </Button>
      </div>
    </li>
  );
}
