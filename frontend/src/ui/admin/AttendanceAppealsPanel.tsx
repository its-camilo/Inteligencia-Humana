import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { AdminAttendanceAppeal, AppealStatus } from '@/domain/types';
import { Button, Notice, Segmented, TextArea } from '@/ui/components/controls';
import { formatDayShort } from '@/ui/lib/format';
import s from './Admin.module.css';

const STATUS_LABEL: Record<AppealStatus, string> = {
  PENDING: 'En revisión', UPHELD: 'Se mantuvo la marca', REVOKED: 'Se retiró la marca',
};
const MIN_NOTE = 5;

/**
 * Issue #93, punto 2: apelaciones de marcas «no asistió». Mientras una apelación está en revisión, esa marca no
 * cuenta para el bloqueo de tutorías (RF-34). Mantenerla la deja como inasistencia; retirarla la quita. Ambas partes
 * reciben el aviso con el motivo que escribas.
 */
export function AttendanceAppealsPanel() {
  const { admin } = useRepositories();
  const [status, setStatus] = useState<AppealStatus>('PENDING');
  const list = useAsync(() => admin.attendanceAppeals(status), [admin, status]);

  return (
    <section aria-labelledby="apelaciones-title" className={s.stack}>
      <h2 id="apelaciones-title" className={s.h2}>Apelaciones de asistencia</h2>
      <p className={s.muted}>
        Una marca «no asistió» en revisión no cuenta para el bloqueo de tutorías nuevas. Mantenerla la deja como
        inasistencia; retirarla la quita. Quien marcó y quien apeló reciben tu motivo.
      </p>
      <Segmented<AppealStatus> label="Estado de la apelación" value={status} onChange={setStatus} options={[
        { value: 'PENDING', label: 'En revisión' }, { value: 'UPHELD', label: 'Mantenidas' }, { value: 'REVOKED', label: 'Retiradas' },
      ]} />
      {list.error ? <Notice tone="error">{list.error.message}</Notice> : null}
      {list.loading && !list.data ? <p className={s.muted}>Cargando…</p> : null}
      {list.data?.length === 0 ? <p className={s.muted}>No hay apelaciones en este estado.</p> : null}
      <ul className={s.cards}>
        {list.data?.map((a) => <AppealCard key={a.id} appeal={a} onDone={list.reload} />)}
      </ul>
    </section>
  );
}

function AppealCard({ appeal: a, onDone }: { appeal: AdminAttendanceAppeal; onDone(): void }) {
  const { admin } = useRepositories();
  const resolve = useAction(admin.resolveAttendanceAppeal);
  const [note, setNote] = useState('');
  const pending = a.status === 'PENDING';
  const tooShort = note.trim().length < MIN_NOTE;

  const decide = async (uphold: boolean) => {
    if ((await resolve.run(a.id, { uphold, note })).ok) onDone();
  };

  return (
    <li className={s.card}>
      <div>
        <h3 className={s.name}>{a.attendeeName}</h3>
        <p className={s.muted}>{a.postTitle} · {a.subject} · {formatDayShort(a.startsAt)}</p>
        <p className={s.muted}>
          Marcó {a.reporterName} el {formatDayShort(a.markedAt)}. Apelada el {formatDayShort(a.createdAt)}.
        </p>
      </div>
      <blockquote className={s.muted}>{a.text}</blockquote>
      {pending ? (
        <>
          <TextArea label={`Motivo de tu decisión (mínimo ${MIN_NOTE} caracteres)`} rows={2} maxLength={300}
            value={note} onChange={(e) => { setNote(e.target.value); resolve.clearError(); }} />
          <div className={s.row}>
            <Button tone="primary" size="small" disabled={resolve.pending || tooShort} onClick={() => { void decide(true); }}>
              Mantener la marca
            </Button>
            <Button tone="ghost" size="small" disabled={resolve.pending || tooShort} onClick={() => { void decide(false); }}>
              Retirar la marca
            </Button>
          </div>
          {resolve.error ? <Notice tone="error">{resolve.error}</Notice> : null}
        </>
      ) : (
        <p className={s.muted}>
          {STATUS_LABEL[a.status]}{a.resolvedBy ? ` por ${a.resolvedBy}` : ''}. Motivo: {a.resolutionNote}
        </p>
      )}
    </li>
  );
}
