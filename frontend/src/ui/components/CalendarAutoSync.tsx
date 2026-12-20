import { Link } from 'react-router-dom';
import type { CalendarAutoSync as AutoSyncState } from '@/application/useCalendarAutoSync';
import { Button, Notice } from './controls';
import s from './CalendarAutoSync.module.css';

/**
 * Avisos de la sincronización con Google Calendar. La sincronización corre sola cuando hay permiso.
 * Solo aparece cuando hay algo que decir.
 */
export function CalendarAutoSync({ state }: { state: AutoSyncState }) {
  if (!state.active) return null;

  const hasNotice = state.busy || state.needsPermission || state.summary || state.errors.length > 0 || state.credentialBroken
    || state.permissionError;
  if (!hasNotice) return null;

  return (
    <section className={s.panel} aria-label="Sincronización con Google Calendar" aria-live="polite">
      {state.busy ? <p className={s.hint}>Sincronizando con Google Calendar…</p> : null}

      {state.credentialBroken ? (
        <Notice tone="error">
          Google Calendar dejó de aceptar el permiso de tu cuenta: tus tutorías no se están sincronizando.{' '}
          <Link to="/mis-tutorias">Reconéctalo en Mis tutorías</Link>.
        </Notice>
      ) : null}

      {state.needsPermission ? (
        <Notice>
          <span className={s.actions}>
            {state.pending === 1 ? 'Falta 1 tutoría por sincronizar con Google Calendar.' : `Faltan ${state.pending} tutorías por sincronizar con Google Calendar.`}
            <Button size="small" tone="primary" disabled={state.busy} onClick={() => void state.resync()}>
              Dar permiso a Google Calendar
            </Button>
          </span>
          {state.permissionError ? <p className={s.hint}>{state.permissionError}</p> : null}
        </Notice>
      ) : null}

      {state.permissionError && !state.needsPermission ? (
        <Notice tone="error">{state.permissionError}</Notice>
      ) : null}

      {state.summary ? <Notice tone="success">{state.summary}</Notice> : null}

      {state.errors.length ? (
        <Notice tone="error">
          <span className={s.actions}>
            {state.errors.length === 1 ? 'No se pudo sincronizar una tutoría:' : `No se pudieron sincronizar ${state.errors.length} tutorías:`}
            <button type="button" className={s.dismiss} onClick={state.dismissErrors}>Entendido</button>
          </span>
          <ul className={s.errors}>
            {state.errors.map((e) => <li key={e}>{e}</li>)}
          </ul>
        </Notice>
      ) : null}
    </section>
  );
}
