import { useId, useState, type FormEvent } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction } from '@/application/useAsync';
import { canReview } from '@/domain/sessionAccess';
import type { MyReview, SessionView } from '@/domain/types';
import { Button, Notice, TextArea } from '@/ui/components/controls';
import { ratingLine, starsText } from '@/ui/lib/format';
import s from './Rating.module.css';

/** "★★★★☆ 4.5 de 5 (3 reseñas)". Sin reseñas dice "Sin reseñas todavía", nunca 0. */
export function RatingSummary({ avg, count }: { avg: number | null | undefined; count: number | undefined }) {
  const has = avg != null && !!count;
  return (
    <span className={s.summary}>
      {has ? <span className={s.stars} aria-hidden="true">{starsText(avg)}</span> : null}
      <span>{ratingLine(avg, count)}</span>
    </span>
  );
}

export function Stars({ rating }: { rating: number }) {
  return <span className={s.stars} role="img" aria-label={`${rating} de 5 estrellas`}>{starsText(rating)}</span>;
}

/** Elige de 1 a 5 estrellas con botones de opción (se maneja con teclado y lector de pantalla). */
function StarPicker({ value, onChange }: { value: number; onChange(v: number): void }) {
  const name = useId();
  const [hover, setHover] = useState(0);
  return (
    <fieldset className={s.picker} onMouseLeave={() => setHover(0)}>
      <legend className={s.legend}>Tu calificación</legend>
      {[1, 2, 3, 4, 5].map((n) => (
        <span key={n} onMouseEnter={() => setHover(n)}>
          <input id={`${name}-${n}`} type="radio" name={name} value={n} checked={value === n} onChange={() => onChange(n)} />
          <label htmlFor={`${name}-${n}`} data-on={n <= (hover || value)}>
            ★<span className="visually-hidden"> {n} {n === 1 ? 'estrella' : 'estrellas'}</span>
          </label>
        </span>
      ))}
    </fieldset>
  );
}

/**
 * En una tutoría realizada: el aprendiz califica al tutor una sola vez. Quien enseña no lo ve.
 * Si la administración ocultó la reseña, quien la escribió lo sabe pero no puede escribir otra.
 */
export function ReviewBox({ session, onDone }: { session: SessionView; onDone(): void }) {
  const { reviews } = useRepositories();
  const send = useAction(reviews.create);
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState('');
  const [touched, setTouched] = useState(false);
  const [saved, setSaved] = useState<MyReview | null>(null);
  const mine = session.myReview ?? saved;

  // Solo el aprendiz de una tutoría realizada, y no si quedó registrado como ausente (HU-21).
  if (!canReview(session)) return null;

  if (mine) {
    return (
      <div className={s.box} data-hidden={mine.status === 'HIDDEN'}>
        <p><strong>Tu reseña:</strong> <Stars rating={mine.rating} /></p>
        {mine.comment ? <p className={s.comment}>{mine.comment}</p> : null}
        {mine.status === 'HIDDEN' ? <p className={s.muted}>La administración ocultó esta reseña por incumplir los términos.</p> : null}
      </div>
    );
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (rating < 1) return;
    const r = await send.run(session.id, rating, comment);
    if (r.ok) { setSaved(r.value); onDone(); }
  };

  return (
    <form className={s.box} onSubmit={submit} noValidate>
      <p><strong>¿Cómo te fue?</strong> Califica al tutor.</p>
      <StarPicker value={rating} onChange={setRating} />
      {touched && rating < 1 ? <p role="alert" className={s.muted}>Elige de 1 a 5 estrellas.</p> : null}
      <TextArea label="Comentario (opcional)" value={comment} maxLength={500} rows={3}
        hint="No escribas teléfonos ni correos: los ocultamos." onChange={(e) => setComment(e.target.value)} />
      {send.error ? <Notice tone="error">{send.error}</Notice> : null}
      <Button type="submit" tone="primary" size="small" disabled={send.pending}>
        {send.pending ? 'Enviando…' : 'Enviar reseña'}
      </Button>
    </form>
  );
}
