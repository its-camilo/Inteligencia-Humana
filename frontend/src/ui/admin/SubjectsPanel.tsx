import { useEffect, useState, type FormEvent } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import { useCatalog } from '@/application/useCatalog';
import { checkSubjectName, deleteBlockReason } from '@/domain/adminCatalog';
import type { AdminSubject } from '@/domain/types';
import { Button, Notice, SelectField, TextField } from '@/ui/components/controls';
import { LoadError } from '@/ui/components/LoadError';
import s from './Admin.module.css';

/** HU-19: crear y editar materias del catálogo. Una materia con publicaciones o tutores no se borra. */
export function SubjectsPanel() {
  const { admin } = useRepositories();
  const { categories } = useCatalog();
  const list = useAsync(() => admin.subjects(), [admin]);
  const [editing, setEditing] = useState<AdminSubject | null>(null);
  const [name, setName] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [touched, setTouched] = useState(false);
  const [message, setMessage] = useState('');
  const save = useAction((draft: { name: string; categoryId: string }) => (
    editing ? admin.updateSubject(editing.id, draft) : admin.createSubject(draft)
  ));

  // La primera área del catálogo queda elegida al cargar, para crear sin tener que elegirla.
  useEffect(() => {
    if (!categoryId && categories[0]) setCategoryId(categories[0].id);
  }, [categories, categoryId]);

  const nameProblem = checkSubjectName(name);
  const reset = () => {
    setEditing(null);
    setName('');
    setTouched(false);
    setCategoryId(categories[0]?.id ?? '');
  };
  const startEdit = (x: AdminSubject) => {
    setEditing(x);
    setName(x.name);
    setCategoryId(x.categoryId);
    setTouched(false);
    setMessage('');
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (nameProblem || !categoryId) return;
    const wasEditing = editing;
    const r = await save.run({ name, categoryId });
    if (r.ok) {
      setMessage(wasEditing ? `Materia «${r.value.name}» actualizada.` : `Materia «${r.value.name}» creada.`);
      reset();
      list.reload();
    }
  };

  return (
    <section aria-labelledby="materias-title" className={s.stack}>
      <h2 id="materias-title" className={s.h2}>Materias</h2>
      <p className={s.muted}>
        Las materias aparecen en la cartelera y en la búsqueda de tutores. Una materia que ya usan publicaciones
        o tutores se edita; no se borra.
      </p>

      <form className={s.card} onSubmit={submit} noValidate aria-label={editing ? 'Editar materia' : 'Nueva materia'}>
        <h3 className={s.h3}>{editing ? `Editar «${editing.name}»` : 'Nueva materia'}</h3>
        <TextField label="Nombre" maxLength={120} value={name} onChange={(e) => setName(e.target.value)}
          error={touched ? nameProblem ?? undefined : undefined} />
        <SelectField label="Área" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </SelectField>
        {save.error ? <Notice tone="error">{save.error}</Notice> : null}
        <div className={s.row}>
          <Button type="submit" tone="primary" size="small" disabled={save.pending}>
            {save.pending ? 'Guardando…' : editing ? 'Guardar cambios' : 'Crear materia'}
          </Button>
          {editing ? <Button tone="ghost" size="small" onClick={reset}>Cancelar edición</Button> : null}
        </div>
      </form>

      {message ? <Notice tone="success">{message}</Notice> : null}
      <SubjectTable list={list} onEdit={startEdit} />
    </section>
  );
}

function SubjectTable({ list, onEdit }: { list: ReturnType<typeof useAsync<AdminSubject[]>>; onEdit(x: AdminSubject): void }) {
  const { admin } = useRepositories();
  const remove = useAction(admin.deleteSubject);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const rows = list.data;

  if (list.error) {
    return <LoadError title="No pudimos cargar las materias." error={list.error} onRetry={list.reload} retrying={list.loading} />;
  }
  if (!rows) return <p className={s.muted} role="status">Cargando materias…</p>;
  if (rows.length === 0) return <p className={s.muted}>Aún no hay materias en el catálogo. Crea la primera arriba.</p>;

  const borrar = async (x: AdminSubject) => {
    const r = await remove.run(x.id);
    setConfirmId(null);
    if (r.ok) list.reload();
  };

  return (
    <div className={s.scroll}>
      {remove.error ? <Notice tone="error">{remove.error}</Notice> : null}
      <table className={s.table}>
        <thead>
          <tr>
            <th scope="col">Materia</th><th scope="col">Área</th>
            <th scope="col">Publicaciones</th><th scope="col">Tutores</th><th scope="col">Acciones</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((x) => {
            const blocked = deleteBlockReason(x);
            return (
              <tr key={x.id}>
                <td>{x.name}</td>
                <td>{x.categoryName}</td>
                <td>{x.posts}</td>
                <td>{x.tutors}</td>
                <td>
                  <div className={s.row}>
                    <Button tone="ghost" size="small" onClick={() => onEdit(x)} aria-label={`Editar ${x.name}`}>Editar</Button>
                    {confirmId === x.id ? (
                      <>
                        <span className={s.muted}>¿Borrar «{x.name}»?</span>
                        <Button tone="danger" size="small" disabled={remove.pending} onClick={() => borrar(x)}>Sí, borrar</Button>
                        <Button tone="ghost" size="small" onClick={() => setConfirmId(null)}>No</Button>
                      </>
                    ) : (
                      <Button tone="ghost" size="small" disabled={blocked !== null} title={blocked ?? undefined}
                        aria-label={`Borrar ${x.name}`} onClick={() => setConfirmId(x.id)}>Borrar</Button>
                    )}
                  </div>
                  {blocked ? <p className={s.muted}>En uso: se edita, no se borra.</p> : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
