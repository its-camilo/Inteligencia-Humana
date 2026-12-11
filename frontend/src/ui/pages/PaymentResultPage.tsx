import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import type { COP, PaymentState } from '@/domain/types';
import { Button, ButtonLink, Notice } from '@/ui/components/controls';
import { formatCOP } from '@/ui/lib/format';
import { forgetPaying, parsePaying, recallPaying, type PayingTarget } from '@/ui/lib/payments';
import s from './PaymentResultPage.module.css';

const POLL_MS = 4_000;
const MAX_POLLS = 10;

const COPY: Record<PaymentState, { title: string; text: string; tone: 'success' | 'info' | 'error' }> = {
  PAID: { title: 'Cupo confirmado', text: 'La tutoría ya está en Mis tutorías. No tienes que hacer nada más.', tone: 'success' },
  PENDING: {
    title: 'Estamos confirmando tu pago',
    text: 'Wompi todavía no nos confirma el resultado. Suele tardar unos segundos; con PSE puede tardar unos minutos.',
    tone: 'info',
  },
  DECLINED: {
    title: 'El pago no se aprobó',
    text: 'No te cobramos. Puedes intentarlo de nuevo.',
    tone: 'error',
  },
  NOT_PAID: {
    title: 'Todavía no vemos un pago aprobado',
    text: 'Si Wompi ya te cobró, la confirmación llega en unos minutos y el cupo aparece en Mis tutorías.',
    tone: 'info',
  },
  REFUND_PENDING: {
    title: 'Pago aprobado, pero el cupo ya no estaba disponible',
    text: 'El administrador revisará la devolución. No es automática y no tienes que hacer nada.',
    tone: 'info',
  },
  REFUNDED: { title: 'Dinero devuelto', text: 'Te devolvimos el pago completo.', tone: 'success' },
};

type Outcome = { price: COP; myStatus?: PaymentState | null };

/** A esta página vuelve Wompi después del pago (WOMPI_REDIRECT_URL = <sitio>/pago/resultado). */
export function PaymentResultPage() {
  const { payments } = useRepositories();
  const [params] = useSearchParams();
  // De dónde venía el pago: una publicación con precio (oferta o solicitud) o una tutoría ya agendada.
  const [target] = useState<PayingTarget | null>(() => {
    const post = params.get('post');
    if (post) return { kind: 'post', id: post };
    const sesion = params.get('sesion');
    return sesion ? { kind: 'session', id: sesion } : parsePaying(recallPaying());
  });
  // Wompi agrega `?id=<transacción>` a la dirección de regreso. Solo sirve para que el servidor la consulte a Wompi.
  const [transactionId] = useState(() => params.get('id') ?? undefined);
  // Cada consulta es también una confirmación: el servidor le pregunta a Wompi y no espera solo al webhook.
  const info = useAsync<Outcome | undefined>((): Promise<Outcome | undefined> => {
    if (!target) return Promise.resolve(undefined);
    return target.kind === 'post'
      ? payments.confirmPost(target.id, transactionId)
      : payments.confirm(target.id, transactionId);
  }, [payments, target, transactionId]);
  const polls = useRef(0);
  const state = info.data?.myStatus;
  const waiting = state === 'PENDING';

  useEffect(() => {
    if (!waiting || polls.current >= MAX_POLLS) return;
    const t = setTimeout(() => { polls.current += 1; info.reload(); }, POLL_MS);
    return () => clearTimeout(t);
  }, [waiting, info.reload]);

  useEffect(() => { if (state && state !== 'PENDING') forgetPaying(); }, [state]);

  const gaveUp = waiting && polls.current >= MAX_POLLS;
  const copy = state ? COPY[state] : undefined;

  return (
    <div className={`container ${s.page}`}>
      <h1 className={s.title}>Resultado del pago</h1>
      {!target ? (
        <Notice>Gracias. Para ver el estado de tu pago, entra a Mis tutorías.</Notice>
      ) : info.error ? (
        <Notice tone="error">{info.error.message}</Notice>
      ) : !copy ? (
        <p role="status">Consultando tu pago…</p>
      ) : (
        <Notice tone={copy.tone}>
          <strong>{copy.title}</strong>
          <br />
          {gaveUp ? 'Sigue en proceso. Puedes cerrar esta página: lo verás actualizado en Mis tutorías.' : copy.text}
          {state === 'PAID' && info.data ? <><br />Valor: {formatCOP(info.data.price)}</> : null}
        </Notice>
      )}
      <div className={s.row}>
        {waiting && !gaveUp ? <Button tone="ghost" onClick={info.reload}>Revisar ahora</Button> : null}
        <ButtonLink to="/mis-tutorias" tone="primary">Ir a Mis tutorías</ButtonLink>
      </div>
    </div>
  );
}
