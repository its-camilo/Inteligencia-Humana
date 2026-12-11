/**
 * Matemática de los gráficos del tablero (sin React ni librerías). Los gráficos se dibujan con SVG y CSS propios.
 */

/** Techo "redondo" para el eje: 7 → 10, 42 → 50, 1200 → 2000. Nunca menor que 1, para no dividir entre cero. */
export function niceMax(max: number): number {
  if (!Number.isFinite(max) || max <= 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(max));
  for (const step of [1, 2, 2.5, 5, 10]) {
    if (step * magnitude >= max) return step * magnitude;
  }
  return 10 * magnitude;
}

/** Valor → coordenada vertical (0 arriba) dentro de una altura, con un eje que empieza en 0. */
export function yFor(value: number, axisMax: number, height: number): number {
  const ratio = axisMax > 0 ? Math.min(Math.max(value / axisMax, 0), 1) : 0;
  return height - ratio * height;
}

/** Puntos de una serie repartida en x de forma uniforme. Devuelve el atributo `points` de una polilínea. */
export function linePoints(values: number[], axisMax: number, width: number, height: number): string {
  if (values.length === 0) return '';
  const step = values.length > 1 ? width / (values.length - 1) : 0;
  return values.map((v, i) => `${(i * step).toFixed(1)},${yFor(v, axisMax, height).toFixed(1)}`).join(' ');
}

/** Índices de las etiquetas del eje x: primera, última y unas pocas intermedias, sin pasar de `max`. */
export function labelIndexes(count: number, max = 6): number[] {
  if (count <= 0) return [];
  if (count <= max) return Array.from({ length: count }, (_, i) => i);
  const picks = new Set<number>([0, count - 1]);
  for (let k = 1; k < max - 1; k++) picks.add(Math.round((k * (count - 1)) / (max - 1)));
  return [...picks].sort((a, b) => a - b);
}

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

/** "2026-12-14" → "14 dic" (para el eje). */
export function shortDay(day: string): string {
  const [y, m, d] = day.split('-').map(Number);
  if (!y || !m || !d) return day;
  return new Intl.DateTimeFormat('es-CO', { day: 'numeric', month: 'short' }).format(new Date(y, m - 1, d)).replace('.', '');
}
