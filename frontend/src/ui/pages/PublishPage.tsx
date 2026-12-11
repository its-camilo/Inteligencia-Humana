import { useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import {
  CAPACITY_MAX, CAPACITY_MIN, PRICE_MAX, PRICE_MIN, formatPesosLimit, isApprovedTutor, toDate, validatePostDraft,
  type DraftErrors, type PostDraft,
} from '@/domain/rules';
import type { Modality, PostType } from '@/domain/types';
import { Flyer } from '@/ui/components/Flyer';
import { Button, Notice, Segmented, SelectField, TextArea, TextField } from '@/ui/components/controls';
import s from './PublishPage.module.css';

function tomorrow(): string {
  const d = new Date(); d.setDate(d.getDate() + 1);
  return d.toLocaleDateString('en-CA'); // yyyy-mm-dd en hora local
}

export function PublishPage() {
  const { account } = useSession();
  const { posts } = useRepositories();
  const { categories, subjects } = useCatalog();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const isTutor = isApprovedTutor(account);

  const [draft, setDraft] = useState<PostDraft>(() => {
    const type: PostType = params.get('tipo') === 'oferta' && isTutor ? 'OFFER' : 'REQUEST';
    return {
      type, subjectId: '', title: '', description: '', modality: 'IN_PERSON', place: '',
      price: PRICE_MIN, capacity: type === 'OFFER' ? 4 : 1, date: tomorrow(), startTime: '14:00', endTime: '16:00',
    };
  });
  const [touched, setTouched] = useState(false);
  const create = useAction(posts.create);

  const set = <K extends keyof PostDraft>(k: K, v: PostDraft[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const errors: DraftErrors = useMemo(() => validatePostDraft(draft), [draft]);
  const show = (k: keyof PostDraft) => (touched ? errors[k] : undefined);

  const subject = subjects.find((x) => x.id === draft.subjectId);
  const start = toDate(draft.date, draft.startTime);
  const end = toDate(draft.date, draft.endTime);
  const valid = !Number.isNaN(start.getTime()) && !Number.isNaN(end.getTime());
  const preview = {
    id: 'preview', type: draft.type, title: draft.title, modality: draft.modality, place: draft.place,
    price: draft.price, capacity: draft.capacity, responseCount: 0, acceptedCount: 0,
    startsAt: valid ? start.toISOString() : new Date().toISOString(),
    endsAt: valid ? end.toISOString() : new Date().toISOString(),
    subject: { name: subject?.name ?? 'Materia' },
    author: { fullName: account?.fullName ?? '', faculty: account?.faculty },
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!account || Object.keys(errors).length) return;
    const result = await create.run(account.id, draft);
    if (result.ok) navigate(`/publicaciones/${result.value.id}`);
  };

  const isOffer = draft.type === 'OFFER';

  return (
    <div className={`container ${s.page}`}>
      <h1 className={s.title}>{isOffer ? 'Ofrecer una clase' : 'Pedir una tutoría'}</h1>

      <div className={s.grid}>
        <form className={s.form} onSubmit={submit} noValidate>
          <div className={s.typeRow}>
            <Segmented<PostType>
              label="Tipo de publicación"
              value={draft.type}
              onChange={(v) => setDraft((d) => ({ ...d, type: v, capacity: v === 'REQUEST' ? 1 : Math.max(d.capacity, 4) }))}
              options={[
                { value: 'REQUEST', label: 'Busco tutor' },
                { value: 'OFFER', label: 'Doy clase', disabled: !isTutor },
              ]}
            />
            {!isTutor ? (
              <p className={s.hint}>
                {account?.tutorProfile?.active
                  ? <>Podrás ofrecer clases cuando aprueben tu perfil. <Link to="/perfil#tutor">Ver el estado</Link>.</>
                  : <>Para ofrecer clases, <Link to="/perfil#tutor">activa tu perfil de tutor</Link>.</>}
              </p>
            ) : null}
          </div>

          <SelectField label="Materia" value={draft.subjectId} error={show('subjectId')}
            onChange={(e) => set('subjectId', e.target.value)}>
            <option value="">Elige una materia</option>
            {categories.map((c) => (
              <optgroup key={c.id} label={c.name}>
                {subjects.filter((x) => x.categoryId === c.id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </optgroup>
            ))}
          </SelectField>

          <TextField label={isOffer ? 'Qué vas a enseñar' : 'Qué necesitas'} value={draft.title} maxLength={120}
            error={show('title')}
            placeholder={isOffer ? 'Repaso de límites para el final' : 'Integrales por partes antes del parcial'}
            onChange={(e) => set('title', e.target.value)} />

          <TextArea label="Detalles" value={draft.description} maxLength={1000}
            hint={isOffer ? 'Qué deben traer, a qué nivel apuntas.' : 'Qué has intentado, qué material tienes, en qué te pierdes.'}
            onChange={(e) => set('description', e.target.value)} />

          <fieldset className={s.fieldset}>
            <legend>Cuándo</legend>
            <div className={s.three}>
              <TextField label="Fecha" type="date" value={draft.date} error={show('date')} min={tomorrow()}
                onChange={(e) => set('date', e.target.value)} />
              <TextField label="Desde" type="time" value={draft.startTime} error={show('startTime')}
                onChange={(e) => set('startTime', e.target.value)} />
              <TextField label="Hasta" type="time" value={draft.endTime} error={show('endTime')}
                onChange={(e) => set('endTime', e.target.value)} />
            </div>
          </fieldset>

          <fieldset className={s.fieldset}>
            <legend>Dónde</legend>
            <Segmented<Modality> label="Modalidad" value={draft.modality} onChange={(v) => set('modality', v)}
              options={[{ value: 'IN_PERSON', label: 'Presencial' }, { value: 'VIRTUAL', label: 'Virtual' }]} />
            {draft.modality === 'IN_PERSON' ? (
              <TextField label="Lugar" value={draft.place} error={show('place')} maxLength={150}
                placeholder="Edificio, salón o punto de encuentro"
                onChange={(e) => set('place', e.target.value)} />
            ) : (
              <p className={s.hint}>El enlace de la reunión se comparte cuando la tutoría quede agendada.</p>
            )}
          </fieldset>

          <div className={s.two}>
            <div className={s.priceBlock}>
              <label className={s.freeRow}>
                <input
                  type="checkbox"
                  checked={draft.price === 0}
                  onChange={(e) => set('price', e.target.checked ? 0 : PRICE_MIN)}
                />
                Tutoría gratuita (sin pago en Wompi)
              </label>
              {draft.price === 0 ? (
                <p className={s.hint}>Los participantes se inscriben sin pasar por el pago en línea.</p>
              ) : (
                <TextField
                  label={isOffer ? 'Valor por persona (COP)' : 'Pago total de la sesión (COP)'}
                  hint={`Gratis ($0) o entre ${formatPesosLimit(PRICE_MIN)} y ${formatPesosLimit(PRICE_MAX)} COP. ${isOffer ? 'Valor por persona.' : 'Es lo que pagas por toda la sesión, no por hora.'}`}
                  type="number" inputMode="numeric" min={PRICE_MIN} max={PRICE_MAX} step={1000}
                  value={Number.isNaN(draft.price) ? '' : draft.price} error={show('price')}
                  onChange={(e) => set('price', e.target.value === '' ? PRICE_MIN : Math.round(Number(e.target.value)))} />
              )}
            </div>
            {isOffer ? (
              <TextField label="Cupo" type="number" min={CAPACITY_MIN} max={CAPACITY_MAX} value={draft.capacity} error={show('capacity')}
                onChange={(e) => set('capacity', Math.round(Number(e.target.value)))} />
            ) : null}
          </div>

          {touched && Object.keys(errors).length ? (
            <Notice tone="error">Revisa los campos marcados antes de publicar.</Notice>
          ) : null}
          {create.error ? <Notice tone="error">{create.error}</Notice> : null}

          <Button type="submit" tone="primary" disabled={create.pending}>
            {create.pending ? 'Publicando…' : 'Publicar en la cartelera'}
          </Button>
        </form>

        <div className={s.preview} aria-label="Vista previa">
          <p className={s.previewLabel}>Así se verá en la cartelera</p>
          <Flyer post={preview} variant="preview" tilt={false} />
        </div>
      </div>
    </div>
  );
}
