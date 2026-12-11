import { useEffect } from 'react';
import { useRepositories } from './RepositoriesContext';
import { useSession } from './SessionContext';
import { useAsync } from './useAsync';
import { unseenPromotions } from './promotions';

const POLL_MS = 30_000;

/**
 * HU-09: cuántas cosas esperan una respuesta mía. Suma las solicitudes directas
 * que me hicieron como tutor, mis solicitudes abiertas que ya tienen postulaciones, los cambios de
 * los cupos que me dieron desde una lista de espera.
 * Se consulta cada 30 s y al volver a la pestaña (no hay notificaciones push todavía).
 */
export function usePendingCount(): number {
  const { account } = useSession();
  const { posts, waitlist } = useRepositories();
  const id = account?.id;
  const { data, reload } = useAsync(async () => {
    if (!id) return 0;
    const [incoming, mine, turns] = await Promise.all([
      posts.incoming(id), posts.list({ authorId: id }),
      waitlist.mine().catch(() => []),
    ]);
    const waiting = mine.filter((p) => p.type === 'REQUEST' && !p.targetTutorId && p.status === 'OPEN' && p.responseCount > 0);
    return incoming.length + waiting.length + unseenPromotions(turns).length;
  }, [posts, waitlist, id]);

  useEffect(() => {
    if (!id) return;
    const timer = setInterval(reload, POLL_MS);
    window.addEventListener('focus', reload);
    return () => { clearInterval(timer); window.removeEventListener('focus', reload); };
  }, [id, reload]);

  return data ?? 0;
}
