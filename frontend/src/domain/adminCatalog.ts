/**
 * Reglas del panel de administración para cuentas y materias (HU-18 y HU-19). El servidor siempre decide;
 * esto evita viajes inútiles y explica por qué un botón no sirve.
 */
import type { AdminSubject } from './types';

export const SUBJECT_NAME_MAX = 80;

/** Primer problema del nombre de una materia, o null si está bien. Mismo límite que el backend (80 caracteres). */
export function checkSubjectName(name: string): string | null {
  const text = name.trim();
  if (text.length === 0) return 'Escribe el nombre de la materia.';
  if (text.length > SUBJECT_NAME_MAX) return `El nombre puede tener hasta ${SUBJECT_NAME_MAX} caracteres.`;
  return null;
}

/** Una materia con publicaciones o tutores no se borra: se edita. Devuelve la explicación, o null si se puede borrar. */
export function deleteBlockReason(subject: Pick<AdminSubject, 'name' | 'posts' | 'tutors'>): string | null {
  if (subject.posts === 0 && subject.tutors === 0) return null;
  return `«${subject.name}» la usan ${subject.posts} publicaciones y ${subject.tutors} tutores. Si está mal escrita, edítala.`;
}
