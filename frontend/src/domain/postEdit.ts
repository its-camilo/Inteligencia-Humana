/**
 * Edición de una publicación (issue #93, punto 6). Mismas reglas que backend/tutoring/services.py (EDIT_*):
 * - Título, descripción, lugar y materia: siempre, mientras la publicación esté abierta o agendada.
 * - Precio, fecha y hora, cupo: solo si no hay inscritos ni pagos.
 * - Tipo y modalidad no se cambian. Con menos de 15 minutos para el inicio, o ya iniciada, no se edita.
 */
import type { PostView } from './types.ts';
import { CANCEL_DEADLINE_MINUTES } from './rules.ts';

export type LockedField = 'price' | 'startsAt' | 'endsAt' | 'capacity';

/** Campos que se pueden tocar sin importar quién se inscribió. */
export const ALWAYS_EDITABLE = ['subjectId', 'title', 'description', 'place'] as const;

const LOCK_NAMES: Record<LockedField, string> = {
  price: 'el precio',
  startsAt: 'la fecha y hora de inicio',
  endsAt: 'la hora de fin',
  capacity: 'el cupo',
};

/** Qué campos quedan bloqueados. Con inscritos o pagos, precio, horario y cupo (el cupo solo en una oferta). */
export function lockedFields(post: Pick<PostView, 'type'>, hasEnrollments: boolean): LockedField[] {
  if (!hasEnrollments) return [];
  return post.type === 'OFFER' ? ['price', 'startsAt', 'endsAt', 'capacity'] : ['price', 'startsAt', 'endsAt'];
}

/** Por qué no se puede editar esta publicación ahora, o null si se puede. */
export function editBlock(post: Pick<PostView, 'status' | 'startsAt'>, now: Date = new Date()): string | null {
  if (post.status !== 'OPEN' && post.status !== 'FULL') return 'Esta publicación ya no se puede editar.';
  const start = Date.parse(post.startsAt);
  if (start <= now.getTime()) return 'La clase ya empezó: no se puede editar.';
  if (start - now.getTime() < CANCEL_DEADLINE_MINUTES * 60_000) {
    return 'Con menos de 15 minutos para el inicio ya no se puede editar.';
  }
  return null;
}

/** Campos bloqueados que se intentan cambiar (mismo valor no cuenta como cambio). */
export function changedLocked(
  current: Partial<Record<LockedField, string | number>>,
  next: Partial<Record<LockedField, string | number>>,
  locked: LockedField[],
): LockedField[] {
  return locked.filter((f) => next[f] !== undefined && next[f] !== current[f]);
}

/** Texto que se muestra cuando hay campos bloqueados. Lo mismo que responde el servidor (409 LOCKED). */
export function lockExplanation(locked: LockedField[]): string {
  const names = locked.map((f) => LOCK_NAMES[f]);
  const list = names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} y ${names[names.length - 1]}`;
  return `Ya hay inscritos o pagos en esta publicación, así que no se puede cambiar ${list}. `
    + 'Sí puedes cambiar el título, la descripción, el lugar y la materia. Para cambiar el horario, el precio '
    + 'o el cupo, retírala y publícala de nuevo; los pagos se revisan con la administración.';
}
