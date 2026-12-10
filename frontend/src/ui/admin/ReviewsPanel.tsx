import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { AdminReview, ReviewStatus } from '@/domain/types';
import { Button, Notice, Segmented, TextArea } from '@/ui/components/controls';
import { Stars } from '@/ui/components/Rating';
import { formatDayShort } from '@/ui/lib/format';
import s from './Admin.module.css';

type Filter = ReviewStatus | 'ALL';
const TABS: { value: Filter; label: string; empty: string }[] = [
  { value: 'VISIBLE', label: 'Visibles', empty: 'Todavía no hay reseñas.' },
  { value: 'HIDDEN', label: 'Ocultas', empty: 'No hay reseñas ocultas.' },
  { value: 'ALL', label: 'Todas', empty: 'Todavía no hay reseñas.' },
];

/** Moderación: ocultar una reseña con un motivo (la saca del promedio) o restaurarla. */
export function ReviewsPanel() {
  const { admin } = useRepositories();
  const [filter, setFilter] = useState<Filter>('VISIBLE');
  const list = useAsync(() => admin.reviews(filter === 'ALL' ? undefined : filter), [admin, filter]);
  const tab = TABS.find((x) => x.value === filter)!;

  return (
    <section aria-labelledby="resenas-title" className={s.stack}>
      <h2 id="resenas-title" className={s.h2}>Reseñas</h2>
      <Segmented<Filter> label="Estado de la reseña" value={filter} onChange={setFilter}
        options={TABS.map(({ value, label }) => ({ value, label }))} />
      {list.error ? <Notice tone="error">{list.error.message}</Notice> : null}
      {list.loading && !list.data ? <p className={s.muted}>Cargando…</p> : null}
      {list.data?.length === 0 ? <p className={s.muted}>{tab.empty}</p> : null}
      <ul className={s.cards}>
        {list.data?.map((r) => <ReviewCard key={r.id} review={r} onDone={list.reload} />)}
      </ul>
    </section>
  );
}

function ReviewCard({ review: r, onDone }: { review: AdminReview; onDone(): void }) {
  const { admin } = useRepositories();
  const moderate = useAction(admin.moderateReview);
  const [hiding, setHiding] = useState(false);
  const [reason, setReason] = useState('');
  const tooShort = reason.trim().length < 5;
  const hidden = r.status === 'HIDDEN';

  const decide = async (hide: boolean) => {
    if ((await moderate.run(r.id, { hide, reason })).ok) { setHiding(false); setReason(''); onDone(); }
  };

  return (
    <li className={s.card}>
      <div>
        <h3 className={s.name}><Stars rating={r.rating} /> para {r.tutor}</h3>
        <p className={s.muted}>{r.reviewer} · {r.postTitle} · {formatDayShort(r.createdAt)}{hidden ? ' · Oculta' : ''}</p>
      </div>
      <p>{r.comment || <span className={s.muted}>Sin comentario.</span>}</p>
      {hidden && r.moderationReason ? <p className={s.muted}>Motivo: {r.moderationReason}{r.moderatedBy ? ` (${r.moderatedBy})` : ''}</p> : null}

      {hiding ? (
        <div className={s.stack}>
          <TextArea label="Motivo (queda en el registro)" value={reason} maxLength={300} rows={2}
            hint="Mínimo 5 caracteres." onChange={(e) => setReason(e.target.value)} />
          <div className={s.row}>
            <Button tone="danger" size="small" disabled={moderate.pending || tooShort} onClick={() => decide(true)}>Ocultar reseña</Button>
            <Button tone="ghost" size="small" onClick={() => setHiding(false)}>Cancelar</Button>
          </div>
        </div>
      ) : (
        <div className={s.row}>
          {hidden
            ? <Button tone="primary" size="small" disabled={moderate.pending} onClick={() => decide(false)}>Restaurar</Button>
            : <Button tone="ghost" size="small" onClick={() => setHiding(true)}>Ocultar…</Button>}
        </div>
      )}
      {moderate.error ? <Notice tone="error">{moderate.error}</Notice> : null}
    </li>
  );
}
