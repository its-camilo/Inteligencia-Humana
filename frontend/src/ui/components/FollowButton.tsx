import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import { Notice } from './controls';
import s from './FollowButton.module.css';

/** La estrella de un tutor: seguirlo para ver sus clases nuevas en Favoritos. */
export function FollowButton({ tutorId, name }: { tutorId: string; name: string }) {
  const { favorites } = useRepositories();
  const mine = useAsync(() => favorites.list(), [favorites]);
  const follow = useAction(favorites.follow);
  const unfollow = useAction(favorites.unfollow);
  const following = !!mine.data?.some((t) => t.id === tutorId);
  const busy = follow.pending || unfollow.pending || (mine.loading && !mine.data);

  const toggle = async () => {
    const r = following ? await unfollow.run(tutorId) : await follow.run(tutorId);
    if (r.ok) mine.reload();
  };

  return (
    <div className={s.wrap}>
      <button type="button" className={s.star} aria-pressed={following} disabled={busy} onClick={toggle}>
        <span aria-hidden="true">{following ? '★' : '☆'}</span>
        {following ? 'Siguiendo' : 'Seguir'}
        <span className="visually-hidden"> a {name}</span>
      </button>
      {follow.error ?? unfollow.error ? <Notice tone="error">{follow.error ?? unfollow.error}</Notice> : null}
    </div>
  );
}
