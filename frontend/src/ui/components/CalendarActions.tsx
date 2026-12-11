import { useMemo, useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import { isDemoAccount, sessionToEvent } from '@/domain/calendar';
import type { CalendarSyncResult } from '@/domain/ports';
import type { SessionView } from '@/domain/types';
import { Button, Notice } from './controls';
import { googleTemplateUrl, icsFile } from '@/ui/lib/calendarLinks';
import { firstName } from '@/ui/lib/format';
import s from './CalendarActions.module.css';

export const appUrl = () => window.location.origin + import.meta.env.BASE_URL.replace(/\/$/, '');

function joinNames(names: string[]) {
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} y ${names[names.length - 1]}`;
}

/**
 * Llevar una tutoría agendada al calendario propio e invitar a los demás.
 * `autoPending`: la sincronización automática la agregará y aún no lo hizo.
 */
export function CalendarActions({ session, autoPending = false }: { session: SessionView; autoPending?: boolean }) {
  const { calendar } = useRepositories();
  const { account } = useSession();
  const event = useMemo(() => sessionToEvent(session, appUrl()), [session]);
  // Se lee en cada render: la sincronización automática cambia el enlace sin pasar por este componente.
  const link = calendar.syncedLink(session.id, account?.institutionalEmail ?? '');
  const [result, setResult] = useState<CalendarSyncResult | null>(null);
  const add = useAction(calendar.addEvent);
  // Solo se nombra a quien de verdad recibe la invitación.
  const names = joinNames(session.counterparts.filter((c) => c.institutionalEmail).map((c) => firstName(c.fullName)));
  const teaching = session.myRole === 'TUTOR';
  // La cuenta demo no crea eventos ni invita a nadie: solo enlaces y .ics.
  const usable = calendar.enabled && !isDemoAccount(account!);

  const downloadIcs = () => {
    const url = URL.createObjectURL(icsFile(event));
    const a = Object.assign(document.createElement('a'), { href: url, download: `tutoria-${session.id}.ics` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const sync = async () => {
    const r = await add.run(event, account!.institutionalEmail);
    if (r.ok) setResult(r.value);
  };

  if (!usable) {
    return (
      <div className={s.row}>
        <a className={s.link} href={googleTemplateUrl(event)} target="_blank" rel="noreferrer">Agregar a Google Calendar</a>
        <button type="button" className={s.link} onClick={downloadIcs}>Descargar .ics</button>
      </div>
    );
  }

  return (
    <div className={s.box}>
      {result ? (
        <Notice tone="success">
          {result.status === 'already-there'
            ? 'Ya estaba en tu Google Calendar: te llegó la invitación.'
            : result.status === 'updated'
              ? `Evento actualizado${names ? `; ${names} recibe la invitación al día` : ''}.`
              : `Quedó en tu Google Calendar${names ? ` y ${names} recibe la invitación` : ''}.`}
          {result.meetLink ? <> Videollamada: <a href={result.meetLink} target="_blank" rel="noreferrer">abrir Meet</a>.</> : null}
        </Notice>
      ) : null}
      {add.error ? <Notice tone="error">{add.error}</Notice> : null}

      <div className={s.row}>
        {link ? (
          <>
            <span className={s.done}>Sincronizada en Google Calendar</span>
            <a className={s.link} href={link} target="_blank" rel="noreferrer">Ver evento</a>
            {teaching ? (
              <button type="button" className={s.link} onClick={sync} disabled={add.pending}>
                {add.pending ? 'Actualizando…' : 'Actualizar invitados'}
              </button>
            ) : null}
          </>
        ) : (
          <>
            {autoPending ? <span className={s.pending}>Pendiente de sincronizar</span> : null}
            <Button size="small" onClick={sync} disabled={add.pending}>
              {add.pending ? 'Agregando…' : 'Agregar a Google Calendar'}
            </Button>
          </>
        )}
        <button type="button" className={s.link} onClick={downloadIcs}>Descargar .ics</button>
      </div>
      {!link && !result && names ? (
        <p className={s.hint}>Se invita a {names} a la misma cita{session.post.modality === 'VIRTUAL' ? ', con enlace de Meet' : ''}.</p>
      ) : null}
    </div>
  );
}
