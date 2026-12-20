import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { TutorApproval, TutorReview } from '@/domain/types';
import { Button, Notice, Segmented, TextArea } from '@/ui/components/controls';
import s from './Admin.module.css';

const TABS: { value: TutorApproval; label: string; empty: string }[] = [
  { value: 'PENDING', label: 'En revisión', empty: 'No hay perfiles esperando revisión.' },
  { value: 'APPROVED', label: 'Aprobados', empty: 'Aún no hay perfiles aprobados.' },
  { value: 'REJECTED', label: 'Rechazados', empty: 'No hay perfiles rechazados.' },
];

/** Cola de revisión de tutores: aprobar con un clic, rechazar con un motivo que el tutor verá. */
export function TutorReviewPanel() {
  const { admin } = useRepositories();
  const [status, setStatus] = useState<TutorApproval>('PENDING');
  const list = useAsync(() => admin.tutors(status), [admin, status]);
  const tab = TABS.find((x) => x.value === status)!;
  const [message, setMessage] = useState('');

  return (
    <section aria-labelledby="tutores-title" className={s.stack}>
      <h2 id="tutores-title" className={s.h2}>Tutores</h2>
      <Segmented<TutorApproval> label="Estado del perfil" value={status} onChange={setStatus}
        options={TABS.map(({ value, label }) => ({ value, label }))} />
      {message ? <Notice tone="success">{message}</Notice> : null}
      {list.error ? <Notice tone="error">{list.error.message}</Notice> : null}
      {list.loading && !list.data ? <p className={s.muted}>Cargando…</p> : null}
      {list.data?.length === 0 ? <p className={s.muted}>{tab.empty}</p> : null}
      <ul className={s.cards}>
        {list.data?.map((t) => (
          <TutorCard key={t.id} tutor={t} onDone={(text) => { setMessage(text); list.reload(); }} />
        ))}
      </ul>
    </section>
  );
}

function TutorCard({ tutor, onDone }: { tutor: TutorReview; onDone(message: string): void }) {
  const { admin } = useRepositories();
  const review = useAction(admin.reviewTutor);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const tooShort = reason.trim().length < 5;

  const decide = async (approve: boolean) => {
    const r = await review.run(tutor.id, { approve, reason });
    if (!r.ok) return;
    // Issue #93, punto 3: al rechazar, sus tutorías futuras como tutor se cancelan y sus pagos quedan en Reembolsos.
    const cancelled = r.value.cancelledSessions ?? 0;
    const extra = approve || !cancelled
      ? ''
      : ` Se cancelaron ${cancelled} ${cancelled === 1 ? 'tutoría futura' : 'tutorías futuras'}: sus pagos quedaron en Reembolsos.`;
    onDone(`${tutor.fullName} ${approve ? 'quedó aprobado' : 'quedó rechazado'}.${extra}`);
  };

  return (
    <li className={s.card}>
      <div>
        <h3 className={s.name}>{tutor.fullName}</h3>
        <p className={s.muted}>
          {[tutor.institutionalEmail, tutor.faculty, tutor.program].filter(Boolean).join(' · ')}
        </p>
      </div>
      <p>{tutor.bio || <span className={s.muted}>Sin presentación.</span>}</p>
      <p className={s.muted}>Materias: {tutor.subjects.length ? tutor.subjects.join(', ') : 'ninguna'}</p>
      {tutor.reviewNote ? <p className={s.muted}>Motivo anterior: {tutor.reviewNote}{tutor.reviewedBy ? ` (${tutor.reviewedBy})` : ''}</p> : null}

      {rejecting ? (
        <div className={s.stack}>
          <TextArea label="Motivo del rechazo" value={reason} maxLength={300} autoFocus
            hint="El tutor lo verá en su perfil. Dile qué debe corregir. Mínimo 5 caracteres. Si tiene tutorías futuras, se cancelan y sus alumnos reciben aviso."
            onChange={(e) => setReason(e.target.value)} />
          {review.error ? <Notice tone="error">{review.error}</Notice> : null}
          <div className={s.row}>
            <Button tone="danger" size="small" disabled={review.pending || tooShort} onClick={() => decide(false)}>
              {review.pending ? 'Rechazando…' : 'Rechazar perfil'}
            </Button>
            <Button tone="ghost" size="small" onClick={() => { setRejecting(false); review.clearError(); }}>Volver</Button>
          </div>
        </div>
      ) : (
        <>
          {review.error ? <Notice tone="error">{review.error}</Notice> : null}
          <div className={s.row}>
            {tutor.approvalStatus !== 'APPROVED' ? (
              <Button tone="primary" size="small" disabled={review.pending} onClick={() => decide(true)}>Aprobar</Button>
            ) : null}
            {tutor.approvalStatus !== 'REJECTED' ? (
              <Button tone="ghost" size="small" disabled={review.pending} onClick={() => setRejecting(true)}>Rechazar…</Button>
            ) : null}
          </div>
        </>
      )}
    </li>
  );
}
