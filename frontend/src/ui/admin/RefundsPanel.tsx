import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import { refundActions } from '@/domain/refunds';
import { telephoneHref } from '@/domain/rules';
import type { AdminRefund } from '@/domain/types';
import { Button, Notice } from '@/ui/components/controls';
import { formatCOP, formatDayShort } from '@/ui/lib/format';
import s from './Admin.module.css';

/**
 * Devoluciones a estudiantes. La plataforma no devuelve dinero: la administración devuelve el pago por fuera
 * (panel de Wompi o transferencia) y lo marca aquí. Marcar es definitivo: un pago devuelto no tiene acciones.
 */
export function RefundsPanel() {
  const { admin } = useRepositories();
  const list = useAsync(() => admin.refunds(), [admin]);

  return (
    <section aria-labelledby="reembolsos-title" className={s.stack}>
      <h2 id="reembolsos-title" className={s.h2}>Reembolsos</h2>
      <p className={s.muted}>
        Son los pagos que hay que devolver a estudiantes por una tutoría cancelada, un cupo entregado,
        un cobro repetido o un pago que llegó tarde. La plataforma no devuelve nada por su cuenta: devuelve el
        dinero desde el panel de Wompi o por transferencia, y luego lo marca aquí como devuelto.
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
  const markDone = useAction(admin.markRefunded);
  const [confirming, setConfirming] = useState(false);
  const { canMarkByHand } = refundActions(r.refundStatus);
  const processing = r.refundStatus === 'PROCESSING';

  const doMark = async () => {
    setConfirming(false);
    await markDone.run(r.id);
    // Recargar aun si falla: un 409 significa que ya estaba devuelto y la lista debe mostrarlo.
    onDone();
  };

  return (
    <li className={s.card}>
      <div>
        <h3 className={s.name}>{r.payerName}</h3>
        <p className={s.muted}>
          {r.payerEmail} · Teléfono: {r.payerPhone
            ? <a href={telephoneHref(r.payerPhone)}>{r.payerPhone}</a>
            : 'Sin teléfono'}
        </p>
        <p className={s.muted}>
          Pago {r.reference} · {formatDayShort(r.createdAt)} · {processing ? 'En curso por un intento anterior' : 'Pendiente de devolver'}
        </p>
      </div>
      <p><strong>Monto a devolver:</strong> {formatCOP(r.amount)}</p>
      {r.refundError ? <Notice tone="error">Motivo registrado en un intento anterior: {r.refundError}</Notice> : null}
      {markDone.error ? <Notice tone="error">{markDone.error}</Notice> : null}

      {canMarkByHand ? (
        <div className={s.row}>
          {confirming ? (
            <>
              <p className={s.muted}>
                Confirma que ya devolviste el dinero por fuera. Marcarlo es definitivo.
              </p>
              <Button tone="primary" size="small" disabled={markDone.pending} onClick={doMark}>
                {markDone.pending ? 'Guardando…' : 'Sí, ya lo devolví'}
              </Button>
              <Button tone="ghost" size="small" disabled={markDone.pending} onClick={() => setConfirming(false)}>
                Cancelar
              </Button>
            </>
          ) : (
            <Button tone="primary" size="small" disabled={markDone.pending} onClick={() => setConfirming(true)}>
              Marcar como devuelto a mano
            </Button>
          )}
        </div>
      ) : null}
    </li>
  );
}
