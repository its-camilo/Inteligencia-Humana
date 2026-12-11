import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRepositories } from './RepositoriesContext';
import { planCalendarSync, isDemoAccount, sessionToEvent, type CalendarSyncPlan } from '@/domain/calendar';
import type { Account, SessionView } from '@/domain/types';
import { DomainError } from '@/domain/rules';

/**
 * Sincronización automática de las tutorías con Google Calendar.
 *
 * Reglas de permisos:
 * - Solo el clic del usuario (`interactive`) puede abrir la ventana de Google.
 * - Al cargar la página se trabaja en silencio: si falta permiso, se avisa con un botón para reconectar.
 * - Las ejecuciones se encolan para que dos sincronizaciones no compitan por el mismo evento.
 */

const PREF_PREFIX = 'ih-calendar-auto-v1:';

export function readAutoSync(accountId: string): boolean {
  try { return localStorage.getItem(PREF_PREFIX + accountId) === '1'; } catch { return false; }
}

function writeAutoSync(accountId: string, on: boolean) {
  try {
    if (on) localStorage.setItem(PREF_PREFIX + accountId, '1');
    else localStorage.removeItem(PREF_PREFIX + accountId);
  } catch { /* sin almacenamiento: la preferencia dura solo en esta pestaña */ }
}

const AUTH_CODES = ['CALENDAR_DENIED', 'CALENDAR_NEEDS_CONSENT'];
const errorText = (e: unknown) => (e instanceof Error ? e.message : 'Error desconocido.');

export interface CalendarAutoSync {
  /** Falso con datos de ejemplo, sin Google configurado o en la cuenta demo. */
  supported: boolean;
  enabled: boolean;
  connected: boolean;
  busy: boolean;
  /** Tutorías programadas que esperan sincronizarse. */
  plan: CalendarSyncPlan;
  /** Hay pendientes y falta el permiso: la página ofrece reconectar. */
  needsReconnect: boolean;
  errors: string[];
  summary: string | null;
  toggle(): Promise<void>;
  reconnect(): Promise<void>;
  dismissErrors(): void;
}

export function useCalendarAutoSync(account: Account, sessions: SessionView[] | undefined, appUrl: string): CalendarAutoSync {
  const { calendar } = useRepositories();
  const accountId = account.id;
  const email = account.institutionalEmail;
  const supported = calendar.enabled && !isDemoAccount(account);

  const [enabled, setEnabled] = useState(() => readAutoSync(accountId));
  const [busy, setBusy] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);
  const [summary, setSummary] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const queue = useRef<Promise<void>>(Promise.resolve());

  const connected = supported && calendar.hasAccess(email);
  // `version` fuerza el recálculo tras cada ejecución, porque el enlace sincronizado vive en localStorage.
  const plan = useMemo(
    () => (supported && sessions ? planCalendarSync(sessions, (id) => calendar.syncedLink(id, email) !== null, Date.now()) : { create: [], remove: [] }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sessions, supported, calendar, email, version],
  );

  /** Crea lo pendiente (si `create`) y quita lo cancelado. Nunca abre ventana. */
  const work = useCallback(async (list: SessionView[], create: boolean) => {
    const current = planCalendarSync(list, (id) => calendar.syncedLink(id, email) !== null, Date.now());
    const errs: string[] = [];
    let created = 0;
    let removed = 0;

    if (create && current.create.length && calendar.hasAccess(email)) {
      for (const x of current.create) {
        try {
          await calendar.addEvent(sessionToEvent(x, appUrl), email, { silent: true });
          created++;
        } catch (e) {
          errs.push(`${x.post.title}: ${errorText(e)}`);
          if (e instanceof DomainError && AUTH_CODES.includes(e.code)) break;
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
  }, [calendar, email, appUrl]);

  /** Encola una ejecución. Las ejecuciones corren una tras otra. */
  const schedule = useCallback((list: SessionView[], create: boolean) => {
    setBusy((b) => b + 1);
    const next = queue.current.then(() => work(list, create)).catch((e: unknown) => {
      setErrors([errorText(e)]);
    }).finally(() => setBusy((b) => b - 1));
    queue.current = next;
    return next;
  }, [work]);

  // Al entrar o cuando cambian las sesiones: silencioso. Quitar canceladas corre siempre.
  useEffect(() => {
    if (supported && sessions) void schedule(sessions, readAutoSync(accountId));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessions, supported]);

  const toggle = async () => {
    const on = !enabled;
    writeAutoSync(accountId, on);
    setEnabled(on);
    setSummary(null);
    if (!on || !supported || !sessions) return;
    // Un clic: aquí sí se puede pedir el permiso, una vez.
    try {
      await calendar.connect(email);
    } catch (e) {
      setErrors([errorText(e)]);
      return;
    }
    await schedule(sessions, true);
  };

  const reconnect = async () => {
    if (!supported || !sessions) return;
    setSummary(null);
    try {
      await calendar.connect(email);
    } catch (e) {
      setErrors([errorText(e)]);
      return;
    }
    await schedule(sessions, true);
  };

  return {
    supported,
    enabled: enabled && supported,
    connected,
    busy: busy > 0,
    plan,
    needsReconnect: supported && enabled && !connected && plan.create.length > 0,
    errors,
    summary,
    toggle,
    reconnect,
    dismissErrors: () => setErrors([]),
  };
}
