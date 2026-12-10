import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import { Button, Notice, SelectField } from '@/ui/components/controls';
import s from './Admin.module.css';

const ACTIONS = [
  ['LOCAL_LOGIN', 'Ingreso de administrador'],
  ['TUTOR_APPROVED', 'Aprobó un tutor'],
  ['TUTOR_REJECTED', 'Rechazó un tutor'],
  ['SYNTHETIC_ENABLED', 'Activó los datos de prueba'],
  ['SYNTHETIC_DISABLED', 'Desactivó los datos de prueba'],
  ['REFUND_MARKED', 'Marcó un reembolso como hecho'],
] as const;

const when = new Intl.DateTimeFormat('es-CO', { dateStyle: 'medium', timeStyle: 'short' });

/** Registro de lo que hizo la administración. Solo se lee: no se edita ni se borra. */
export function AuditPanel() {
  const { admin } = useRepositories();
  const [action, setAction] = useState('');
  const [page, setPage] = useState(1);
  const log = useAsync(() => admin.audit({ action: action || undefined, page }), [admin, action, page]);
  const d = log.data;
  const pages = d ? Math.max(1, Math.ceil(d.count / d.pageSize)) : 1;

  return (
    <section aria-labelledby="audit-title" className={s.stack}>
      <h2 id="audit-title" className={s.h2}>Auditoría</h2>
      <p className={s.muted}>Quién hizo qué y cuándo. Lo más reciente va primero.</p>
      <SelectField label="Filtrar por acción" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }}>
        <option value="">Todas</option>
        {ACTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </SelectField>
      {log.error ? <Notice tone="error">{log.error.message}</Notice> : null}
      {log.loading && !d ? <p className={s.muted}>Cargando…</p> : null}
      {d?.results.length === 0 ? <p className={s.muted}>No hay registros con ese filtro.</p> : null}
      {d?.results.length ? (
        <div className={s.scroll}>
          <table className={s.table}>
            <thead>
              <tr><th scope="col">Cuándo</th><th scope="col">Quién</th><th scope="col">Qué</th><th scope="col">Sobre</th><th scope="col">Detalle</th></tr>
            </thead>
            <tbody>
              {d.results.map((r) => (
                <tr key={r.id}>
                  <td>{when.format(new Date(r.createdAt))}</td>
                  <td>{r.actorLabel}</td>
                  <td>{r.actionLabel}</td>
                  <td>{r.targetLabel || '—'}</td>
                  <td>{r.detail || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {d && pages > 1 ? (
        <div className={s.row}>
          <Button tone="ghost" size="small" disabled={page <= 1} onClick={() => setPage(page - 1)}>Anterior</Button>
          <span className={s.muted}>Página {page} de {pages}</span>
          <Button tone="ghost" size="small" disabled={page >= pages} onClick={() => setPage(page + 1)}>Siguiente</Button>
        </div>
      ) : null}
    </section>
  );
}
