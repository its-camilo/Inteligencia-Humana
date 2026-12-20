import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useCalendarCredential } from '@/application/useCalendarCredential';
import type { SessionView } from '@/domain/types';
import s from './CalendarActions.module.css';

/**
 * Estado de la tutoría en Google Calendar (sincronización automática). Sin botones manuales ni .ics.
 */
export function CalendarStatus({ session, autoPending = false }: { session: SessionView; autoPending?: boolean }) {
  const { calendar } = useRepositories();
  const { account } = useSession();
  const email = account?.institutionalEmail ?? '';
  const rawLink = calendar.syncedLink(session.id, email);
  // El evento vive en la cuenta UNAL: sin authuser, Google abre la cuenta predeterminada y no lo encuentra.
  const link = rawLink && email ? `${rawLink}${rawLink.includes('?') ? '&' : '?'}authuser=${encodeURIComponent(email)}` : rawLink;
  const { broken } = useCalendarCredential(email);

  if (!calendar.enabled) {
    return (
      <p className={s.hint}>
        La sincronización con Google Calendar no está disponible en este entorno.
      </p>
    );
  }

  if (link) {
    return (
      <p className={s.hint}>
        <span className={s.done}>En tu Google Calendar (calendario Tutorias).</span>{' '}
        <a className={s.link} href={link} target="_blank" rel="noreferrer">Ver evento</a>
        {broken ? ' Puede que esté desactualizado: Google Calendar dejó de aceptar el permiso. Reconéctalo arriba.' : null}
      </p>
    );
  }

  if (autoPending) {
    return (
      <p className={s.hint}>
        Se agregará sola a tu Google Calendar (calendario Tutorias) cuando tengas el permiso conectado.
        {calendar.hasAccess(email) ? ' Sincronizando…' : ' Usa el aviso arriba para dar permiso a Google Calendar.'}
      </p>
    );
  }

  if (!calendar.hasAccess(email)) {
    return (
      <p className={s.hint}>
        Para ver esta tutoría en Google Calendar, ingresa con tu cuenta @unal.edu.co y acepta el permiso de calendario
        (aviso en esta página o al ingresar con Google).
      </p>
    );
  }

  return <p className={s.hint}>Pendiente de sincronizar con Google Calendar…</p>;
}