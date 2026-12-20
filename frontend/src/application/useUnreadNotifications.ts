import { useEffect } from 'react';
import { useRepositories } from './RepositoriesContext';
import { useSession } from './SessionContext';
import { useAsync } from './useAsync';

const POLL_MS = 30_000;
/** Se dispara cuando cambian los avisos (marcar leído, o llegan nuevos), para que el contador del menú se ponga al día. */
export const NOTIFICATIONS_CHANGED = 'ih-notifications-changed';

/** Avisa a los demás lectores de avisos (el contador del menú) que algo cambió. */
export const announceNotificationsChanged = () => window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));

/**
 * Vuelve a cargar cada 30 s y al regresar a la pestaña, mientras `enabled`.
 * Con la pestaña oculta no consulta: al volver a ella se pone al día de una vez.
 */
export function useRefreshWhileOpen(reload: () => void, enabled = true): void {
  useEffect(() => {
    if (!enabled) return;
    const tick = () => { if (document.visibilityState !== 'hidden') reload(); };
    const timer = setInterval(tick, POLL_MS);
    window.addEventListener('focus', reload);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', reload);
    };
  }, [enabled, reload]);
}

/** Avisos sin leer de la persona. Se consulta cada 30 s, al volver a la pestaña y cuando cambian los avisos. */
export function useUnreadNotifications(): number {
  const { account } = useSession();
  const { notifications } = useRepositories();
  const id = account?.id;
  // Un fallo del contador no debe romper el menú: se queda en 0.
  const { data, reload } = useAsync(async () => (id ? notifications.unreadCount().catch(() => 0) : 0), [notifications, id]);

  useRefreshWhileOpen(reload, Boolean(id));
  useEffect(() => {
    if (!id) return;
    window.addEventListener(NOTIFICATIONS_CHANGED, reload);
    return () => window.removeEventListener(NOTIFICATIONS_CHANGED, reload);
  }, [id, reload]);

  return data ?? 0;
}
