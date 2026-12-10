import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import { formatDayShort } from '@/ui/lib/format';
import { RatingSummary, Stars } from './Rating';
import s from './Rating.module.css';

/** Reseñas visibles de un tutor, con su promedio real. */
export function TutorReviewsList({ tutorId }: { tutorId: string }) {
  const { reviews } = useRepositories();
  const data = useAsync(() => reviews.forTutor(tutorId), [reviews, tutorId]);
  if (data.error) return <p className={s.muted}>No pudimos cargar las reseñas.</p>;
  if (!data.data) return <p className={s.muted}>Cargando reseñas…</p>;
  const { average, count, results } = data.data;
  return (
    <>
      <p><RatingSummary avg={average} count={count} /></p>
      {results.length === 0 ? null : (
        <ul className={s.list}>
          {results.map((r) => (
            <li key={r.id} className={s.item}>
              <Stars rating={r.rating} />
              {r.comment ? <p className={s.comment}>{r.comment}</p> : null}
              <p className={s.who}>{r.reviewerName} · {formatDayShort(r.createdAt)}</p>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
