import { useState } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAsync } from '@/application/useAsync';
import type { AdminMetrics, SessionStatus, SubjectMetric } from '@/domain/types';
import { Button, Notice, SelectField, TextField } from '@/ui/components/controls';
import { BarList, ChartCard, Kpi, LineChart, type BarRow } from './Charts';
import { percent, rangeFor, type RangePreset } from './chartMath';
import s from './Admin.module.css';
import c from './Charts.module.css';

const STATUS_LABEL: Record<SessionStatus, string> = { SCHEDULED: 'Programadas', COMPLETED: 'Realizadas', CANCELLED: 'Canceladas' };
const PRESETS: { value: RangePreset; label: string }[] = [
  { value: 'month', label: 'Último mes' }, { value: 'quarter', label: 'Últimos 3 meses' }, { value: 'all', label: 'Todo' },
];
const pesos = (n: number) => `$${n.toLocaleString('es-CO')}`; // cero es "$0", no "Gratis"

/**
 * Tablero de métricas de la administración local. Cifras y gráficos salen del servidor (`/admin/metrics/`).
 * Los filtros de materia, tutor y estado acotan tutorías, cobros y cancelaciones. Las cuentas demo solo se suman si se piden.
 */
export function MetricsPanel() {
  const { admin } = useRepositories();
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [includeDemo, setIncludeDemo] = useState(false);
  const [subjectId, setSubjectId] = useState('');
  const [tutorId, setTutorId] = useState('');
  const [status, setStatus] = useState<SessionStatus | ''>('');
  const [preset, setPreset] = useState<RangePreset | null>(null);
  const badRange = !!from && !!to && to < from;

  const m = useAsync(
    () => (badRange ? Promise.resolve(undefined) : admin.metrics({
      from: from || undefined, to: to || undefined, includeDemo,
      subjectId: subjectId || undefined, tutorId: tutorId || undefined, status: status || undefined,
    })),
    [admin, from, to, includeDemo, subjectId, tutorId, status, badRange],
  );
  const d: AdminMetrics | undefined = m.data;

  const choose = (p: RangePreset) => {
    const r = rangeFor(p, new Date());
    setPreset(p); setFrom(r.from); setTo(r.to);
  };
  const clear = () => {
    setPreset(null); setFrom(''); setTo(''); setIncludeDemo(false); setSubjectId(''); setTutorId(''); setStatus('');
  };

  return (
    <section aria-labelledby="metrics-title" className={s.stack}>
      <h2 id="metrics-title" className={s.h2}>Métricas</h2>
      <p className={s.muted}>Tutorías, cobros y cancelaciones. Cambia los filtros y el tablero se actualiza.</p>

      <div className={s.row} role="group" aria-label="Periodo rápido">
        {PRESETS.map((p) => (
          <Button key={p.value} size="small" tone={preset === p.value ? 'primary' : 'ghost'}
            aria-pressed={preset === p.value} onClick={() => choose(p.value)}>{p.label}</Button>
        ))}
      </div>

      <div className={s.filters}>
        <TextField label="Desde" type="date" value={from} onChange={(e) => { setFrom(e.target.value); setPreset(null); }} />
        <TextField label="Hasta" type="date" value={to} onChange={(e) => { setTo(e.target.value); setPreset(null); }}
          error={badRange ? 'La fecha final no puede ser anterior a la inicial.' : undefined} />
        <SelectField label="Materia" value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
          <option value="">Todas</option>
          {(d?.options.subjects ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </SelectField>
        <SelectField label="Tutor" value={tutorId} onChange={(e) => setTutorId(e.target.value)}>
          <option value="">Todos</option>
          {(d?.options.tutors ?? []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </SelectField>
        <SelectField label="Estado" value={status} onChange={(e) => setStatus(e.target.value as SessionStatus | '')}>
          <option value="">Todos</option>
          {(Object.keys(STATUS_LABEL) as SessionStatus[]).map((v) => <option key={v} value={v}>{STATUS_LABEL[v]}</option>)}
        </SelectField>
        <label className={s.check}>
          <input type="checkbox" checked={includeDemo} onChange={(e) => setIncludeDemo(e.target.checked)} />
          <span>Incluir cuentas de demostración</span>
        </label>
        <Button tone="ghost" size="small" onClick={clear}>Limpiar filtros</Button>
      </div>

      {m.error ? <Notice tone="error">{m.error.message}</Notice> : null}
      {m.loading && !d ? <p className={s.muted}>Cargando…</p> : null}

      {d ? (
        <div className={c.grid} data-testid="metrics-dashboard">
          <dl className={c.kpis} aria-label="Indicadores principales">
            <Kpi label="Tutorías" value={d.sessions.total}
              hint={`${d.sessions.scheduled} programadas · ${d.sessions.completed} realizadas`} />
            <Kpi label="Realizadas" value={d.sessions.completed} tone="ok"
              hint={d.sessions.total ? `${percent(d.sessions.completed / d.sessions.total)} del total` : 'Sin tutorías en el filtro'} />
            <Kpi label="Canceladas" value={d.sessions.cancelled} tone="alert"
              hint={`Tasa de cancelación ${percent(d.sessions.cancellationRate)}`} />
            <Kpi label="Cobrado" value={pesos(d.revenue.collected)} tone="ok"
              hint={`${d.revenue.paidSeats} ${d.revenue.paidSeats === 1 ? 'pago vigente' : 'pagos vigentes'}`} />
            <Kpi label="Ticket promedio" value={pesos(d.revenue.averageTicket)} hint="Por cupo pagado" />
            <Kpi label="Por devolver" value={pesos(d.revenue.refundPending)} tone="alert"
              hint={`Devuelto: ${pesos(d.revenue.refunded)}`} />
            <Kpi label="Usuarios" value={d.users.total}
              hint={d.users.newInPeriod !== null ? `${d.users.newInPeriod} nuevos en el periodo` : `${d.users.tutorsApproved} tutores aprobados`} />
          </dl>

          <ChartCard title="Tutorías por día">
            <LineChart
              title="Tutorías por día"
              labels={d.daily.map((x) => x.date)}
              series={[
                { name: 'Tutorías', tone: 'accent', values: d.daily.map((x) => x.total) },
                { name: 'Canceladas', tone: 'alert', values: d.daily.map((x) => x.cancelled) },
              ]}
              format={(n) => String(Math.round(n))}
              empty="Sin tutorías en este periodo."
            />
          </ChartCard>

          <ChartCard title="Ingresos por día">
            <LineChart
              title="Ingresos por día"
              labels={d.daily.map((x) => x.date)}
              series={[{ name: 'Cobrado (COP)', tone: 'ok', values: d.daily.map((x) => x.collected) }]}
              format={(n) => `$${Math.round(n / 1000)} mil`}
              empty="Sin cobros en este periodo."
            />
          </ChartCard>

          <ChartCard title="Tutorías por materia">
            <BarList ariaLabel="Tutorías por materia" rows={subjectBars(d.sessions.bySubject)}
              empty="Aún no hay tutorías en este periodo." />
            <Legend />
          </ChartCard>

          <ChartCard title="Tutores con más tutorías">
            <BarList ariaLabel="Tutores con más tutorías" rows={tutorBars(d.sessions.byTutor)}
              empty="Sin tutores con tutorías en este periodo." />
            <Legend />
          </ChartCard>

          <div className={c.wide}>
            <SubjectTable title="Detalle por materia" rows={d.sessions.bySubject} empty="Aún no hay tutorías en este periodo." />
          </div>
          {d.cancellations.bySubject.length ? (
            <div className={c.wide}>
              <SubjectTable title="Materias con más cancelaciones" rows={d.cancellations.bySubject} empty="" />
            </div>
          ) : null}
          <p className={`${c.wide} ${s.muted}`}>
            Publicaciones retiradas por su autor: {d.cancellations.postsWithdrawn}.
            {' '}Los cobros que se devuelven no son automáticos: revísalos en la sección de reembolsos.
          </p>
        </div>
      ) : null}
    </section>
  );
}

function Legend() {
  return (
    <p className={c.legend} aria-hidden="true">
      <span className={c.key}><i data-tone="ok" />Realizadas</span>
      <span className={c.key}><i data-tone="accent" />Programadas</span>
      <span className={c.key}><i data-tone="alert" />Canceladas</span>
    </p>
  );
}

interface Counted {
  label: string;
  total: number;
  completed: number;
  cancelled: number;
  cancellationRate: number;
}

/** Barra apilada por fila: realizadas, programadas y canceladas. Solo las 8 con más tutorías. */
function stackedRows(rows: Counted[]): BarRow[] {
  return rows.slice(0, 8).map((r) => ({
    label: r.label,
    parts: [
      { name: 'Realizadas', value: r.completed, tone: 'ok' },
      { name: 'Programadas', value: r.total - r.completed - r.cancelled, tone: 'accent' },
      { name: 'Canceladas', value: r.cancelled, tone: 'alert' },
    ],
    note: `${r.total} · ${percent(r.cancellationRate)} canceladas`,
  }));
}

const subjectBars = (rows: SubjectMetric[]) => stackedRows(rows.map((r) => ({ ...r, label: r.subject })));
const tutorBars = (rows: AdminMetrics['sessions']['byTutor']) => stackedRows(rows.map((r) => ({ ...r, label: r.tutor })));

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
