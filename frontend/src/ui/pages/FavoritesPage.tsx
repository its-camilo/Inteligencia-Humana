import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import { Avatar, Button, ButtonLink, Notice } from '@/ui/components/controls';
import { formatCOP, formatDay, formatRange, tutoringsDone } from '@/ui/lib/format';
import s from './FavoritesPage.module.css';

/** Tutores que sigues y las clases abiertas que tienen ahora. */
export function FavoritesPage() {
  const { favorites } = useRepositories();
  const { subjects } = useCatalog();
  const tutors = useAsync(() => favorites.list(), [favorites]);
  const offers = useAsync(() => favorites.offers(), [favorites]);
  const unfollow = useAction(favorites.unfollow);

  const stop = async (id: string) => {
    if ((await unfollow.run(id)).ok) { tutors.reload(); offers.reload(); }
  };

  return (
    <div className={`container ${s.page}`}>
      <h1 className={s.title}>Favoritos</h1>

      <section aria-labelledby="clases" className={s.section}>
        <h2 id="clases" className={s.h2}>Clases abiertas de tus tutores</h2>
        {offers.error ? <Notice tone="error">{offers.error.message}</Notice> : null}
        {offers.data?.length === 0 ? <p className={s.muted}>Tus tutores no tienen clases abiertas por ahora.</p> : null}
        <ul className={s.list}>
          {offers.data?.map((p) => (
            <li key={p.id} className={s.item}>
              <div>
                <p className={s.itemTitle}><Link to={`/publicaciones/${p.id}`}>{p.title}</Link></p>
                <p className={s.muted}>
                  {[p.author.fullName, p.subject.name, `${formatDay(p.startsAt)}, ${formatRange(p.startsAt, p.endsAt)}`,
                    `${Math.max(p.capacity - p.acceptedCount, 0)} cupos libres`, formatCOP(p.price)].join(' · ')}
                </p>
              </div>
              <ButtonLink to={`/publicaciones/${p.id}`} tone="primary" size="small">Ver clase</ButtonLink>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="tutores" className={s.section}>
        <h2 id="tutores" className={s.h2}>Tutores que sigues</h2>
        {tutors.error ? <Notice tone="error">{tutors.error.message}</Notice> : null}
        {unfollow.error ? <Notice tone="error">{unfollow.error}</Notice> : null}
        {tutors.data?.length === 0 ? (
          <div className={s.empty}>
            <p>Aún no sigues a nadie. Entra al perfil de un tutor y toca “Seguir”.</p>
            <ButtonLink to="/tutores" tone="primary" size="small">Buscar tutores</ButtonLink>
          </div>
        ) : null}
        <ul className={s.list}>
          {tutors.data?.map((t) => (
            <li key={t.id} className={s.item}>
              <div className={s.who}>
                <Avatar name={t.fullName} />
                <div>
                  <p className={s.itemTitle}><Link to={`/tutores/${t.id}`}>{t.fullName}</Link></p>
                  <p className={s.muted}>
                    {[t.tutorProfile.subjectIds.map((id) => subjects.find((x) => x.id === id)?.name).filter(Boolean).join(', '),
                      tutoringsDone(t.completedTutorings)].filter(Boolean).join(' · ')}
                  </p>
                </div>
              </div>
              <Button tone="ghost" size="small" disabled={unfollow.pending} onClick={() => stop(t.id)}>
                Dejar de seguir<span className="visually-hidden"> a {t.fullName}</span>
              </Button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
