import { createContext, useContext, type ReactNode } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAsync } from '@/application/useAsync';
import { useCalendarAutoSync, type CalendarAutoSync } from '@/application/useCalendarAutoSync';
import type { Account } from '@/domain/types';
import { CalendarAutoSync as CalendarAutoSyncNotices } from '@/ui/components/CalendarAutoSync';
import { appUrl } from '@/ui/lib/appUrl';

/**
 * Una sola sincronización por cuenta para toda la app: el banner y «Resincronizar calendar» (Mis tutorías)
 * leen el mismo estado. Así no corren dos sincronizaciones a la vez sobre la misma agenda.
 */
const CalendarSyncContext = createContext<CalendarAutoSync | null>(null);

/** Estado de la sincronización de la cuenta actual, o null si no hay sesión. */
export function useCalendarSync(): CalendarAutoSync | null {
  return useContext(CalendarSyncContext);
}

export function CalendarSyncProvider({ children }: { children: ReactNode }) {
  const { account } = useSession();
  if (!account) return <CalendarSyncContext.Provider value={null}>{children}</CalendarSyncContext.Provider>;
  return <CalendarSyncRunner account={account}>{children}</CalendarSyncRunner>;
}

function CalendarSyncRunner({ account, children }: { account: Account; children: ReactNode }) {
  const { sessions } = useRepositories();
  const id = account.id;
  // La agenda completa (también las tutorías con pago pendiente): el hook la necesita para detectar huérfanas.
  const agenda = useAsync(() => sessions.mine(id), [sessions, id]);
  const state = useCalendarAutoSync(account, agenda.data, appUrl());
  return <CalendarSyncContext.Provider value={state}>{children}</CalendarSyncContext.Provider>;
}

/** Avisos de la sincronización (banner global). */
export function CalendarSyncBanner() {
  const state = useCalendarSync();
  return state ? <CalendarAutoSyncNotices state={state} /> : null;
}
