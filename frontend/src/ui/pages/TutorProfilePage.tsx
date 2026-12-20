import { useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction, useAsync } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import {
  PRICE_MAX, PRICE_MIN, formatPesosLimit, isNotFound, validateDirectRequest, type DirectRequestDraft, type DraftErrors,
} from '@/domain/rules';
import type { AvailabilitySlot, TutorCard } from '@/domain/types';
import { Avatar, Button, ButtonLink, Notice, Segmented, SelectField, TextArea, TextField } from '@/ui/components/controls';
import { FollowButton } from '@/ui/components/FollowButton';
import { LoadError } from '@/ui/components/LoadError';
import { RatingSummary } from '@/ui/components/Rating';
import { TutorReviewsList } from '@/ui/components/TutorReviewsList';
import { academicLine, formatSlot, tutoringsDone } from '@/ui/lib/format';
import s from './TutorProfilePage.module.css';

/** Fecha local yyyy-mm-dd. */
const localDate = (d: Date) => d.toLocaleDateString('en-CA');

/** HU-07: perfil público del tutor. HU-08: pedirle una tutoría en una de sus franjas. */
export function TutorProfilePage() {
  const { id = '' } = useParams();
  const { profiles } = useRepositories();
  const { subjects } = useCatalog();
  const { account } = useSession();
  const tutor = useAsync(() => profiles.publicAccount(id), [profiles, id]);

  if (tutor.error && isNotFound(tutor.error)) {
    return (
      <div className={`container ${s.page}`}>
        <h1 className={s.title}>No encontramos a este tutor.</h1>
        <ButtonLink to="/tutores">Ver todos los tutores</ButtonLink>
      </div>
    );
  }
  if (tutor.error) {
    return (
      <div className="container">
        <LoadError level={1} title="No pudimos cargar este perfil." error={tutor.error}
          onRetry={tutor.reload} retrying={tutor.loading}>
          <ButtonLink to="/tutores" tone="ghost">Ver todos los tutores</ButtonLink>
        </LoadError>
      </div>
    );
  }
  if (!tutor.data) return <div className="container"><p className={s.loading}>Cargando perfil…</p></div>;

  const t = tutor.data;
  const profile = t.tutorProfile?.active ? t.tutorProfile : undefined;
  const slots = profile?.availability ?? [];
  const isMe = account?.id === t.id;

  return (
    <div className={`container ${s.page}`}>
      <p className={s.back}><Link to="/tutores">Tutores</Link></p>
      <div className={s.grid}>
        <section className={s.profile} aria-labelledby="tutor-name">
          <header className={s.head}>
            <Avatar name={t.fullName} />
            <div>
              <h1 id="tutor-name" className={s.title}>{t.fullName}</h1>
              {t.faculty ? <p className={s.muted}>Facultad de {t.faculty}</p> : null}
              {academicLine(t.program, t.semester) ? <p className={s.muted}>{academicLine(t.program, t.semester)}</p> : null}
              <p className={s.muted}>{tutoringsDone(t.completedTutorings)}</p>
              <p><RatingSummary avg={t.ratingAvg} count={t.ratingCount} /></p>
              {account && !isMe && profile ? <FollowButton tutorId={t.id} name={t.fullName} /> : null}
            </div>
          </header>

          {!profile ? <Notice>Esta persona no tiene un perfil de tutor activo.</Notice> : (
            <>
              {profile.bio ? <p className={s.bio}>{profile.bio}</p> : null}
              <h2 className={s.h2}>Materias</h2>
              <ul className={s.subjects}>
                {profile.subjectIds.map((sid) => <li key={sid}>{subjects.find((x) => x.id === sid)?.name}</li>)}
              </ul>
              <h2 className={s.h2}>Disponibilidad</h2>
              {slots.length === 0 ? <p className={s.muted}>No tiene franjas publicadas.</p> : (
                <ul className={s.slots}>
                  {slots.map((x) => <li key={x.id}>{formatSlot(x)}</li>)}
                </ul>
              )}
              <h2 className={s.h2}>Reseñas</h2>
              <TutorReviewsList tutorId={t.id} />
            </>
          )}
        </section>

        {profile && !isMe ? (
          <aside className={s.panel} aria-label="Solicitar tutoría">
            {account ? (
              <RequestForm tutor={{ ...t, tutorProfile: profile }} slots={slots} />
            ) : (
              <div className={s.panelBody}>
                <h2 className={s.panelTitle}>Solicitar una tutoría</h2>
                <p className={s.muted}>Ingresa con tu cuenta institucional para pedirle una tutoría.</p>
                <ButtonLink to="/ingresar" state={{ from: `/tutores/${t.id}` }} tone="primary">Ingresar</ButtonLink>
              </div>
            )}
          </aside>
        ) : null}
      </div>
    </div>
  );
}

function RequestForm({ tutor, slots }: { tutor: TutorCard; slots: AvailabilitySlot[] }) {
  const { account } = useSession();
  const { posts } = useRepositories();
  const { subjects } = useCatalog();
  const navigate = useNavigate();
  const send = useAction(posts.requestTutor);
  const [slotId, setSlotId] = useState(slots[0]?.id ?? '');
  const [touched, setTouched] = useState(false);
  const [draft, setDraft] = useState<DirectRequestDraft>(() => fromSlot(slots[0], tutor.tutorProfile.subjectIds[0]));
  const set = <K extends keyof DirectRequestDraft>(k: K, v: DirectRequestDraft[K]) => setDraft((d) => ({ ...d, [k]: v }));

  const errors: DraftErrors = useMemo(() => validateDirectRequest(draft, slots), [draft, slots]);
  const show = (k: keyof DirectRequestDraft) => (touched ? errors[k] : undefined);
  const first = tutor.fullName.split(' ')[0];

  if (slots.length === 0) {
    return (
      <div className={s.panelBody}>
        <h2 className={s.panelTitle}>Solicitar una tutoría</h2>
        <p className={s.muted}>{first} no tiene horarios disponibles por ahora. Puedes publicar una solicitud abierta.</p>
        <ButtonLink to="/publicar" tone="primary">Publicar solicitud</ButtonLink>
      </div>
    );
  }

  const pickSlot = (id: string) => {
    setSlotId(id);
    const slot = slots.find((x) => x.id === id);
    setDraft((d) => ({ ...fromSlot(slot, d.subjectId), title: d.title, description: d.description,
      modality: d.modality, place: d.place, price: d.price }));
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!account || Object.keys(errors).length) return;
    const r = await send.run(account.id, tutor.id, draft);
    if (r.ok) navigate(`/publicaciones/${r.value.id}`);
  };

  return (
    <form className={s.panelBody} onSubmit={submit} noValidate>
      <h2 className={s.panelTitle}>Solicitar a {first}</h2>
      <p className={s.muted}>{first} recibirá la solicitud y podrá aceptarla o rechazarla.</p>

      <SelectField label="Franja" value={slotId} onChange={(e) => pickSlot(e.target.value)}>
        {slots.map((x) => <option key={x.id} value={x.id}>{formatSlot(x)}</option>)}
      </SelectField>
      <TextField label="Fecha" type="date" value={draft.date} error={show('date')}
        hint="Debe caer en el día de la franja elegida."
        onChange={(e) => set('date', e.target.value)} />
      <div className={s.two}>
        <TextField label="Desde" type="time" value={draft.startTime} error={show('startTime')}
          onChange={(e) => set('startTime', e.target.value)} />
        <TextField label="Hasta" type="time" value={draft.endTime} error={show('endTime')}
          onChange={(e) => set('endTime', e.target.value)} />
      </div>
      <SelectField label="Materia" value={draft.subjectId} error={show('subjectId')}
        onChange={(e) => set('subjectId', e.target.value)}>
        {tutor.tutorProfile.subjectIds.map((sid) => (
          <option key={sid} value={sid}>{subjects.find((x) => x.id === sid)?.name}</option>
        ))}
      </SelectField>
      <TextField label="Qué necesitas" value={draft.title} maxLength={120} error={show('title')}
        placeholder="Repasar integrales por partes" onChange={(e) => set('title', e.target.value)} />
      <TextArea label="Detalles (opcional)" value={draft.description} maxLength={1000}
        onChange={(e) => set('description', e.target.value)} />
      <Segmented label="Modalidad" value={draft.modality} onChange={(v) => set('modality', v)}
        options={[{ value: 'IN_PERSON', label: 'Presencial' }, { value: 'VIRTUAL', label: 'Virtual' }]} />
      {draft.modality === 'IN_PERSON' ? (
        <TextField label="Lugar" value={draft.place} error={show('place')} maxLength={150}
          placeholder="Edificio, salón o punto de encuentro" onChange={(e) => set('place', e.target.value)} />
      ) : null}
      <label className={s.freeRow}>
        <input
          type="checkbox"
          checked={draft.price === 0}
          onChange={(e) => set('price', e.target.checked ? 0 : PRICE_MIN)}
        />
        Tutoría gratuita (sin pago en Wompi)
      </label>
      {draft.price === 0 ? (
        <p className={s.muted}>Al aceptar, la tutoría queda agendada sin pasar por el pago en línea.</p>
      ) : (
        <TextField label="Pago total de la sesión (COP)" type="number" inputMode="numeric" min={PRICE_MIN} max={PRICE_MAX} step={1000}
          hint={`Gratis ($0) o entre ${formatPesosLimit(PRICE_MIN)} y ${formatPesosLimit(PRICE_MAX)} COP.`}
          value={draft.price} error={show('price')}
          onChange={(e) => set('price', e.target.value === '' ? PRICE_MIN : Math.round(Number(e.target.value)))} />
      )}

      {send.error ? <Notice tone="error">{send.error}</Notice> : null}
      <Button type="submit" tone="primary" block disabled={send.pending}>
        {send.pending ? 'Enviando…' : 'Enviar solicitud'}
      </Button>
    </form>
  );
}

/** Próximo día (hoy incluido) que cae en la franja semanal. Las de todos los días empiezan hoy. */
function nextDateFor(weekday: number | null, from = new Date()): string {
  const offset = weekday === null ? 0 : (weekday - ((from.getDay() + 6) % 7) + 7) % 7;
  return localDate(new Date(from.getFullYear(), from.getMonth(), from.getDate() + offset));
}

/** Una hora desde el inicio, sin pasar del fin de la franja. */
function plusHour(hhmm: string, limit: string): string {
  const [h = 0, m = 0] = hhmm.split(':').map(Number);
  const next = `${String(Math.min(h + 1, 23)).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  return next > limit ? limit : next;
}

function fromSlot(slot: AvailabilitySlot | undefined, subjectId = ''): DirectRequestDraft {
  if (!slot) return { subjectId, title: '', description: '', modality: 'VIRTUAL', place: '', price: PRICE_MIN, date: '', startTime: '14:00', endTime: '15:00' };
  return {
    subjectId, title: '', description: '', modality: 'VIRTUAL', place: '', price: PRICE_MIN,
    date: nextDateFor(slot.weekday), startTime: slot.startTime, endTime: plusHour(slot.startTime, slot.endTime),
  };
}
