import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import type { AssistantResult } from '@/domain/types';
import { Avatar, Button, ButtonLink, Notice } from './controls';
import { formatCOP, formatDay, formatRange, tutoringsDone } from '@/ui/lib/format';
import s from './AssistantBox.module.css';

const MAX = 300;

/** Buscar escribiendo lo que necesitas. Los resultados salen de tutores y clases reales. */
export function AssistantBox() {
  const { account } = useSession();
  const { assistant } = useRepositories();
  const [query, setQuery] = useState('');
  const [result, setResult] = useState<AssistantResult>();
  const search = useAction(assistant.search);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const r = await search.run(query.trim());
    if (r.ok) setResult(r.value);
  };

  return (
    <section className={s.box} aria-labelledby="asistente-title">
      <h2 id="asistente-title" className={s.title}>¿Qué necesitas aprender?</h2>
      {!account ? (
        <div className={s.login}>
          <p>Cuéntanos con tus palabras qué buscas y te mostramos tutores y clases que encajan.</p>
          <ButtonLink to="/ingresar" state={{ from: '/tutores' }} tone="primary" size="small">Ingresar para usar el buscador</ButtonLink>
        </div>
      ) : (
        <>
          <form className={s.form} onSubmit={submit} role="search" aria-label="Buscar con tus palabras">
            <label className="visually-hidden" htmlFor="asistente-q">Lo que necesitas</label>
            <input id="asistente-q" className={s.input} value={query} maxLength={MAX}
              placeholder="Ej.: tutor de cálculo mañana en la tarde, máximo 30 mil, virtual"
              onChange={(e) => setQuery(e.target.value)} />
            <Button type="submit" tone="primary" disabled={search.pending || query.trim().length < 3}>
              {search.pending ? 'Buscando…' : 'Buscar'}
            </Button>
          </form>
          {search.error ? <Notice tone="error">{search.error}</Notice> : null}
          {result ? <Results result={result} onClear={() => { setResult(undefined); setQuery(''); }} /> : null}
        </>
      )}
    </section>
  );
}

function Results({ result, onClear }: { result: AssistantResult; onClear(): void }) {
  const empty = result.tutors.length === 0 && result.offers.length === 0;
  return (
    <div className={s.results} aria-live="polite">
      {result.understood.length ? (
        <ul className={s.chips} aria-label="Lo que entendimos">
          {result.understood.map((u) => <li key={u}>{u}</li>)}
        </ul>
      ) : null}
      {result.message ? <Notice tone={empty ? 'info' : 'success'}>{result.message}</Notice> : null}

      {result.tutors.length ? (
        <>
          <h3 className={s.h3}>Tutores recomendados</h3>
          <ul className={s.list}>
            {result.tutors.map((t) => (
              <li key={t.id} className={s.item}>
                <Avatar name={t.fullName} />
                <div className={s.itemBody}>
                  <p className={s.name}><Link to={`/tutores/${t.id}`}>{t.fullName}</Link></p>
                  <p className={s.muted}>{tutoringsDone(t.completedTutorings)}</p>
                  {t.reasons.length ? <p className={s.reasons}>{t.reasons.join(' · ')}</p> : null}
                </div>
                <ButtonLink to={`/tutores/${t.id}`} tone="ghost" size="small">
                  Ver perfil<span className="visually-hidden"> de {t.fullName}</span>
                </ButtonLink>
              </li>
            ))}
          </ul>
        </>
      ) : null}

      {result.offers.length ? (
        <>
          <h3 className={s.h3}>Clases abiertas</h3>
          <ul className={s.list}>
            {result.offers.map((p) => (
              <li key={p.id} className={s.item}>
                <div className={s.itemBody}>
                  <p className={s.name}><Link to={`/publicaciones/${p.id}`}>{p.title}</Link></p>
                  <p className={s.muted}>
                    {[p.author.fullName, `${formatDay(p.startsAt)}, ${formatRange(p.startsAt, p.endsAt)}`,
                      `${Math.max(p.capacity - p.acceptedCount, 0)} cupos libres`, formatCOP(p.price)].join(' · ')}
                  </p>
                </div>
                <ButtonLink to={`/publicaciones/${p.id}`} tone="ghost" size="small">
                  Ver clase<span className="visually-hidden">: {p.title}</span>
                </ButtonLink>
              </li>
            ))}
          </ul>
        </>
      ) : null}

      {empty ? <ButtonLink to="/publicar" tone="primary" size="small">Publicar mi solicitud</ButtonLink> : null}
      <Button tone="ghost" size="small" onClick={onClear}>Limpiar</Button>
    </div>
  );
}
