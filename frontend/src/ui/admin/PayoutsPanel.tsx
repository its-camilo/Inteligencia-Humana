import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { AdminPayout, PayoutStatus } from '@/domain/types';
import { TUTOR_SHARE_PERCENT, checkReference, checkRejectReason, checkSentOn, localIsoDay } from '@/domain/payouts';
import { Button, Notice, Segmented, TextArea, TextField } from '@/ui/components/controls';
import { formatCOP, formatDayShort } from '@/ui/lib/format';
import { formatIsoDay, saveBlob } from '@/ui/lib/payouts';
import s from './Admin.module.css';

type Filter = PayoutStatus | 'ALL';
const TABS: { value: Filter; label: string; empty: string }[] = [
  { value: 'IN_REVIEW', label: 'Por revisar', empty: 'No hay solicitudes por revisar.' },
  { value: 'PENDING_OPINIONS', label: 'Esperan opiniones', empty: 'Ninguna solicitud espera opiniones.' },
  { value: 'APPROVED', label: 'Aprobadas', empty: 'No hay pagos aprobados pendientes de enviar.' },
  { value: 'SENT', label: 'Enviadas', empty: 'Todavía no hay pagos enviados.' },
  { value: 'REJECTED', label: 'Rechazadas', empty: 'No hay solicitudes rechazadas.' },
  { value: 'ALL', label: 'Todas', empty: 'Todavía no hay solicitudes de pago.' },
];

/**
 * Revisión manual de pagos a tutores: evidencias de cada práctica, aprobar o rechazar, y marcar
 * la transferencia como enviada con su referencia. La transferencia se hace fuera de la plataforma.
 */
export function PayoutsPanel() {
  const { admin } = useRepositories();
  const [filter, setFilter] = useState<Filter>('IN_REVIEW');
  const list = useAsync(() => admin.payouts(filter === 'ALL' ? undefined : filter), [admin, filter]);
  const tab = TABS.find((x) => x.value === filter)!;

  return (
    <section aria-labelledby="pagos-title" className={s.stack}>
      <h2 id="pagos-title" className={s.h2}>Pagos a tutores</h2>
      <p className={s.muted}>
        Revisa las evidencias de cada práctica. Aprueba o rechaza, y cuando hagas la transferencia a mano, márcala como enviada con su referencia.
      </p>
      <Segmented<Filter> label="Estado de la solicitud" value={filter} onChange={setFilter}
        options={TABS.map(({ value, label }) => ({ value, label }))} />
      {list.error ? <Notice tone="error">{list.error.message}</Notice> : null}
      {list.loading && !list.data ? <p className={s.muted}>Cargando…</p> : null}
      {list.data?.length === 0 ? <p className={s.muted}>{tab.empty}</p> : null}
      <ul className={s.cards}>
        {list.data?.map((p) => <PayoutCard key={p.id} payout={p} onDone={list.reload} />)}
      </ul>
    </section>
  );
}

function PayoutCard({ payout: p, onDone }: { payout: AdminPayout; onDone(): void }) {
  const { admin } = useRepositories();
  const approve = useAction(admin.approvePayout);
  const reject = useAction(admin.rejectPayout);
  const markSent = useAction(admin.markPayoutSent);
  const download = useAction(admin.payoutEvidence);

  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const [sending, setSending] = useState(false);
  const [sentOn, setSentOn] = useState(localIsoDay());
  const [reference, setReference] = useState('');
  const [touched, setTouched] = useState(false);

  const doApprove = async () => { if ((await approve.run(p.id)).ok) onDone(); };
  const doReject = async () => {
    setTouched(true);
    if (checkRejectReason(reason)) return;
    if ((await reject.run(p.id, reason)).ok) onDone();
  };
  const doSent = async () => {
    setTouched(true);
    if (dateProblem || referenceProblem) return;
    if ((await markSent.run(p.id, sentOn, reference)).ok) onDone();
  };
  const getFile = async (evidence: AdminPayout['evidences'][number]) => {
    const r = await download.run(p.id, evidence.id);
    if (r.ok) saveBlob(r.value, evidence.originalName);
  };

  const rejectProblem = touched ? checkRejectReason(reason) : null;
  const dateProblem = touched ? checkSentOn(sentOn, localIsoDay()) : null;
  const referenceProblem = touched ? checkReference(reference) : null;

  return (
    <li className={s.card}>
      <div>
        <h3 className={s.name}>{p.tutorName}</h3>
        <p className={s.muted}>
          {p.tutorEmail} · {p.postTitle} · pedida el {formatDayShort(p.createdAt)} · {p.statusLabel}
        </p>
      </div>
      <p><strong>Monto cobrado:</strong> {formatCOP(p.amount)}</p>
      <p><strong>Para el tutor ({TUTOR_SHARE_PERCENT} %):</strong> {formatCOP(p.tutorAmount)}</p>
      <p>{p.summary}</p>
      <p className={s.muted}>
        Opiniones de aprendices: {p.receivedCount} de {p.expectedCount}.
      </p>

      <div className={s.stack}>
        <p className={s.muted}>Evidencias (se descargan para revisarlas):</p>
        {p.evidences.map((e) => (
          <div key={e.id} className={s.row}>
            <Button tone="ghost" size="small" disabled={download.pending} onClick={() => getFile(e)}>
              Descargar {e.originalName}
            </Button>
            <span className={s.muted}>{e.kind === 'PHOTO' ? 'Foto' : 'PDF'} · {Math.max(1, Math.round(e.sizeBytes / 1024))} KB</span>
          </div>
        ))}
        {download.error ? <Notice tone="error">{download.error}</Notice> : null}
      </div>

      {p.status === 'IN_REVIEW' ? (
        rejecting ? (
          <div className={s.stack}>
            <TextArea label="Motivo del rechazo (lo verá el tutor)" value={reason} maxLength={300} rows={2} autoFocus
              hint="Dile qué debe corregir o aclarar. Entre 10 y 300 caracteres." error={rejectProblem ?? undefined}
              onChange={(e) => setReason(e.target.value)} />
            {reject.error ? <Notice tone="error">{reject.error}</Notice> : null}
            <div className={s.row}>
              <Button tone="danger" size="small" disabled={reject.pending} onClick={doReject}>
                {reject.pending ? 'Rechazando…' : 'Rechazar solicitud'}
              </Button>
              <Button tone="ghost" size="small" onClick={() => { setRejecting(false); setTouched(false); reject.clearError(); }}>Volver</Button>
            </div>
          </div>
        ) : (
          <>
            {approve.error ? <Notice tone="error">{approve.error}</Notice> : null}
            <div className={s.row}>
              <Button tone="primary" size="small" disabled={approve.pending} onClick={doApprove}>
                {approve.pending ? 'Aprobando…' : 'Aprobar pago'}
              </Button>
              <Button tone="ghost" size="small" disabled={approve.pending} onClick={() => setRejecting(true)}>Rechazar…</Button>
            </div>
          </>
        )
      ) : null}

      {p.status === 'APPROVED' ? (
        sending ? (
          <div className={s.stack}>
            <TextField label="Fecha en que enviaste la transferencia" type="date" value={sentOn} max={localIsoDay()}
              error={dateProblem ?? undefined}
              onChange={(e) => setSentOn(e.target.value)} />
            <TextField label="Referencia de la transferencia" value={reference} maxLength={80}
              hint="El número o código que dio el banco o la plataforma (3 a 80 caracteres)."
              error={referenceProblem ?? undefined}
              onChange={(e) => setReference(e.target.value)} />
            {markSent.error ? <Notice tone="error">{markSent.error}</Notice> : null}
            <div className={s.row}>
              <Button tone="primary" size="small" disabled={markSent.pending} onClick={doSent}>
                {markSent.pending ? 'Guardando…' : 'Marcar como enviado'}
              </Button>
              <Button tone="ghost" size="small" onClick={() => { setSending(false); setTouched(false); markSent.clearError(); }}>Volver</Button>
            </div>
          </div>
        ) : (
          <>
            {markSent.error ? <Notice tone="error">{markSent.error}</Notice> : null}
            <div className={s.row}>
              <Button tone="primary" size="small" onClick={() => setSending(true)}>Marcar como enviado…</Button>
            </div>
          </>
        )
      ) : null}

      <p className={s.muted}>
        {p.reviewedBy ? `Decidió: ${p.reviewedBy}. ` : ''}
        {p.status === 'REJECTED' ? `Motivo: ${p.rejectionReason}. ` : ''}
        {p.status === 'SENT' && p.sentOn ? `Enviado el ${formatIsoDay(p.sentOn)} con referencia ${p.transferReference}${p.sentBy ? ` (registró ${p.sentBy})` : ''}.` : ''}
      </p>
    </li>
  );
}
