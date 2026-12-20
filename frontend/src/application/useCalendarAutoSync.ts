import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { useRepositories } from './RepositoriesContext';
import {
  calendarEventId, canUseCalendar, planAgendaSync, sessionToEvent, syncSummary,
  type CalendarPlan, type CalendarRunCounts,
} from '@/domain/calendar';
import type { Account, SessionView } from '@/domain/types';
import { DomainError } from '@/domain/rules';

/**
 * Sincronización de las tutorías con Google Calendar.
 *
 * - Corre en toda la app (banner global) cuando hay sesión, no solo en Mis tutorías.
 * - Tras pagos por webhook, al recargar la agenda se encolan los eventos pendientes.
 * - Quita lo que ya no corresponde: canceladas, y huérfanos (sincronizadas que ya no están en la agenda porque
 *   la persona entregó su cupo o pidió devolución). Las tutorías pasadas que siguen en la agenda no se quitan.
 * - El permiso de Calendar se pide con un clic (o al ingresar con Google); no se abre ventana sola en useEffect.
 */

const AUTH_CODES = ['CALENDAR_DENIED', 'CALENDAR_NEEDS_CONSENT'];
const errorText = (e: unknown) => (e instanceof Error ? e.message : 'Error desconocido.');
const EMPTY_PLAN: CalendarPlan = { create: [], update: [], remove: [], orphans: [] };

export interface CalendarAutoSync {
  active: boolean;
  busy: boolean;
  plan: CalendarPlan;
  /** Lo que falta por hacer en Google Calendar: altas, cambios, cancelaciones y huérfanos. */
  pending: number;
  /** Google rechazó el permiso de la cuenta (token revocado o vencido) y no se ha reconectado (issue #93, punto 7). */
  credentialBroken: boolean;
  needsPermission: boolean;
  permissionError: string | null;
  errors: string[];
  summary: string | null;
  /**
   * Sincronización pedida por la persona: conecta si falta permiso (debe llamarse desde un clic), vuelve a leer
   * la agenda y corre la misma sincronización que la automática. El resultado va a `summary` y `errors`.
   */
  resync(): Promise<void>;
  dismissErrors(): void;
}

/**
 * `sessions` es la agenda completa de la cuenta, con las tutorías que tienen pago pendiente: ese filtro lo hace el
 * hook, porque las que no están en la agenda son las que sí hay que quitar del calendario.
 */
export function useCalendarAutoSync(account: Account, sessions: SessionView[] | undefined, appUrl: string): CalendarAutoSync {
  const { calendar, sessions: sessionsRepo } = useRepositories();
  const email = account.institutionalEmail;
  const active = canUseCalendar(calendar.enabled, account);

  const [busy, setBusy] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);
  const [summary, setSummary] = useState<string | null>(null);
  const [permissionError, setPermissionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  // Agenda para calcular el plan. Se actualiza al recargar la agenda o al resincronizar.
  const [agenda, setAgenda] = useState<SessionView[] | undefined>(sessions);
  const queue = useRef<Promise<void>>(Promise.resolve());
  const [, bump] = useReducer((n: number) => n + 1, 0);
  const credentialBroken = active && calendar.credentialBroken(email);

  const isSynced = useCallback((id: string) => calendar.syncedLink(id, email) !== null, [calendar, email]);
  const syncedStartsAt = useCallback((id: string) => calendar.syncedStartsAt(id, email), [calendar, email]);
  const syncedIds = useCallback(() => calendar.syncedSessionIds(email), [calendar, email]);
  const plan = useMemo(
    () => (active && agenda ? planAgendaSync(agenda, isSynced, syncedStartsAt, syncedIds(), Date.now()) : EMPTY_PLAN),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [agenda, active, isSynced, syncedStartsAt, syncedIds, version],
  );
  const pending = plan.create.length + plan.update.length + plan.remove.length + plan.orphans.length;
  const needsPermission = active && pending > 0 && !calendar.hasAccess(email);

  useEffect(() => { setAgenda(sessions); }, [sessions]);

  const syncOne = async (x: SessionView, errs: string[]): Promise<boolean> => {
    try {
      await calendar.addEvent(sessionToEvent(x, appUrl), email, { silent: true });
      return true;
    } catch (e) {
      if (e instanceof DomainError && AUTH_CODES.includes(e.code)) throw e;
      errs.push(`${x.post.title}: ${errorText(e)}`);
      return false;
    }
  };

  const work = useCallback(async (list: SessionView[]): Promise<{ counts: CalendarRunCounts; errs: string[] }> => {
    const counts: CalendarRunCounts = { created: 0, updated: 0, removed: 0, orphaned: 0, errors: 0 };
    const errs: string[] = [];
    if (!calendar.hasAccess(email)) return { counts, errs };

    const current = planAgendaSync(list, isSynced, syncedStartsAt, syncedIds(), Date.now());
    try {
      for (const x of current.create) if (await syncOne(x, errs)) counts.created++;
      for (const x of current.update) if (await syncOne(x, errs)) counts.updated++;
    } catch (e) {
      if (e instanceof DomainError && AUTH_CODES.includes(e.code)) {
        setPermissionError(errorText(e));
      } else {
        errs.push(errorText(e));
      }
    }

    for (const x of current.remove) {
      try {
        if (await calendar.removeEvent(sessionToEvent(x, appUrl), email, { silent: true })) counts.removed++;
      } catch (e) {
        errs.push(`${x.post.title}: ${errorText(e)}`);
      }
    }
    // Huérfanos: no están en la agenda, así que no hay título que mostrar; el id de sesión basta para el evento.
    for (const sessionId of current.orphans) {
      try {
        if (await calendar.removeEvent({ id: calendarEventId(sessionId), sessionId }, email, { silent: true })) counts.orphaned++;
      } catch (e) {
        errs.push(`Una tutoría que ya no está en tu agenda: ${errorText(e)}`);
      }
    }
    return { counts, errs };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- syncOne usa las mismas dependencias que este callback
  }, [calendar, email, appUrl, isSynced, syncedStartsAt, syncedIds]);

  const schedule = useCallback((list: SessionView[], report = false) => {
    setBusy((b) => b + 1);
    const next = queue.current.then(async () => {
      const { counts, errs } = await work(list);
      setErrors(errs);
      setSummary(syncSummary({ ...counts, errors: errs.length }, report));
    }).catch((e: unknown) => {
      setErrors([errorText(e)]);
    }).finally(() => {
      setBusy((b) => b - 1);
      setVersion((v) => v + 1);
    });
    queue.current = next;
    return next;
  }, [work]);

  useEffect(() => {
    if (active && sessions) void schedule(sessions);
  }, [sessions, active, schedule]);

  // Un cambio de credencial (reconexión desde Mis tutorías, o un rechazo de Google) vuelve a mostrar el aviso.
  // Si ya hay permiso, se sincroniza lo pendiente en ese momento.
  const latest = useRef({ active, agenda, schedule, email });
  latest.current = { active, agenda, schedule, email };
  useEffect(() => calendar.onChange(() => {
    bump();
    const now = latest.current;
    if (now.active && now.agenda && calendar.hasAccess(now.email)) void now.schedule(now.agenda);
  }), [calendar]);

  const resync = async () => {
    if (!active) return;
    setSummary(null);
    setPermissionError(null);
    setBusy((b) => b + 1);
    try {
      try {
        await calendar.connect(email); // sin permiso vigente abre la ventana de Google: por eso va desde el clic
      } catch (e) {
        setPermissionError(errorText(e));
        return;
      }
      let fresh: SessionView[];
      try {
        fresh = await sessionsRepo.mine(account.id);
      } catch (e) {
        setErrors([`No pudimos leer tu agenda: ${errorText(e)}`]);
        return;
      }
      setAgenda(fresh);
      await schedule(fresh, true);
    } finally {
      setBusy((b) => b - 1);
    }
  };

  return {
    active,
    busy: busy > 0,
    plan,
    pending,
    credentialBroken,
    needsPermission,
    permissionError,
    errors,
    summary,
    resync,
    dismissErrors: () => setErrors([]),
  };
}
