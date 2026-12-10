import type { COP, ISODateTime, Modality, PostType } from '@/domain/types';

const cop = new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 });
const day = new Intl.DateTimeFormat('es-CO', { weekday: 'long', day: 'numeric', month: 'long' });
const dayShort = new Intl.DateTimeFormat('es-CO', { weekday: 'short', day: 'numeric', month: 'short' });
const time = new Intl.DateTimeFormat('es-CO', { hour: 'numeric', minute: '2-digit' });

export const formatCOP = (v: COP) => (v === 0 ? 'Gratis' : cop.format(v));
export const formatDay = (iso: ISODateTime) => capitalize(day.format(new Date(iso)));
export const formatDayShort = (iso: ISODateTime) => dayShort.format(new Date(iso)).replace(/\./g, '');
export const formatTime = (iso: ISODateTime) => time.format(new Date(iso)).replace(/\s/g, ' ');
export const formatRange = (a: ISODateTime, b: ISODateTime) => `${formatTime(a)} a ${formatTime(b)}`;

/** "Hoy", "Mañana", "En 3 días" — orienta más rápido que la fecha sola. */
export function relativeDay(iso: ISODateTime, now = new Date()): string {
  const d = new Date(iso);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(d) - start(now)) / 86400000);
  if (diff === 0) return 'Hoy';
  if (diff === 1) return 'Mañana';
  if (diff > 1 && diff < 7) return `En ${diff} días`;
  return formatDayShort(iso);
}

export const WEEKDAYS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'] as const;

const clock = new Intl.DateTimeFormat('es-CO', { hour: 'numeric', minute: '2-digit' });
/** "14:00" → "2:00 p. m." */
export const formatClock = (hhmm: string) => {
  const [h = 0, m = 0] = hhmm.split(':').map(Number);
  return clock.format(new Date(2000, 0, 1, h, m)).replace(/\s/g, ' ');
};

/** Franja semanal en una línea: "Lunes, 2:00 p. m. a 4:00 p. m." o "Todos los días, 2:00 p. m. a 4:00 p. m.". */
export const formatSlot = (x: { weekday: number | null; startTime: string; endTime: string }) =>
  `${x.weekday === null ? 'Todos los días' : WEEKDAYS[x.weekday]}, ${formatClock(x.startTime)} a ${formatClock(x.endTime)}`;

export const modalityLabel: Record<Modality, string> = { IN_PERSON: 'Presencial', VIRTUAL: 'Virtual' };
export const postTypeLabel: Record<PostType, string> = { REQUEST: 'Busco tutor', OFFER: 'Doy clase' };

export function capitalize(s: string) { return s.charAt(0).toUpperCase() + s.slice(1); }

/** Reputación real: "0 tutorías realizadas", "1 tutoría realizada", "5 tutorías realizadas". */
export const tutoringsDone = (n: number) => `${n} ${n === 1 ? 'tutoría realizada' : 'tutorías realizadas'}`;

/** "Ingeniería de Sistemas y Computación, semestre 8". Omite lo que falte. */
export const academicLine = (program?: string, semester?: number | null) =>
  [program, semester ? `semestre ${semester}` : ''].filter(Boolean).join(', ');

export function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('');
}

export function firstName(name: string) { return name.split(/\s+/)[0] ?? name; }

/** Rotación estable por id: cada volante queda torcido siempre igual. */
export function tiltFor(id: string, max = 1.6): number {
  let h = 0;
  for (const ch of id) h = (h * 31 + ch.charCodeAt(0)) | 0;
  return ((Math.abs(h) % 1000) / 1000) * 2 * max - max;
}

/** Calificación real: "4.5 de 5 (3 reseñas)" o "Sin reseñas todavía". Sin reseñas nunca se muestra 0. */
export const ratingLine = (avg: number | null | undefined, count: number | undefined) =>
  avg == null || !count ? 'Sin reseñas todavía' : `${avg.toFixed(1)} de 5 (${count} ${count === 1 ? 'reseña' : 'reseñas'})`;

/** Estrellas como texto: "★★★★☆". */
export const starsText = (rating: number) => '★'.repeat(Math.round(rating)) + '☆'.repeat(5 - Math.round(rating));

/** Reputación en una línea: "5 tutorías realizadas · 4.5 de 5 (3 reseñas)". */
export const reputationLine = (r: { completedTutorings: number; ratingAvg: number | null; ratingCount: number }) =>
  `${tutoringsDone(r.completedTutorings)} · ${ratingLine(r.ratingAvg, r.ratingCount)}`;
