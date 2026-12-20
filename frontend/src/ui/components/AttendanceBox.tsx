import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import { appealTextError, attendanceWindow } from '@/domain/attendance';
import type { AbsenceAppeal, SessionCounterpart, SessionView } from '@/domain/types';
import { Button, Notice, TextArea } from '@/ui/components/controls';
import { firstName, formatDay, formatTime } from '@/ui/lib/format';
import s from './AttendanceBox.module.css';

/**
 * HU-21: "¿Asistió?" por cada persona del otro lado de la tutoría. Aparece desde la hora de inicio
 * hasta 48 h después del fin. Cada respuesta es una sola vez; "no asistió" pide confirmar porque cuenta
 * como inasistencia de la otra persona (RF-34).
 */
export function AttendanceBox({ session, onDone }: { session: SessionView; onDone(): void }) {
  const box = useRef<HTMLDivElement>(null);
  const phase = attendanceWindow(session.post, session.attendanceClosesAt, new Date());
  if (session.status === 'CANCELLED' || session.paymentRequired) return null;
  const pending = session.counterparts.filter((c) => c.attended == null);
  const answered = session.counterparts.filter((c) => c.attended != null);
  const appeals = session.myAbsenceAppeals ?? [];
  // La pregunta respondida desaparece: el foco pasa a la caja para no perderse (teclado y lector de pantalla).
  const done = () => { box.current?.focus(); onDone(); };
  if (session.myAttendance !== false && answered.length === 0 && !(phase === 'open' && pending.length > 0) && appeals.length === 0) {
    return null;
  }

  return (
    <div className={s.box} ref={box} tabIndex={-1}>
      {session.myAttendance === false ? (
        <Notice>
          {/* Notice es flex: sin este span, el texto y el enlace quedarían separados como bloques. */}
          <span>
            Quedó registrado que no asististe a esta tutoría. Si es un error, puedes apelarlo una vez, en 7 días.
            Así está en <Link to="/ayuda">Ayuda</Link>.
          </span>
        </Notice>
      ) : null}
      {appeals.map((a) => <AbsenceAppealItem key={a.reportId} appeal={a} onDone={onDone} />)}
      {/* aria-live: al responder se anuncia "Respondiste que…" aunque la vista no se mueva. */}
      <div aria-live="polite">
        {answered.map((c) => (
          <p key={c.id} className={s.done}>
            Respondiste que {firstName(c.fullName)} {c.attended ? 'asistió' : 'no asistió'}.
          </p>
        ))}
      </div>
      {phase === 'open' ? pending.map((c) => (
        <Question key={c.id} session={session} person={c} onDone={done} />
      )) : null}
      {phase === 'open' && pending.length > 0 && session.attendanceClosesAt ? (
        <p className={s.hint}>
          Puedes responder hasta el {formatDay(session.attendanceClosesAt).toLowerCase()}, {formatTime(session.attendanceClosesAt)}
        </p>
      ) : null}
    </div>
  );
}

function Question({ session, person, onDone }: { session: SessionView; person: SessionCounterpart; onDone(): void }) {
  const { account } = useSession();
  const { sessions } = useRepositories();
  const answer = useAction(sessions.reportAttendance);
  const [confirmingNo, setConfirmingNo] = useState(false);
  const name = firstName(person.fullName);
  const group = useRef<HTMLFieldSetElement>(null);
  const opened = useRef(false);
  // El botón pulsado desaparece al cambiar de paso: el foco va a la advertencia, y al volver, a "No asistió".
  useEffect(() => {
    if (confirmingNo) group.current?.querySelector<HTMLElement>('[data-focus="warn"]')?.focus();
    else if (opened.current) group.current?.querySelector<HTMLElement>('[data-focus="no"]')?.focus();
    opened.current ||= confirmingNo;
  }, [confirmingNo]);
  const send = async (attended: boolean) => {
    if ((await answer.run(account!.id, session.id, person.id, attended)).ok) onDone();
  };

  return (
    <fieldset className={s.question} ref={group}>
      <legend className={s.legend}>¿{name} asistió a la tutoría?</legend>
      {answer.error ? <Notice tone="error">{answer.error}</Notice> : null}
      {confirmingNo ? (
        <>
          <p className={s.warn} data-focus="warn" tabIndex={-1}>Contará como una inasistencia de {name} y no se puede cambiar.</p>
          <div className={s.row}>
            <Button tone="danger" size="small" disabled={answer.pending} onClick={() => { void send(false); }}>
              Sí, {name} no asistió
            </Button>
            <Button tone="ghost" size="small" disabled={answer.pending} onClick={() => setConfirmingNo(false)}>Volver</Button>
          </div>
        </>
      ) : (
        <div className={s.row}>
          <Button tone="primary" size="small" disabled={answer.pending} onClick={() => { void send(true); }}>Asistió</Button>
          <Button tone="ghost" size="small" disabled={answer.pending} data-focus="no" onClick={() => setConfirmingNo(true)}>
            No asistió
          </Button>
        </div>
      )}
    </fieldset>
  );
}

/** Issue #93, punto 2: apelar una marca «no asistió». Una vez, dentro de 7 días, con un texto corto. */
function AbsenceAppealItem({ appeal, onDone }: { appeal: AbsenceAppeal; onDone(): void }) {
  const { account } = useSession();
  const { sessions } = useRepositories();
  const send = useAction(sessions.appealAbsence);
  const [text, setText] = useState('');
  const [problem, setProblem] = useState<string | null>(null);

  if (appeal.appealStatus === 'PENDING') {
    return (
      <Notice>
        Apelaste la marca «no asistió». Un administrador la revisará. Mientras tanto no cuenta para el bloqueo de
        tutorías nuevas.
      </Notice>
    );
  }
  if (appeal.appealStatus === 'UPHELD') {
    return <Notice>Un administrador revisó tu apelación y mantuvo la marca «no asistió».</Notice>;
  }
  if (appeal.appealStatus === 'REVOKED') {
    return <Notice tone="success">Un administrador retiró la marca «no asistió». Ya no cuenta como inasistencia.</Notice>;
  }
  if (!appeal.canAppeal) return null;

  const submit = async () => {
    const error = appealTextError(text);
    setProblem(error);
    if (error) return;
    const r = await send.run(account!.id, appeal.reportId, text);
    if (r.ok) onDone();
  };

  return (
    <div className={s.question}>
      <p className={s.hint}>
        ¿La marca es un error? Puedes apelarla una sola vez hasta el {formatDay(appeal.appealClosesAt).toLowerCase()}.
        Explica por qué en pocas palabras; lo revisa un administrador.
      </p>
      {send.error ? <Notice tone="error">{send.error}</Notice> : null}
      <TextArea
        label="Por qué la marca no es correcta"
        rows={3}
        maxLength={300}
        value={text}
        error={problem ?? undefined}
        onChange={(e) => { setText(e.target.value); send.clearError(); }}
      />
      <div className={s.row}>
        <Button tone="primary" size="small" disabled={send.pending} onClick={() => { void submit(); }}>
          {send.pending ? 'Enviando…' : 'Apelar la marca'}
        </Button>
      </div>
    </div>
  );
}
