/**
 * Matemática de los gráficos del tablero (sin React ni librerías). Las barras se dibujan con CSS propio.
 */

/** Porcentaje entero para mostrar: 0.5 → "50 %". */
export const percent = (x: number) => `${Math.round(x * 100)} %`;

export type RangePreset = 'month' | 'quarter' | 'all';

/** Fechas AAAA-MM-DD para un preset, contando hasta hoy. `all` deja el rango vacío (todo). */
export function rangeFor(preset: RangePreset, today: Date): { from: string; to: string } {
  if (preset === 'all') return { from: '', to: '' };
  const to = iso(today);
  const from = new Date(today);
  from.setDate(from.getDate() - (preset === 'month' ? 30 : 90));
  return { from: iso(from), to };
}

function iso(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
