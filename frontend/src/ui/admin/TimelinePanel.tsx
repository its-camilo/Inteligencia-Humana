import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import type { PostTimeline, TimelineEvent, TimelineKind } from '@/domain/types';
import { Button, Notice, SelectField, TextField } from '@/ui/components/controls';
import { formatCOP } from '@/ui/lib/format';
import s from './Admin.module.css';

export const KIND_LABEL: Record<TimelineKind, string> = {
  PUBLICACION: 'Publicación',
  POSTULACION: 'Postulación',
  PAGO: 'Pago',
  TUTORIA: 'Tutoría',
  CANCELACION: 'Cancelación',
  REPROGRAMACION: 'Reprogramación',
  RESENA: 'Reseña',
  REEMBOLSO: 'Reembolso',
  PAGO_TUTOR: 'Pago a tutor',
  ADMIN: 'Administración',
};

const when = new Intl.DateTimeFormat('es-CO', { dateStyle: 'medium', timeStyle: 'short' });
const POST_TYPE = { REQUEST: 'Solicitud', OFFER: 'Oferta' } as const;

/** Línea de tiempo de una publicación: qué pasó, cuándo y quién lo hizo. Solo lectura, solo administración local. */
export function TimelinePanel() {
  const { admin } = useRepositories();
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [postId, setPostId] = useState<string | null>(null);
  const [kind, setKind] = useState('');
  const posts = useAsync(() => admin.timelinePosts(query || undefined), [admin, query]);
  const timeline = useAsync<PostTimeline | undefined>(
    () => (postId ? admin.timeline(postId) : Promise.resolve(undefined)), [admin, postId]);

  const events = (timeline.data?.events ?? []).filter((e) => !kind || e.kind === kind);

  return (
    <section aria-labelledby="timeline-title" className={s.stack}>
      <h2 id="timeline-title" className={s.h2}>Trazabilidad</h2>
      <p className={s.muted}>
        Línea de tiempo de una publicación: postulaciones, pagos, tutorías, cancelaciones, reprogramaciones,
        reseñas, reembolsos y pagos a tutores. Solo la administración local la ve.
      </p>

      <form className={s.filters} onSubmit={(e) => { e.preventDefault(); setQuery(text.trim()); }}>
        <TextField label="Buscar publicación" value={text} maxLength={80} placeholder="Título, autor o materia"
          onChange={(e) => setText(e.target.value)} />
        <Button type="submit" tone="ghost" size="small">Buscar</Button>
      </form>

      {posts.error ? <Notice tone="error">{posts.error.message}</Notice> : null}
      {posts.loading && !posts.data ? <p className={s.muted}>Cargando publicaciones…</p> : null}
      {posts.data?.length === 0 ? <p className={s.muted}>No hay publicaciones con ese texto.</p> : null}
      {posts.data?.length ? (
        <ul className={s.postPick} aria-label="Publicaciones">
          {posts.data.map((p) => (
            <li key={p.id}>
              <button type="button" className={s.pick} aria-pressed={postId === p.id}
                onClick={() => { setPostId(p.id); setKind(''); }}>
                <span className={s.pickTitle}>{p.title}</span>
                <span className={s.muted}>{POST_TYPE[p.type]} · {p.author} · {p.subject} · {when.format(new Date(p.startsAt))}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      {timeline.error ? <Notice tone="error">{timeline.error.message}</Notice> : null}
      {timeline.loading && postId && !timeline.data ? <p className={s.muted}>Cargando la línea de tiempo…</p> : null}

      {timeline.data ? (
        <article className={s.card} aria-labelledby="timeline-post">
          <h3 id="timeline-post" className={s.h3}>{timeline.data.post.title}</h3>
          <p className={s.muted}>
            {POST_TYPE[timeline.data.post.type]} de {timeline.data.post.author} · {timeline.data.post.subject} ·
            {' '}{formatCOP(timeline.data.post.price)} ·
            {' '}estado actual: {timeline.data.post.status}
          </p>
          <SelectField label="Tipo de evento" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">Todos</option>
            {(Object.keys(KIND_LABEL) as TimelineKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </SelectField>
          {events.length === 0 ? <p className={s.muted}>No hay eventos con ese filtro.</p> : (
            <ol className={s.timeline} aria-label="Eventos en orden cronológico">
              {events.map((e, i) => <EventRow key={`${e.at ?? 'none'}-${i}`} event={e} />)}
            </ol>
          )}
        </article>
      ) : null}
    </section>
  );
}

function EventRow({ event: e }: { event: TimelineEvent }) {
  return (
    <li className={s.event} data-kind={e.kind}>
      <time className={s.when} dateTime={e.at ?? undefined}>{e.at ? when.format(new Date(e.at)) : 'Sin fecha guardada'}</time>
      <div>
        <p className={s.eventLabel}><span className={s.badge}>{KIND_LABEL[e.kind]}</span> {e.label}</p>
        {e.detail ? <p className={s.muted}>{e.detail}</p> : null}
        {e.actor ? <p className={s.muted}>Por: {e.actor}</p> : null}
      </div>
    </li>
  );
}
