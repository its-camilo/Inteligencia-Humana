import { useEffect, useState, type CSSProperties } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import type { Modality, PostFilters, PostType } from '@/domain/types';
import { PAGE_SIZE, pageCount, parsePage } from '@/domain/pagination';
import { Flyer } from '@/ui/components/Flyer';
import { Button, ButtonLink, Segmented } from '@/ui/components/controls';
import { LoadError } from '@/ui/components/LoadError';
import { Pager } from '@/ui/components/Pager';
import s from './BoardPage.module.css';

type TypeFilter = 'ALL' | PostType;
const TYPE_PARAM: Record<string, PostType> = { solicitudes: 'REQUEST', ofertas: 'OFFER' };
const TYPE_TO_PARAM: Record<PostType, string> = { REQUEST: 'solicitudes', OFFER: 'ofertas' };

export function BoardPage() {
  const { posts } = useRepositories();
  const { categories, subjects } = useCatalog();
  const [params, setParams] = useSearchParams();

  const filters: PostFilters = {
    type: TYPE_PARAM[params.get('ver') ?? ''],
    categoryId: params.get('area') ?? undefined,
    subjectId: params.get('materia') ?? undefined,
    modality: (params.get('modalidad') as Modality | null) ?? undefined,
    text: params.get('q') ?? undefined,
  };
  const page = parsePage(params.get('pagina'));
  const key = params.toString();
  const { data, loading, error, reload } = useAsync(() => posts.listPage(filters, page, PAGE_SIZE), [posts, key]);

  // El texto se escribe libre y se aplica con una pequeña pausa.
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
      if (name === 'area') next.delete('materia');
      // Un filtro nuevo vuelve a la primera página. Repetir el mismo valor no (el texto se aplica con una pausa).
      if (name !== 'pagina' && prev.get(name) !== value) next.delete('pagina');
      return next;
    }, { replace: true });
  }

  function goToPage(n: number) {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (n <= 1) next.delete('pagina'); else next.set('pagina', String(n));
      return next;
    });
  }

  const typeValue: TypeFilter = filters.type ?? 'ALL';
  const visibleSubjects = filters.categoryId ? subjects.filter((x) => x.categoryId === filters.categoryId) : subjects;
  const hasFilters = [...params.keys()].length > 0;

  return (
    <div className="container">
      <header className={s.head}>
        <h1 className={s.title}>Cartelera</h1>
        {/* Si la API falla no hay un número que mostrar: "0 publicaciones" haría creer que no hay ninguna. */}
        {error ? null : (
          <p className={s.sub}>
            {loading && !data ? 'Cargando publicaciones…' : `${data?.count ?? 0} publicaciones abiertas`}
          </p>
        )}
      </header>

      <div className={s.filters} role="search" aria-label="Filtrar la cartelera">
        <Segmented<TypeFilter>
          label="Tipo de publicación"
          value={typeValue}
          onChange={(v) => update('ver', v === 'ALL' ? null : TYPE_TO_PARAM[v])}
          options={[
            { value: 'ALL', label: 'Todo' },
            { value: 'REQUEST', label: 'Buscan tutor' },
            { value: 'OFFER', label: 'Dan clase' },
          ]}
        />
        <label className={s.select}>
          <span className="visually-hidden">Área</span>
          <select value={filters.categoryId ?? ''} onChange={(e) => update('area', e.target.value || null)}>
            <option value="">Todas las áreas</option>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </label>
        <label className={s.select}>
          <span className="visually-hidden">Materia</span>
          <select value={filters.subjectId ?? ''} onChange={(e) => update('materia', e.target.value || null)}>
            <option value="">Todas las materias</option>
            {visibleSubjects.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </label>
        <label className={s.select}>
          <span className="visually-hidden">Modalidad</span>
          <select value={filters.modality ?? ''} onChange={(e) => update('modalidad', e.target.value || null)}>
            <option value="">Presencial o virtual</option>
            <option value="IN_PERSON">Presencial</option>
            <option value="VIRTUAL">Virtual</option>
          </select>
        </label>
        <label className={s.text}>
          <span className="visually-hidden">Buscar por palabra</span>
          <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Buscar por palabra" />
        </label>
      </div>

      {error ? (
        <LoadError title="No pudimos cargar la cartelera." error={error} onRetry={reload} retrying={loading} />
      ) : data && data.count === 0 ? (
        <div className={s.empty}>
          <h2>Nada clavado con esos filtros.</h2>
          <p>Quita algún filtro o publica tú lo que buscas: los tutores revisan la cartelera a diario.</p>
          <div className={s.emptyActions}>
            {hasFilters ? <Button tone="ghost" onClick={() => { setText(''); setParams({}, { replace: true }); }}>Quitar filtros</Button> : null}
            <ButtonLink to="/publicar" tone="primary">Publicar una solicitud</ButtonLink>
          </div>
        </div>
      ) : data && data.results.length === 0 ? (
        <div className={s.empty}>
          <h2>Esta página ya no tiene publicaciones.</h2>
          <p>Alguien tomó o quitó las últimas que había aquí. Vuelve a la primera página.</p>
          <div className={s.emptyActions}>
            <Button tone="ghost" onClick={() => goToPage(1)}>Ir a la primera página</Button>
          </div>
        </div>
      ) : (
        <>
          <ul className={s.wall} aria-busy={loading}>
            {data?.results.map((p, i) => (
              <li key={p.id} className="rise" style={{ '--delay': `${Math.min(i, 8) * 50}ms` } as CSSProperties}>
                <Flyer post={p} />
              </li>
            ))}
          </ul>
          {data ? <Pager page={data.page} pages={pageCount(data.count, data.pageSize)} label="Páginas de la cartelera" onPage={goToPage} /> : null}
        </>
      )}
    </div>
  );
}
