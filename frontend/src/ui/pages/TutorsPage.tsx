import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import type { TutorCard, TutorFilters } from '@/domain/types';
import { Avatar, Button, ButtonLink } from '@/ui/components/controls';
import { academicLine, formatSlot, reputationLine, WEEKDAYS } from '@/ui/lib/format';
import s from './TutorsPage.module.css';

/** HU-06: buscar tutores por materia, día disponible o palabra. */
export function TutorsPage() {
  const { profiles } = useRepositories();
  const { categories, subjects } = useCatalog();
  const [params, setParams] = useSearchParams();
  const filters: TutorFilters = {
    subjectId: params.get('materia') ?? undefined,
    // Enlaces viejos traían una fecha (yyyy-mm-dd): solo se acepta un día de la semana, "0" a "6".
    weekday: /^[0-6]$/.test(params.get('dia') ?? '') ? params.get('dia') ?? undefined : undefined,
    text: params.get('q') ?? undefined,
  };
  const key = params.toString();
  const { data, loading, error, reload } = useAsync(() => profiles.searchTutors(filters), [profiles, key]);

  const [text, setText] = useState(filters.text ?? '');
  useEffect(() => {
    const t = setTimeout(() => update('q', text.trim() || null), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text]);

  function update(name: string, value: string | null) {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value) next.set(name, value); else next.delete(name);
      return next;
    }, { replace: true });
  }

  const subjectName = (id: string) => subjects.find((x) => x.id === id)?.name;

  return (
    <div className="container">
      <header className={s.head}>
        <h1 className={s.title}>Tutores</h1>
        <p className={s.sub}>
          {loading && !data ? 'Buscando…' : `${data?.length ?? 0} ${data?.length === 1 ? 'tutor' : 'tutores'}`}
        </p>
      </header>

      <div className={s.filters} role="search" aria-label="Buscar tutores">
        <label className={s.field}>
          <span className="visually-hidden">Materia</span>
          <select value={filters.subjectId ?? ''} onChange={(e) => update('materia', e.target.value || null)}>
            <option value="">Todas las materias</option>
            {categories.map((c) => (
              <optgroup key={c.id} label={c.name}>
                {subjects.filter((x) => x.categoryId === c.id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </optgroup>
            ))}
          </select>
        </label>
        <label className={s.field}>
          <span className={s.inlineLabel}>Disponible el</span>
          <select value={filters.weekday ?? ''} onChange={(e) => update('dia', e.target.value || null)}>
            <option value="">Cualquier día</option>
            {WEEKDAYS.map((name, i) => <option key={name} value={String(i)}>{name}</option>)}
          </select>
        </label>
        <label className={s.text}>
          <span className="visually-hidden">Buscar por nombre o tema</span>
          <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Nombre o tema" />
        </label>
      </div>

      {error ? (
        <div className={s.empty}>
          <h2>No pudimos cargar los tutores.</h2>
          <Button onClick={reload}>Reintentar</Button>
        </div>
      ) : data && data.length === 0 ? (
        <div className={s.empty}>
          <h2>Ningún tutor cumple esos filtros.</h2>
          <p>Prueba otro día o quita la materia. También puedes publicar una solicitud y esperar postulaciones.</p>
          <div className={s.actions}>
            <Button tone="ghost" onClick={() => { setText(''); setParams({}, { replace: true }); }}>Quitar filtros</Button>
            <ButtonLink to="/publicar" tone="primary">Publicar una solicitud</ButtonLink>
          </div>
        </div>
      ) : (
        <ul className={s.grid} aria-busy={loading}>
          {data?.map((t) => <TutorItem key={t.id} tutor={t} subjectName={subjectName} />)}
        </ul>
      )}
    </div>
  );
}

function TutorItem({ tutor, subjectName }: { tutor: TutorCard; subjectName(id: string): string | undefined }) {
  return (
    <li>
      <Link to={`/tutores/${tutor.id}`} className={s.card}>
        <div className={s.who}>
          <Avatar name={tutor.fullName} />
          <div>
            <h2 className={s.name}>{tutor.fullName}</h2>
            {tutor.faculty ? <p className={s.faculty}>{tutor.faculty}</p> : null}
            {academicLine(tutor.program, tutor.semester) ? <p className={s.faculty}>{academicLine(tutor.program, tutor.semester)}</p> : null}
            <p className={s.faculty}>{reputationLine(tutor)}</p>
          </div>
        </div>
        <ul className={s.subjects} aria-label="Materias">
          {tutor.tutorProfile.subjectIds.map((id) => <li key={id}>{subjectName(id)}</li>)}
        </ul>
        {tutor.tutorProfile.bio ? <p className={s.bio}>{tutor.tutorProfile.bio}</p> : null}
        <p className={s.next}>
          {tutor.tutorProfile.availability.length
            ? <>Disponible: <strong>{tutor.tutorProfile.availability.map(formatSlot).join(' · ')}</strong></>
            : 'Sin franjas publicadas'}
        </p>
      </Link>
    </li>
  );
}
