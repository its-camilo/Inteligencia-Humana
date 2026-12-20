import { useMemo, useState, type FormEvent } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import type { PostEditChanges } from '@/domain/ports';
import { editBlock, lockExplanation, lockedFields, type LockedField } from '@/domain/postEdit';
import { CAPACITY_MAX, CAPACITY_MIN, toDate, validatePostDraft, type DraftErrors, type PostDraft } from '@/domain/rules';
import type { PostView } from '@/domain/types';
import { Button, Notice, SelectField, TextArea, TextField } from '@/ui/components/controls';
import s from '../PostDetailPage.module.css';

/** yyyy-mm-dd y HH:mm en hora local, para los campos del formulario. */
const dateInput = (iso: string) => new Date(iso).toLocaleDateString('en-CA');
const timeInput = (iso: string) => {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
};

function draftFrom(post: PostView): PostDraft {
  return {
    type: post.type, subjectId: post.subjectId, title: post.title, description: post.description,
    modality: post.modality, place: post.place ?? '', price: post.price, capacity: post.capacity,
    date: dateInput(post.startsAt), startTime: timeInput(post.startsAt), endTime: timeInput(post.endsAt),
  };
}

/**
 * Issue #93, punto 6: el autor edita su publicación. Lo que tiene inscritos o pagos queda bloqueado y se dice por qué.
 * El servidor vuelve a revisar todo (ver tutoring/services.py, update_post).
 */
export function EditPostForm({ post, onSaved, onCancel }: { post: PostView; onSaved(): void; onCancel(): void }) {
  const { account } = useSession();
  const { posts } = useRepositories();
  const { categories, subjects } = useCatalog();
  const save = useAction(posts.update);
  const [draft, setDraft] = useState<PostDraft>(() => draftFrom(post));
  const [touched, setTouched] = useState(false);
  const locked = lockedFields(post, post.hasEnrollments ?? false);
  const isLocked = (f: LockedField) => locked.includes(f);
  const errors: DraftErrors = useMemo(() => {
    const all = validatePostDraft(draft);
    // Solo se revisa el precio si el autor lo cambia: una publicación guardada antes del mínimo sigue siendo editable.
    if (draft.price === post.price) delete all.price;
    return all;
  }, [draft, post.price]);
  const show = (k: keyof PostDraft) => (touched ? errors[k] : undefined);
  const set = <K extends keyof PostDraft>(k: K, v: PostDraft[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const blocked = editBlock(post);

  if (blocked) return <Notice>{blocked}</Notice>;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!account || Object.keys(errors).length) return;
    const original = draftFrom(post);
    const changes: PostEditChanges = {};
    if (draft.subjectId !== original.subjectId) changes.subjectId = draft.subjectId;
    if (draft.title.trim() !== original.title) changes.title = draft.title.trim();
    if (draft.description.trim() !== original.description) changes.description = draft.description.trim();
    if (post.modality === 'IN_PERSON' && (draft.place ?? '').trim() !== original.place) changes.place = (draft.place ?? '').trim();
    if (!isLocked('price') && draft.price !== original.price) changes.price = draft.price;
    if (!isLocked('capacity') && post.type === 'OFFER' && draft.capacity !== original.capacity) changes.capacity = draft.capacity;
    if (!isLocked('startsAt') && (draft.date !== original.date || draft.startTime !== original.startTime)) {
      changes.startsAt = toDate(draft.date, draft.startTime).toISOString();
    }
    if (!isLocked('endsAt') && (draft.date !== original.date || draft.endTime !== original.endTime)) {
      changes.endsAt = toDate(draft.date, draft.endTime).toISOString();
    }
    if (Object.keys(changes).length === 0) { onCancel(); return; }
    const result = await save.run(account.id, post.id, changes);
    if (result.ok) onSaved();
  };

  return (
    <form className={s.confirm} onSubmit={submit} noValidate aria-label="Editar publicación">
      <h3 className={s.panelTitle}>Editar publicación</h3>
      {locked.length ? <Notice>{lockExplanation(locked)}</Notice> : null}

      <SelectField label="Materia" value={draft.subjectId} error={show('subjectId')}
        onChange={(e) => set('subjectId', e.target.value)}>
        {categories.map((c) => (
          <optgroup key={c.id} label={c.name}>
            {subjects.filter((x) => x.categoryId === c.id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </optgroup>
        ))}
      </SelectField>

      <TextField label="Título" value={draft.title} maxLength={120} error={show('title')}
        onChange={(e) => set('title', e.target.value)} />

      <TextArea label="Detalles" value={draft.description} maxLength={1000}
        onChange={(e) => set('description', e.target.value)} />

      {draft.modality === 'IN_PERSON' ? (
        <TextField label="Lugar" value={draft.place} error={show('place')} maxLength={150}
          onChange={(e) => set('place', e.target.value)} />
      ) : (
        <p className={s.muted}>Las clases virtuales no guardan lugar: el enlace se comparte al agendar.</p>
      )}

      <div className={s.row}>
        <TextField label="Precio (COP, 0 = gratis)" type="number" inputMode="numeric" value={String(draft.price)}
          disabled={isLocked('price')} error={show('price')} onChange={(e) => set('price', Number(e.target.value))} />
        {post.type === 'OFFER' ? (
          <TextField label="Cupo" type="number" min={CAPACITY_MIN} max={CAPACITY_MAX} value={String(draft.capacity)}
            disabled={isLocked('capacity')} error={show('capacity')}
            onChange={(e) => set('capacity', Number(e.target.value))} />
        ) : null}
      </div>

      <div className={s.row}>
        <TextField label="Fecha" type="date" value={draft.date} disabled={isLocked('startsAt')} error={show('date')}
          onChange={(e) => set('date', e.target.value)} />
        <TextField label="Desde" type="time" value={draft.startTime} disabled={isLocked('startsAt')} error={show('startTime')}
          onChange={(e) => set('startTime', e.target.value)} />
        <TextField label="Hasta" type="time" value={draft.endTime} disabled={isLocked('endsAt')} error={show('endTime')}
          onChange={(e) => set('endTime', e.target.value)} />
      </div>

      {save.error ? <Notice tone="error">{save.error}</Notice> : null}
      <div className={s.row}>
        <Button type="submit" tone="primary" size="small" disabled={save.pending}>
          {save.pending ? 'Guardando…' : 'Guardar cambios'}
        </Button>
        <Button tone="ghost" size="small" onClick={onCancel}>Cancelar</Button>
      </div>
    </form>
  );
}
