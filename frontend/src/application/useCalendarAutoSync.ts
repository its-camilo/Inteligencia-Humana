import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRepositories } from './RepositoriesContext';
import { isGoogleSignIn } from './calendarSignIn';
import { planCalendarSync, isDemoAccount, sessionToEvent, shouldAskPermission, type CalendarSyncPlan } from '@/domain/calendar';
import type { Account, SessionView } from '@/domain/types';
import { DomainError } from '@/domain/rules';

/**
 * Sincronización automática de las tutorías con Google Calendar. No tiene interruptor:
 * corre sola en las cuentas que entraron con Google.
 *
 * - Al entrar a Mis tutorías y después de cada acción (cancelar, aceptar, pagar, reprogramar) se sincroniza.
 * - Si falta el permiso y hay algo por sincronizar, se pide a Google una vez. Si Google lo rechaza o el
 *   navegador bloquea la ventana, se muestra un aviso y no se vuelve a abrir sola en esta pantalla.
 * - Las ejecuciones se encolan para que dos sincronizaciones no compitan por el mismo evento.
 */

const AUTH_CODES = ['CALENDAR_DENIED', 'CALENDAR_NEEDS_CONSENT'];
const errorText = (e: unknown) => (e instanceof Error ? e.message : 'Error desconocido.');

export interface CalendarAutoSync {
  /** Sincroniza: Google configurado, cuenta real y sesión iniciada con Google. */
  active: boolean;
  busy: boolean;
  /** Tutorías que esperan sincronizarse (agregar o quitar). */
  plan: CalendarSyncPlan;
  /** Hay pendientes y falta el permiso de Google en este navegador. */
  needsPermission: boolean;
  /** Por qué Google no dio el permiso (rechazo, ventana cerrada o bloqueada). Null si no hubo fallo. */
  permissionError: string | null;
  errors: string[];
  summary: string | null;
  /** Pide el permiso con un clic. Después sincroniza. */
  reconnect(): Promise<void>;
  dismissErrors(): void;
}

export function useCalendarAutoSync(account: Account, sessions: SessionView[] | undefined, appUrl: string): CalendarAutoSync {
  const { calendar } = useRepositories();
  const email = account.institutionalEmail;
  const active = calendar.enabled && !isDemoAccount(account) && isGoogleSignIn(account.id);

  const [busy, setBusy] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);
  const [summary, setSummary] = useState<string | null>(null);
  const [permissionError, setPermissionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const queue = useRef<Promise<void>>(Promise.resolve());
  // Google rechazó o se cerró la ventana: no se vuelve a abrir sola en esta pantalla.
  const refused = useRef(false);

  const isSynced = useCallback((id: string) => calendar.syncedLink(id, email) !== null, [calendar, email]);
  // `version` recalcula el plan tras cada ejecución, porque el enlace sincronizado vive en localStorage.
  const plan = useMemo(
    () => (active && sessions ? planCalendarSync(sessions, isSynced, Date.now()) : { create: [], remove: [] }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sessions, active, isSynced, version],
  );
  const pending = plan.create.length + plan.remove.length;
  const needsPermission = active && pending > 0 && !calendar.hasAccess(email);

  /** Pide permiso si hace falta, crea lo pendiente y quita lo cancelado. Todo lo demás corre en silencio. */
  const work = useCallback(async (list: SessionView[]) => {
    const current = planCalendarSync(list, isSynced, Date.now());
    const errs: string[] = [];
    let created = 0;
    let removed = 0;

    const missing = current.create.length + current.remove.length;
    if (shouldAskPermission({ pending: missing, hasAccess: calendar.hasAccess(email), refused: refused.current })) {
      try {
        await calendar.connect(email);
        setPermissionError(null);
      } catch (e) {
        refused.current = true;
        setPermissionError(errorText(e));
      }
    }

    if (current.create.length && calendar.hasAccess(email)) {
      for (const x of current.create) {
        try {
          await calendar.addEvent(sessionToEvent(x, appUrl), email, { silent: true });
          created++;
        } catch (e) {
          // Sin permiso el aviso ya está arriba: no se repite por cada tutoría.
          if (e instanceof DomainError && AUTH_CODES.includes(e.code)) break;
          errs.push(`${x.post.title}: ${errorText(e)}`);
        }
      }
    }
    for (const x of current.remove) {
      try {
        if (await calendar.removeEvent(sessionToEvent(x, appUrl), email, { silent: true })) removed++;
      } catch (e) {
        errs.push(`${x.post.title}: ${errorText(e)}`);
      }
    }

    setErrors(errs);
    const parts = [
      created ? `${created} ${created === 1 ? 'tutoría agregada' : 'tutorías agregadas'} a Google Calendar` : '',
      removed ? `${removed} ${removed === 1 ? 'cancelada quitada' : 'canceladas quitadas'} de Google Calendar` : '',
    ].filter(Boolean);
    setSummary(parts.length ? `${parts.join('; ')}.` : null);
    setVersion((v) => v + 1);
  }, [calendar, email, appUrl, isSynced]);

  /** Encola una ejecución. Las ejecuciones corren una tras otra. */
  const schedule = useCallback((list: SessionView[]) => {
    setBusy((b) => b + 1);
    const next = queue.current.then(() => work(list)).catch((e: unknown) => {
      setErrors([errorText(e)]);
    }).finally(() => setBusy((b) => b - 1));
    queue.current = next;
    return next;
  }, [work]);

  // Al entrar y cada vez que cambian las tutorías (acciones del usuario): sin ventana si no hace falta.
  useEffect(() => {
    if (active && sessions) void schedule(sessions);
  }, [sessions, active, schedule]);

  const reconnect = async () => {
    if (!active || !sessions) return;
    setSummary(null);
    // Dentro del clic: aquí el navegador deja abrir la ventana de Google.
    try {
      await calendar.connect(email);
    } catch (e) {
      refused.current = true;
      setPermissionError(errorText(e));
      return;
    }
    refused.current = false;
    setPermissionError(null);
    await schedule(sessions);
  };

  return {
    active,
    busy: busy > 0,
    plan,
    needsPermission,
    permissionError,
    errors,
    summary,
    reconnect,
    dismissErrors: () => setErrors([]),
  };
}
