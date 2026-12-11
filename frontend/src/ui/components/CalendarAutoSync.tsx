import type { CalendarAutoSync as AutoSyncState } from '@/application/useCalendarAutoSync';
import { Button, Notice } from './controls';
import s from './CalendarAutoSync.module.css';

/**
 * Avisos de la sincronización con Google Calendar. No tiene controles: la sincronización corre sola en las
 * cuentas que entraron con Google. Solo aparece cuando hay algo que decir, y nunca bloquea la página.
 */
export function CalendarAutoSync({ state }: { state: AutoSyncState }) {
  if (!state.active) return null;

  const pending = state.plan.create.length + state.plan.remove.length;
  const hasNotice = state.busy || state.needsPermission || state.summary || state.errors.length > 0;
  if (!hasNotice) return null;

  return (
    <section className={s.panel} aria-label="Sincronización con Google Calendar" aria-live="polite">
      {state.busy ? <p className={s.hint}>Sincronizando con Google Calendar…</p> : null}

      {state.needsPermission ? (
        <Notice>
          <span className={s.actions}>
            {pending === 1 ? 'Falta 1 tutoría por sincronizar con Google Calendar.' : `Faltan ${pending} tutorías por sincronizar con Google Calendar.`}
            <Button size="small" tone="primary" disabled={state.busy} onClick={() => void state.reconnect()}>
              Dar permiso a Google Calendar
            </Button>
          </span>
          {state.permissionError ? <p className={s.hint}>{state.permissionError}</p> : null}
        </Notice>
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
