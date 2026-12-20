import { useEffect, useState, type FormEvent } from 'react';
import { useLocation } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import { approvalOf, validateAccountDetails } from '@/domain/rules';
import { mergeSlots, slotsForDays, validateSlotDraft } from '@/domain/weekdaySlots';
import type { AvailabilitySlot } from '@/domain/types';
import { Avatar, Button, Notice, TextArea, TextField } from '@/ui/components/controls';
import { DataExport } from '@/ui/components/DataExport';
import { formatSlot, reputationLine, WEEKDAYS } from '@/ui/lib/format';
import s from './ProfilePage.module.css';

export function ProfilePage() {
  const { account, setAccount } = useSession();
  const { profiles } = useRepositories();
  const { categories, subjects } = useCatalog();
  const location = useLocation();
  const tp = account!.tutorProfile;

  const [active, setActive] = useState(tp?.active ?? false);
  const [bio, setBio] = useState(tp?.bio ?? '');
  const [subjectIds, setSubjectIds] = useState<string[]>(tp?.subjectIds ?? []);
  const [slots, setSlots] = useState<AvailabilitySlot[]>(tp?.availability ?? []);
  // Días marcados (0 = lunes ... 6 = domingo) y horario. Cada día marcado se convierte en una franja.
  const [slot, setSlot] = useState<{ days: number[]; from: string; to: string }>({ days: [], from: '14:00', to: '16:00' });
  const [slotTried, setSlotTried] = useState(false);
  const slotErrors = validateSlotDraft(slot);
  const [saved, setSaved] = useState(false);
  const save = useAction(profiles.saveTutorProfile);

  const [program, setProgram] = useState(account!.program ?? '');
  const [semesterText, setSemesterText] = useState(account!.semester ? String(account!.semester) : '');
  const [phone, setPhone] = useState(account!.phone ?? '');
  const [detailsTouched, setDetailsTouched] = useState(false);
  const [detailsSaved, setDetailsSaved] = useState(false);
  const saveDetails = useAction(profiles.saveAccountDetails);
  const semester = semesterText.trim() === '' ? null : Number(semesterText);
  const detailErrors = validateAccountDetails({ program, semester, phone });
  const detailError = (k: keyof typeof detailErrors) => (detailsTouched ? detailErrors[k] : undefined);

  useEffect(() => {
    if (location.hash === '#tutor') document.getElementById('tutor')?.scrollIntoView({ block: 'start' });
  }, [location.hash]);

  const toggleSubject = (id: string) =>
    setSubjectIds((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]));

  const toggleDay = (day: number) =>
    setSlot((d) => ({ ...d, days: d.days.includes(day) ? d.days.filter((x) => x !== day) : [...d.days, day] }));

  const addSlot = () => {
    setSlotTried(true);
    if (Object.keys(slotErrors).length) return;
    setSlots((xs) => mergeSlots(xs, slotsForDays(slot.days, slot.from, slot.to)));
    setSlotTried(false);
  };

  const submitDetails = async (e: FormEvent) => {
    e.preventDefault();
    setDetailsTouched(true);
    setDetailsSaved(false);
    if (Object.keys(detailErrors).length) return;
    const r = await saveDetails.run(account!.id, { program: program.trim(), semester, phone: phone.trim() });
    if (r.ok) { setAccount(r.value); setDetailsSaved(true); }
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setSaved(false);
    const r = await save.run(account!.id, { active, bio: bio.trim(), subjectIds, availability: slots });
    if (r.ok) { setAccount(r.value); setSaved(true); }
  };

  const a = account!;
  return (
    <div className={`container ${s.page}`}>
      <header className={s.head}>
        <Avatar name={a.fullName} />
        <div>
          <h1 className={s.title}>{a.fullName}</h1>
          <p className={s.muted}>{a.institutionalEmail}{a.faculty ? `, Facultad de ${a.faculty}` : ''}</p>
          <p className={s.muted}>{reputationLine(a)}</p>
        </div>
      </header>

      <form id="datos" className={s.form} onSubmit={submitDetails} noValidate>
        <div>
          <h2 className={s.h2}>Datos académicos</h2>
          <p className={s.muted}>El programa y el semestre se muestran en tu perfil público y en la búsqueda de tutores.</p>
        </div>
        <TextField label="Programa académico (opcional)" value={program} maxLength={120} error={detailError('program')}
          placeholder="Ingeniería de Sistemas y Computación" onChange={(e) => setProgram(e.target.value)} />
        <TextField label="Semestre (opcional)" type="number" inputMode="numeric" min={1} max={20} step={1}
          value={semesterText} error={detailError('semester')} onChange={(e) => setSemesterText(e.target.value)} />
        {!a.phone ? <Notice>Tu cuenta aún no tiene teléfono. Escríbelo para poder guardar los datos del perfil.</Notice> : null}
        <TextField label="Teléfono" type="tel" autoComplete="tel" required value={phone} maxLength={30}
          error={detailError('phone')}
          hint="Es privado. Solo lo ven tus contrapartes en tutorías programadas, nunca en los listados."
          onChange={(e) => setPhone(e.target.value)} />
        {saveDetails.error ? <Notice tone="error">{saveDetails.error}</Notice> : null}
        {detailsSaved ? <Notice tone="success">Datos académicos guardados.</Notice> : null}
        <Button type="submit" tone="primary" disabled={saveDetails.pending}>
          {saveDetails.pending ? 'Guardando…' : 'Guardar datos'}
        </Button>
      </form>

      <DataExport />

      <TutorStatus />

      <form id="tutor" className={s.form} onSubmit={submit}>
        <div className={s.switchRow}>
          <div>
            <h2 className={s.h2}>Perfil de tutor</h2>
            <p className={s.muted}>Con el perfil activo puedes postularte a solicitudes y publicar clases. Sigues pudiendo pedir tutorías con la misma cuenta.</p>
          </div>
          <label className={s.switch}>
            <input type="checkbox" role="switch" checked={active} onChange={(e) => setActive(e.target.checked)} />
            <span>{active ? 'Activo' : 'Inactivo'}</span>
          </label>
        </div>

        <fieldset className={s.fieldset} disabled={!active}>
          <TextArea label="Presentación" value={bio} maxLength={600}
            hint="Qué estudias, qué has enseñado antes, cómo explicas."
            onChange={(e) => setBio(e.target.value)} />

          <div>
            <p className={s.label} id="materias-label">Materias que puedes enseñar</p>
            {categories.map((c) => (
              <div key={c.id} className={s.group} role="group" aria-labelledby={`cat-${c.id}`}>
                <p id={`cat-${c.id}`} className={s.groupName}>{c.name}</p>
                <div className={s.chips}>
                  {subjects.filter((x) => x.categoryId === c.id).map((x) => (
                    <button key={x.id} type="button" className={s.chip} aria-pressed={subjectIds.includes(x.id)}
                      onClick={() => toggleSubject(x.id)}>
                      {x.name}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>

          <div>
            <p className={s.label}>Disponibilidad</p>
            <p className={s.muted}>
              Horarios que se repiten cada semana, en los que puedes dar tutorías. Se muestran en tu perfil público.
              Marca los días de la franja: se crea una franja por cada día marcado al guardar el perfil.
            </p>
            {slots.length ? (
              <ul className={s.slots}>
                {slots.map((x) => (
                  <li key={x.id}>
                    <span>{formatSlot(x)}</span>
                    <button type="button" className={s.remove} onClick={() => setSlots((xs) => xs.filter((y) => y.id !== x.id))}>
                      Quitar<span className="visually-hidden"> franja {formatSlot(x)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
            <div className={s.addSlot}>
              <fieldset className={s.days} aria-describedby={slotTried && slotErrors.days ? 'slot-days-error' : undefined}>
                <legend className={s.daysLegend}>Días de la semana</legend>
                <div className={s.dayList}>
                  {WEEKDAYS.map((name, i) => (
                    <label key={name} className={s.day}>
                      <input type="checkbox" checked={slot.days.includes(i)} onChange={() => toggleDay(i)} />
                      <span>{name}</span>
                    </label>
                  ))}
                </div>
                {slotTried && slotErrors.days ? <p id="slot-days-error" className={s.fieldError}>{slotErrors.days}</p> : null}
              </fieldset>
              <TextField label="Desde" type="time" value={slot.from} onChange={(e) => setSlot({ ...slot, from: e.target.value })} />
              <TextField label="Hasta" type="time" value={slot.to}
                error={slotTried ? slotErrors.time : undefined}
                onChange={(e) => setSlot({ ...slot, to: e.target.value })} />
              <Button tone="ghost" onClick={addSlot}>Agregar franja</Button>
            </div>
          </div>
        </fieldset>

        {save.error ? <Notice tone="error">{save.error}</Notice> : null}
        {saved ? <Notice tone="success">Perfil guardado.</Notice> : null}
        <Button type="submit" tone="primary" disabled={save.pending}>{save.pending ? 'Guardando…' : 'Guardar perfil'}</Button>
      </form>
    </div>
  );
}

/** Estado de la revisión del perfil de tutor, en palabras simples y con el siguiente paso. */
function TutorStatus() {
  const { account } = useSession();
  const status = approvalOf(account!);
  if (!status) return null;
  const note = account!.tutorProfile?.reviewNote;
  if (status === 'PENDING') {
    return (
      <Notice>
        <strong>Tu perfil de tutor está en revisión.</strong> Una persona de la administración lo está mirando.
        Mientras tanto puedes pedir tutorías. Podrás enseñar apenas lo aprueben.
      </Notice>
    );
  }
  if (status === 'REJECTED') {
    return (
      <Notice tone="error">
        <strong>Tu perfil de tutor no fue aprobado.</strong>{' '}
        {note ? <>Motivo: {note}. </> : null}
        Corrige tu perfil abajo y guárdalo: volverá a revisión.
      </Notice>
    );
  }
  return <Notice tone="success"><strong>Tu perfil de tutor está aprobado.</strong> Ya puedes publicar clases y postularte a solicitudes.</Notice>;
}
