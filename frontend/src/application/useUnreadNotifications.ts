import { useEffect } from 'react';
import { useRepositories } from './RepositoriesContext';
import { useSession } from './SessionContext';
import { useAsync } from './useAsync';

const POLL_MS = 30_000;
/** La página de avisos lo dispara al marcar como leído, para que el contador del menú se ponga al día de inmediato. */
export const NOTIFICATIONS_CHANGED = 'ih-notifications-changed';

/** Avisos sin leer de la persona. Se consulta cada 30 s, al volver a la pestaña y cuando la página de avisos cambia algo. */
export function useUnreadNotifications(): number {
  const { account } = useSession();
  const { notifications } = useRepositories();
  const id = account?.id;
  // Un fallo del contador no debe romper el menú: se queda en 0.
  const { data, reload } = useAsync(async () => (id ? notifications.unreadCount().catch(() => 0) : 0), [notifications, id]);

  useEffect(() => {
    if (!id) return;
    const timer = setInterval(reload, POLL_MS);
    window.addEventListener('focus', reload);
    window.addEventListener(NOTIFICATIONS_CHANGED, reload);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', reload);
      window.removeEventListener(NOTIFICATIONS_CHANGED, reload);
    };
  }, [id, reload]);

  return data ?? 0;
}
