import { useState, type FormEvent } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction } from '@/application/useAsync';
import { toDate } from '@/domain/rules';
import type { SessionView } from '@/domain/types';
import { Button, Notice, TextField } from './controls';
import { firstName, formatDay, formatRange } from '@/ui/lib/format';
import s from './ReschedulePanel.module.css';

const localDate = (iso: string) => new Date(iso).toLocaleDateString('en-CA');
const localTime = (iso: string) => new Date(iso).toTimeString().slice(0, 5);

/**
 * Nuevo horario con acuerdo de las dos partes. Solo en tutorías de dos personas que no han empezado.
 * Muestra la propuesta pendiente (para aceptarla o rechazarla, o retirarla si es mía) o el formulario para proponer.
 */
export function ReschedulePanel({ session, onChange }: { session: SessionView; onChange(): void }) {
  const { reschedules } = useRepositories();
  const pending = session.pendingReschedule;
  const other = session.counterparts[0] ? firstName(session.counterparts[0].fullName) : 'la otra persona';
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(localDate(session.post.startsAt));
  const [from, setFrom] = useState(localTime(session.post.startsAt));
  const [to, setTo] = useState(localTime(session.post.endsAt));
  const propose = useAction(reschedules.propose);
  const accept = useAction(reschedules.accept);
  const reject = useAction(reschedules.reject);
  const withdraw = useAction(reschedules.withdraw);

  const startsAt = toDate(date, from);
  const endsAt = toDate(date, to);
  const problem = !date ? 'Elige el día.'
    : endsAt <= startsAt ? 'La hora de fin debe ser después de la de inicio.'
    : startsAt <= new Date() ? 'El nuevo horario debe ser en el futuro.' : '';

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (problem) return;
    if ((await propose.run(session.id, startsAt.toISOString(), endsAt.toISOString())).ok) { setOpen(false); onChange(); }
  };
  const act = async (run: () => Promise<{ ok: boolean }>) => { if ((await run()).ok) onChange(); };

  if (pending) {
    const when = `${formatDay(pending.newStartsAt)}, ${formatRange(pending.newStartsAt, pending.newEndsAt)}`;
    const error = accept.error ?? reject.error ?? withdraw.error;
    const busy = accept.pending || reject.pending || withdraw.pending;
    return (
      <div className={s.box} role="group" aria-label="Propuesta de nuevo horario">
        {pending.mine ? (
          <>
            <p>Esperas la respuesta de {other} a tu propuesta: <strong>{when}</strong>.</p>
            {error ? <Notice tone="error">{error}</Notice> : null}
            <Button tone="ghost" size="small" disabled={busy} onClick={() => act(() => withdraw.run(pending.id))}>Retirar propuesta</Button>
          </>
        ) : (
          <>
            <p>{other} quiere mover la tutoría a: <strong>{when}</strong>.</p>
            {error ? <Notice tone="error">{error}</Notice> : null}
            <div className={s.row}>
              <Button tone="primary" size="small" disabled={busy} onClick={() => act(() => accept.run(pending.id))}>Aceptar el cambio</Button>
              <Button tone="ghost" size="small" disabled={busy} onClick={() => act(() => reject.run(pending.id))}>No me sirve</Button>
            </div>
          </>
        )}
      </div>
    );
  }

  if (!open) return <button type="button" className={s.link} onClick={() => setOpen(true)}>Pedir otro horario</button>;

  return (
    <form className={s.box} onSubmit={submit} noValidate>
      <p>Propón un nuevo horario. {other} tiene que aceptarlo para que cambie.</p>
      <div className={s.fields}>
        <TextField label="Día" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        <TextField label="Desde" type="time" value={from} onChange={(e) => setFrom(e.target.value)} />
        <TextField label="Hasta" type="time" value={to} onChange={(e) => setTo(e.target.value)} />
      </div>
      {problem ? <p className={s.problem} role="alert">{problem}</p> : null}
      {propose.error ? <Notice tone="error">{propose.error}</Notice> : null}
      <div className={s.row}>
        <Button type="submit" tone="primary" size="small" disabled={propose.pending || !!problem}>
          {propose.pending ? 'Enviando…' : 'Enviar propuesta'}
        </Button>
        <Button tone="ghost" size="small" onClick={() => { setOpen(false); propose.clearError(); }}>Cancelar</Button>
      </div>
    </form>
  );
}

/** Solo tutorías de dos personas que aún no empiezan admiten cambio de horario. */
export const canReschedule = (session: SessionView): boolean =>
  session.status === 'SCHEDULED' && session.participants.length === 2 && new Date(session.post.startsAt) > new Date();
