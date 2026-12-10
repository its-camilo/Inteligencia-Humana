import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import type { SubjectMetric } from '@/domain/types';
import { Notice, TextField } from '@/ui/components/controls';
import s from './Admin.module.css';

const percent = (x: number) => `${Math.round(x * 100)} %`;

/** Cifras de uso. Sin fechas cuenta todo; las cuentas demo solo se suman si se pide. */
export function MetricsPanel() {
  const { admin } = useRepositories();
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [includeDemo, setIncludeDemo] = useState(false);
  const badRange = !!from && !!to && to < from;
  const m = useAsync(
    () => (badRange ? Promise.resolve(undefined) : admin.metrics({ from: from || undefined, to: to || undefined, includeDemo })),
    [admin, from, to, includeDemo, badRange],
  );
  const d = m.data;

  return (
    <section aria-labelledby="metrics-title" className={s.stack}>
      <h2 id="metrics-title" className={s.h2}>Métricas</h2>
      <div className={s.filters}>
        <TextField label="Desde" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <TextField label="Hasta" type="date" value={to} onChange={(e) => setTo(e.target.value)}
          error={badRange ? 'La fecha final no puede ser anterior a la inicial.' : undefined} />
        <label className={s.check}>
          <input type="checkbox" checked={includeDemo} onChange={(e) => setIncludeDemo(e.target.checked)} />
          <span>Incluir cuentas de demostración</span>
        </label>
      </div>
      {m.error ? <Notice tone="error">{m.error.message}</Notice> : null}
      {m.loading && !d ? <p className={s.muted}>Cargando…</p> : null}
      {d ? (
        <>
          <dl className={s.counts}>
            <Stat label="Usuarios" value={d.users.total} />
            {d.users.newInPeriod !== null ? <Stat label="Nuevos en el periodo" value={d.users.newInPeriod} /> : null}
            <Stat label="Tutores aprobados" value={d.users.tutorsApproved} />
            <Stat label="Tutores en revisión" value={d.users.tutorsPending} />
            <Stat label="Tutores rechazados" value={d.users.tutorsRejected} />
            <Stat label="Tutorías" value={d.sessions.total} />
            <Stat label="Programadas" value={d.sessions.scheduled} />
            <Stat label="Realizadas" value={d.sessions.completed} />
            <Stat label="Canceladas" value={d.sessions.cancelled} />
            <Stat label="Tasa de cancelación" value={percent(d.sessions.cancellationRate)} />
            <Stat label="Publicaciones retiradas" value={d.cancellations.postsWithdrawn} />
          </dl>
          <SubjectTable title="Tutorías por materia" rows={d.sessions.bySubject} empty="Aún no hay tutorías en este periodo." />
          {d.cancellations.bySubject.length ? (
            <SubjectTable title="Materias con más cancelaciones" rows={d.cancellations.bySubject} empty="" />
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return <div><dt>{label}</dt><dd>{value}</dd></div>;
}

function SubjectTable({ title, rows, empty }: { title: string; rows: SubjectMetric[]; empty: string }) {
  return (
    <div className={s.stack}>
      <h3 className={s.h3}>{title}</h3>
      {rows.length === 0 ? <p className={s.muted}>{empty}</p> : (
        <div className={s.scroll}>
          <table className={s.table}>
            <thead>
              <tr>
                <th scope="col">Materia</th><th scope="col">Total</th><th scope="col">Realizadas</th>
                <th scope="col">Canceladas</th><th scope="col">Cancelación</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.subjectId}>
                  <th scope="row">{r.subject}</th><td>{r.total}</td><td>{r.completed}</td>
                  <td>{r.cancelled}</td><td>{percent(r.cancellationRate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
