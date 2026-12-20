import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import { announceNotificationsChanged, useRefreshWhileOpen } from '@/application/useUnreadNotifications';
import type { AppNotification } from '@/domain/types';
import { LoadError } from '@/ui/components/LoadError';
import { Button, Notice } from '@/ui/components/controls';
import { formatDayShort, formatTime } from '@/ui/lib/format';
import s from './NotificationsPage.module.css';

/** Centro de notificaciones: solicitudes, aceptaciones, cancelaciones y recordatorios, con los no leídos resaltados. */
export function NotificationsPage() {
  const { notifications } = useRepositories();
  const list = useAsync(() => notifications.list(), [notifications]);
  const mark = useAction(async (id: string) => { await notifications.markRead(id); list.reload(); announceNotificationsChanged(); });
  const markAll = useAction(async () => { await notifications.markAllRead(); list.reload(); announceNotificationsChanged(); });
  const unread = list.data?.unreadCount ?? 0;

  // Los avisos nuevos aparecen sin recargar la página: se consulta la lista cada 30 s y al volver a la pestaña.
  useRefreshWhileOpen(list.reload);
  // Si la lista trae otro número de no leídos (llegó uno nuevo), el contador del menú se pone al día de inmediato.
  const lastUnread = useRef<number | null>(null);
  useEffect(() => {
    if (list.data === undefined) return;
    if (lastUnread.current !== null && lastUnread.current !== unread) announceNotificationsChanged();
    lastUnread.current = unread;
  }, [list.data, unread]);

  if (list.error && !list.data) {
    return (
      <div className={`container ${s.page}`}>
        <LoadError level={1} title="No pudimos cargar tus avisos." error={list.error}
          onRetry={list.reload} retrying={list.loading} />
      </div>
    );
  }

  return (
    <div className={`container ${s.page}`}>
      <header className={s.head}>
        <h1 className={s.title}>Avisos</h1>
        {unread > 0 ? (
          <Button tone="ghost" size="small" disabled={markAll.pending} onClick={() => { void markAll.run(); }}>
            Marcar todo como leído ({unread})
          </Button>
        ) : null}
      </header>
      {/* Lectores de pantalla: anuncia cuántos quedan sin leer cuando cambia, sin mover el foco. */}
      <p className="visually-hidden" role="status">
        {list.data ? (unread === 0 ? 'No tienes avisos sin leer.' : `${unread} ${unread === 1 ? 'aviso sin leer' : 'avisos sin leer'}.`) : ''}
      </p>

      {/* Ya había avisos en pantalla y falló una actualización: se conservan y se avisa. */}
      {list.error && list.data ? <Notice tone="error">No pudimos actualizar tus avisos. Lo intentaremos de nuevo en un momento.</Notice> : null}
      {mark.error || markAll.error ? <Notice tone="error">{mark.error ?? markAll.error}</Notice> : null}
      {list.loading && !list.data ? <p className={s.muted}>Cargando…</p> : null}
      {list.data && list.data.results.length === 0 ? (
        <p className={s.muted}>No tienes avisos todavía. Aquí verás solicitudes, aceptaciones, cancelaciones y recordatorios de tus tutorías.</p>
      ) : null}

      <ul className={s.list} aria-label="Avisos">
        {list.data?.results.map((n) => <Item key={n.id} n={n} onRead={(id) => { void mark.run(id); }} />)}
      </ul>
    </div>
  );
}

function Item({ n, onRead }: { n: AppNotification; onRead(id: string): void }) {
  const open = () => { if (!n.read) onRead(n.id); };
  return (
    <li className={s.item} data-read={n.read}>
      <span className={s.dot} aria-hidden="true" />
      <div>
        {n.link.startsWith('/')
          ? <Link to={n.link} className={s.itemTitle} onClick={open}>{n.title}</Link>
          : <span className={s.itemTitle}>{n.title}</span>}
        {!n.read ? <span className="visually-hidden"> (sin leer)</span> : null}
        {n.body ? <p className={s.body}>{n.body}</p> : null}
        {!n.read ? (
          // Varios avisos tienen este mismo botón: el nombre accesible dice cuál marca.
          <button type="button" className={s.linkButton} onClick={open} aria-label={`Marcar como leído: ${n.title}`}>
            Marcar como leído
          </button>
        ) : null}
      </div>
      <time className={s.when} dateTime={n.createdAt}>{formatDayShort(n.createdAt)}, {formatTime(n.createdAt)}</time>
    </li>
  );
}
