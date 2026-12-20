import { useEffect, useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { AdminAccount } from '@/domain/types';
import { pageCount } from '@/domain/pagination';
import { Button, Notice, TextField } from '@/ui/components/controls';
import { LoadError } from '@/ui/components/LoadError';
import { Pager } from '@/ui/components/Pager';
import s from './Admin.module.css';

const TUTOR_STATUS: Record<string, string> = {
  APPROVED: 'Tutor aprobado', PENDING: 'Tutor en revisión', REJECTED: 'Tutor rechazado',
};

/** HU-18: buscar cuentas y activarlas o desactivarlas. Las de administración y la propia no se desactivan. */
export function AccountsPanel() {
  const { admin } = useRepositories();
  const { account: me } = useSession();
  const [typed, setTyped] = useState('');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [message, setMessage] = useState('');
  const list = useAsync(() => admin.accounts({ q: q || undefined, page }), [admin, q, page]);
  const d = list.data;

  // La búsqueda se aplica tras una pausa corta, y cada cambio vuelve a la primera página.
  useEffect(() => {
    const t = setTimeout(() => { setQ(typed.trim()); setPage(1); }, 300);
    return () => clearTimeout(t);
  }, [typed]);

  return (
    <section aria-labelledby="cuentas-title" className={s.stack}>
      <h2 id="cuentas-title" className={s.h2}>Cuentas</h2>
      <p className={s.muted}>
        Busca por nombre o correo. Una cuenta desactivada no puede entrar, y puedes volver a activarla.
        Las cuentas de administración no se desactivan desde aquí.
      </p>
      <TextField label="Buscar por nombre o correo" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} />
      {message ? <Notice tone="success">{message}</Notice> : null}

      {list.error ? (
        <LoadError title="No pudimos cargar las cuentas." error={list.error} onRetry={list.reload} retrying={list.loading} />
      ) : list.loading && !d ? (
        <p className={s.muted} role="status">Cargando cuentas…</p>
      ) : d && d.count === 0 ? (
        <p className={s.muted}>No hay cuentas que coincidan con esa búsqueda.</p>
      ) : d ? (
        <>
          <div className={s.scroll}>
            <table className={s.table} aria-busy={list.loading}>
              <thead>
                <tr>
                  <th scope="col">Nombre</th><th scope="col">Correo</th><th scope="col">Rol</th>
                  <th scope="col">Estado</th><th scope="col">Acción</th>
                </tr>
              </thead>
              <tbody>
                {d.results.map((a) => (
                  <AccountRow key={a.id} account={a} isMe={a.id === me?.id}
                    onDone={(text) => { setMessage(text); list.reload(); }} />
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={d.page} pages={pageCount(d.count, d.pageSize)} label="Páginas de cuentas" onPage={setPage} />
        </>
      ) : null}
    </section>
  );
}

function AccountRow({ account: a, isMe, onDone }: { account: AdminAccount; isMe: boolean; onDone(message: string): void }) {
  const { admin } = useRepositories();
  const change = useAction(admin.setAccountActive);
  const [confirming, setConfirming] = useState(false);
  const blocked = a.protected || isMe;
  const hint = isMe ? 'Es tu cuenta.' : a.protected ? 'Cuenta de administración.' : null;
  const role = a.role === 'TUTOR' ? 'Tutor' : 'Aprendiz';
  const tutor = a.tutorStatus ? TUTOR_STATUS[a.tutorStatus] : null;

  const apply = async (active: boolean) => {
    const r = await change.run(a.id, active);
    setConfirming(false);
    if (!r.ok) return;
    // Issue #93, punto 1: al desactivar, sus tutorías futuras se cancelan y sus pagos quedan en Reembolsos.
    const cancelled = r.value.cancelledSessions ?? 0;
    const extra = active || !cancelled
      ? ''
      : ` Se cancelaron ${cancelled} ${cancelled === 1 ? 'tutoría futura' : 'tutorías futuras'}: sus pagos quedaron en Reembolsos.`;
    onDone(`${a.fullName} quedó ${active ? 'activada' : 'desactivada'}.${extra}`);
  };

  return (
    <tr>
      <td>{a.fullName}</td>
      <td>{a.email}</td>
      <td>{role}{tutor ? <><br /><span className={s.muted}>{tutor}</span></> : null}</td>
      <td>{a.isActive ? 'Activa' : 'Desactivada'}</td>
      <td>
        {!a.isActive ? (
          <Button tone="ghost" size="small" disabled={change.pending || blocked} onClick={() => apply(true)}
            aria-label={`Activar a ${a.fullName}`}>Activar</Button>
        ) : confirming ? (
          <div className={s.row}>
            <span className={s.muted}>
              ¿Desactivar a {a.fullName}? No podrá entrar hasta que la reactives. Sus tutorías futuras se cancelan, las
              otras personas reciben aviso y los pagos quedan por devolver en Reembolsos.
            </span>
            <Button tone="danger" size="small" disabled={change.pending} onClick={() => apply(false)}>Sí, desactivar</Button>
            <Button tone="ghost" size="small" onClick={() => setConfirming(false)}>No</Button>
          </div>
        ) : (
          <Button tone="ghost" size="small" disabled={blocked} onClick={() => setConfirming(true)}
            aria-label={`Desactivar a ${a.fullName}`}>Desactivar</Button>
        )}
        {hint && a.isActive ? <p className={s.muted}>{hint}</p> : null}
        {change.error ? <Notice tone="error">{change.error}</Notice> : null}
      </td>
    </tr>
  );
}
