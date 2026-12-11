import type { ReactNode } from 'react';
import { labelIndexes, linePoints, niceMax, shortDay, yFor } from './chartMath';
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

export interface LineSeries {
  name: string;
  tone: Tone;
  values: number[];
}

/** Líneas sobre el tiempo, en SVG propio. El eje siempre empieza en 0 y la leyenda va debajo. */
export function LineChart({ title, labels, series, format, empty }: {
  title: string;
  labels: string[];
  series: LineSeries[];
  format: (n: number) => string;
  empty: string;
}) {
  if (labels.length === 0) return <p className={s.empty}>{empty}</p>;
  const W = 640;
  const H = 180;
  const axisMax = niceMax(Math.max(0, ...series.flatMap((x) => x.values)));
  const ticks = [0, 0.5, 1].map((r) => ({ value: axisMax * r, y: yFor(axisMax * r, axisMax, H) }));
  const picks = labelIndexes(labels.length);
  const x = (i: number) => (labels.length > 1 ? (i / (labels.length - 1)) * W : W / 2);
  const summary = series.map((line) => `${line.name}: ${line.values.reduce((a, b) => a + b, 0)}`).join('; ');

  return (
    <figure className={s.figure}>
      <svg viewBox={`-44 -8 ${W + 60} ${H + 36}`} className={s.svg} role="img" aria-label={`${title}. ${summary}`}>
        {ticks.map((t) => (
          <g key={t.value}>
            <line x1={0} x2={W} y1={t.y} y2={t.y} className={s.gridLine} />
            <text x={-8} y={t.y + 4} textAnchor="end" className={s.tick}>{format(t.value)}</text>
          </g>
        ))}
        {series.map((line) => (
          <g key={line.name} data-tone={line.tone}>
            <polyline points={linePoints(line.values, axisMax, W, H)} className={s.line} fill="none" />
            {line.values.map((v, i) => (
              <circle key={i} cx={x(i)} cy={yFor(v, axisMax, H)} r={3} className={s.dot}>
                <title>{`${line.name}, ${shortDay(labels[i] ?? '')}: ${format(v)}`}</title>
              </circle>
            ))}
          </g>
        ))}
        {picks.map((i) => (
          <text key={i} x={x(i)} y={H + 22} textAnchor={i === 0 ? 'start' : i === labels.length - 1 ? 'end' : 'middle'} className={s.tick}>
            {shortDay(labels[i] ?? '')}
          </text>
        ))}
      </svg>
      <figcaption className={s.legend}>
        {series.map((line) => (
          <span key={line.name} className={s.key}><i data-tone={line.tone} aria-hidden="true" />{line.name}</span>
        ))}
      </figcaption>
    </figure>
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
