import { useMemo } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAsync } from '@/application/useAsync';
import { useCalendarAutoSync } from '@/application/useCalendarAutoSync';
import { calendarSyncable } from '@/domain/sessionAccess';
import type { SessionView } from '@/domain/types';
import { CalendarAutoSync } from '@/ui/components/CalendarAutoSync';
import { appUrl } from '@/ui/lib/appUrl';

/** Sincroniza la agenda con Google Calendar en toda la app (también tras pagos confirmados por webhook). */
export function CalendarSyncBanner() {
  const { account } = useSession();
  const { sessions } = useRepositories();
  const id = account?.id;
  const agenda = useAsync(() => (id ? sessions.mine(id) : Promise.resolve([])), [sessions, id]);
  const syncable = useMemo(
    () => (agenda.data ? calendarSyncable(agenda.data) as SessionView[] : undefined),
    [agenda.data],
  );

  if (!account) return null;
  return <CalendarSyncBannerInner account={account} sessions={syncable} />;
}

function CalendarSyncBannerInner({
  account,
  sessions,
}: {
  account: NonNullable<ReturnType<typeof useSession>['account']>;
  sessions: SessionView[] | undefined;
}) {
  const autoSync = useCalendarAutoSync(account, sessions, appUrl());
  return <CalendarAutoSync state={autoSync} />;
}