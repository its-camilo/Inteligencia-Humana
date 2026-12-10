import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import { NOTIFICATIONS_CHANGED } from '@/application/useUnreadNotifications';
import type { AppNotification } from '@/domain/types';
import { Button, Notice } from '@/ui/components/controls';
import { formatDayShort, formatTime } from '@/ui/lib/format';
import s from './NotificationsPage.module.css';

const changed = () => window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));

/** Centro de notificaciones: solicitudes, aceptaciones, cancelaciones y recordatorios, con los no leídos resaltados. */
export function NotificationsPage() {
  const { notifications } = useRepositories();
  const list = useAsync(() => notifications.list(), [notifications]);
  const mark = useAction(async (id: string) => { await notifications.markRead(id); list.reload(); changed(); });
  const markAll = useAction(async () => { await notifications.markAllRead(); list.reload(); changed(); });
  const unread = list.data?.unreadCount ?? 0;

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

      {list.error ? <Notice tone="error">{list.error.message}</Notice> : null}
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
        {!n.read ? <button type="button" className={s.linkButton} onClick={open}>Marcar como leído</button> : null}
      </div>
      <time className={s.when} dateTime={n.createdAt}>{formatDayShort(n.createdAt)}, {formatTime(n.createdAt)}</time>
    </li>
  );
}
