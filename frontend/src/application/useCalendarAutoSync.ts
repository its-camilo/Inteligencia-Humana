import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRepositories } from './RepositoriesContext';
import { planCalendarSync, isDemoAccount, sessionToEvent, type CalendarSyncPlan } from '@/domain/calendar';
import type { Account, SessionView } from '@/domain/types';
import { DomainError } from '@/domain/rules';

/**
 * Sincronización automática de las tutorías con Google Calendar.
 *
 * - Corre en toda la app (banner global) cuando hay sesión, no solo en Mis tutorías.
 * - Tras pagos por webhook, al recargar la agenda se encolan los eventos pendientes.
 * - El permiso de Calendar se pide con un clic (o al ingresar con Google); no se abre ventana sola en useEffect.
 */

const AUTH_CODES = ['CALENDAR_DENIED', 'CALENDAR_NEEDS_CONSENT'];
const errorText = (e: unknown) => (e instanceof Error ? e.message : 'Error desconocido.');

export interface CalendarAutoSync {
  active: boolean;
  busy: boolean;
  plan: CalendarSyncPlan;
  needsPermission: boolean;
  permissionError: string | null;
  errors: string[];
  summary: string | null;
  reconnect(): Promise<void>;
  dismissErrors(): void;
}

export function useCalendarAutoSync(account: Account, sessions: SessionView[] | undefined, appUrl: string): CalendarAutoSync {
  const { calendar } = useRepositories();
  const email = account.institutionalEmail;
  const active = calendar.enabled && !isDemoAccount(account);

  const [busy, setBusy] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);
  const [summary, setSummary] = useState<string | null>(null);
  const [permissionError, setPermissionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const queue = useRef<Promise<void>>(Promise.resolve());

  const isSynced = useCallback((id: string) => calendar.syncedLink(id, email) !== null, [calendar, email]);
  const syncedStartsAt = useCallback((id: string) => calendar.syncedStartsAt(id, email), [calendar, email]);
  const plan = useMemo(
    () => (active && sessions ? planCalendarSync(sessions, isSynced, syncedStartsAt, Date.now()) : { create: [], update: [], remove: [] }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sessions, active, isSynced, syncedStartsAt, version],
  );
  const pending = plan.create.length + plan.update.length + plan.remove.length;
  const needsPermission = active && pending > 0 && !calendar.hasAccess(email);

  const syncOne = async (x: SessionView, errs: string[]) => {
    try {
      await calendar.addEvent(sessionToEvent(x, appUrl), email, { silent: true });
    } catch (e) {
      if (e instanceof DomainError && AUTH_CODES.includes(e.code)) throw e;
      errs.push(`${x.post.title}: ${errorText(e)}`);
    }
  };

  const work = useCallback(async (list: SessionView[]) => {
    const current = planCalendarSync(list, isSynced, syncedStartsAt, Date.now());
    const errs: string[] = [];
    let created = 0;
    let updated = 0;
    let removed = 0;

    if (!calendar.hasAccess(email)) {
      setVersion((v) => v + 1);
      return;
    }

    try {
      for (const x of current.create) {
        await syncOne(x, errs);
        created++;
      }
      for (const x of current.update) {
        await syncOne(x, errs);
        updated++;
      }
    } catch (e) {
      if (e instanceof DomainError && AUTH_CODES.includes(e.code)) {
        setPermissionError(errorText(e));
      } else {
        errs.push(errorText(e));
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
      updated ? `${updated} ${updated === 1 ? 'tutoría actualizada' : 'tutorías actualizadas'} en Google Calendar` : '',
      removed ? `${removed} ${removed === 1 ? 'cancelada quitada' : 'canceladas quitadas'} de Google Calendar` : '',
    ].filter(Boolean);
    setSummary(parts.length ? `${parts.join('; ')}.` : null);
    setVersion((v) => v + 1);
  }, [calendar, email, appUrl, isSynced, syncedStartsAt]);

  const schedule = useCallback((list: SessionView[]) => {
    setBusy((b) => b + 1);
    const next = queue.current.then(() => work(list)).catch((e: unknown) => {
      setErrors([errorText(e)]);
    }).finally(() => setBusy((b) => b - 1));
    queue.current = next;
    return next;
  }, [work]);

  useEffect(() => {
    if (active && sessions) void schedule(sessions);
  }, [sessions, active, schedule]);

  const reconnect = async () => {
    if (!active || !sessions) return;
    setSummary(null);
    setPermissionError(null);
    try {
      await calendar.connect(email);
    } catch (e) {
      setPermissionError(errorText(e));
      return;
    }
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