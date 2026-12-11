import type { ReactNode } from 'react';
import s from './Charts.module.css';

/** Color por significado: completadas, programadas y canceladas siempre igual en todos los gráficos. */
export type Tone = 'ok' | 'accent' | 'alert' | 'ink';

export interface BarRow {
  label: string;
  /** Partes de la barra, en orden. Su suma es el total de la fila. */
  parts: { name: string; value: number; tone: Tone }[];
  /** Texto a la derecha de la barra (p. ej. "12 · 25 % canceladas"). */
  note?: string;
}

/** Barras horizontales apiladas hechas con CSS. Cada parte tiene nombre para que la leyenda y el texto lo digan. */
export function BarList({ rows, empty, ariaLabel }: { rows: BarRow[]; empty: string; ariaLabel: string }) {
  if (rows.length === 0) return <p className={s.empty}>{empty}</p>;
  const max = Math.max(1, ...rows.map((r) => r.parts.reduce((sum, p) => sum + p.value, 0)));
  return (
    <ul className={s.bars} aria-label={ariaLabel}>
      {rows.map((row) => {
        const total = row.parts.reduce((sum, p) => sum + p.value, 0);
        return (
          <li key={row.label} className={s.barRow}>
            <div className={s.barHead}>
              <span className={s.barLabel} title={row.label}>{row.label}</span>
              {row.note ? <span className={s.barNote}>{row.note}</span> : null}
            </div>
            <div className={s.track} role="img" aria-label={`${row.label}: ${total}. ${row.parts.map((p) => `${p.name} ${p.value}`).join(', ')}`}>
              {row.parts.map((p) => p.value > 0 ? (
                <span key={p.name} className={s.seg} data-tone={p.tone} style={{ width: `${(p.value / max) * 100}%` }} />
              ) : null)}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** Tarjeta de indicador: una cifra grande, su nombre y una línea de contexto. */
export function Kpi({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: Tone }) {
  return (
    <div className={s.kpi} data-tone={tone}>
      <dt>{label}</dt>
      <dd>{value}</dd>
      {hint ? <p className={s.kpiHint}>{hint}</p> : null}
    </div>
  );
}

/** Contenedor de un gráfico con título. */
export function ChartCard({ title, children, wide }: { title: string; children: ReactNode; wide?: boolean }) {
  return (
    <section className={`${s.card} ${wide ? s.wide : ''}`} aria-label={title}>
      <h3 className={s.cardTitle}>{title}</h3>
      {children}
    </section>
  );
}
