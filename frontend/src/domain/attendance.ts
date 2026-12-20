/**
 * HU-21 (confirmación de asistencia) y RF-34 (bloqueo por inasistencias repetidas).
 * Mismas reglas y valores que backend/tutoring/attendance.py:
 * - Cada parte responde por la otra, una sola vez, desde el inicio hasta 48 h después del fin.
 * - Si nadie responde no pasa nada.
 * - Una inasistencia cuenta si alguien dijo "no asistió" y nadie en esa tutoría dijo "sí asistió" de esa persona.
 * - Con 3 inasistencias en 30 días no se pueden agendar tutorías nuevas hasta que la más antigua cumpla 30 días.
 */
import type { AppealStatus, AttendanceStanding, ID, ISODateTime } from './types.ts';

export const ATTENDANCE_WINDOW_HOURS = 48;
export const ABSENCE_LIMIT = 3;
export const ABSENCE_PERIOD_DAYS = 30;
/** Apelar una marca «no asistió»: una vez, dentro de estos días desde que se registró (issue #93, punto 2). */
export const APPEAL_WINDOW_DAYS = 7;
export const APPEAL_MIN_CHARS = 10;
export const APPEAL_MAX_CHARS = 300;

const HOUR = 3_600_000;
const DAY = 24 * HOUR;

export function attendanceClosesAt(endsAt: ISODateTime): ISODateTime {
  return new Date(Date.parse(endsAt) + ATTENDANCE_WINDOW_HOURS * HOUR).toISOString();
}

export type AttendanceWindow = 'before' | 'open' | 'closed';

/** Si ya se puede responder por la asistencia. `closesAt` viene del servidor; si falta, se calcula igual que allá. */
export function attendanceWindow(post: { startsAt: ISODateTime; endsAt: ISODateTime }, closesAt: ISODateTime | undefined,
  now: Date): AttendanceWindow {
  const t = now.getTime();
  if (t < Date.parse(post.startsAt)) return 'before';
  return t > Date.parse(closesAt ?? attendanceClosesAt(post.endsAt)) ? 'closed' : 'open';
}

/** Un "asistió / no asistió" guardado, con la hora de inicio de su tutoría. */
export interface AttendanceRecord {
  sessionId: ID;
  attendeeId: ID;
  attended: boolean;
  sessionStartsAt: ISODateTime;
  /** Cuándo se registró la marca (para la ventana de apelación). */
  markedAt?: ISODateTime;
  /** Apelación de esta marca, si la hay. */
  appealStatus?: AppealStatus | null;
}

/** Una marca apelada que todavía está en revisión o que el administrador retiró no cuenta como ausencia. */
export function countsAsAbsence(r: Pick<AttendanceRecord, 'appealStatus'>): boolean {
  return r.appealStatus !== 'PENDING' && r.appealStatus !== 'REVOKED';
}

/** Inicio de cada tutoría desde `since` en la que la persona cuenta como ausente, de la más reciente a la más antigua. */
export function absenceStarts(records: AttendanceRecord[], accountId: ID, since: Date): ISODateTime[] {
  const aboutThem = records.filter((r) => r.attendeeId === accountId && Date.parse(r.sessionStartsAt) >= since.getTime());
  const seen = new Set(aboutThem.filter((r) => r.attended).map((r) => r.sessionId));
  const absent = new Map<ID, ISODateTime>();
  for (const r of aboutThem) {
    if (!r.attended && !seen.has(r.sessionId) && countsAsAbsence(r)) absent.set(r.sessionId, r.sessionStartsAt);
  }
  return [...absent.values()].sort((a, b) => Date.parse(b) - Date.parse(a));
}

/** Hasta cuándo se puede apelar una marca registrada en `markedAt`: 7 días después. */
export function appealClosesAt(markedAt: ISODateTime): ISODateTime {
  return new Date(Date.parse(markedAt) + APPEAL_WINDOW_DAYS * DAY).toISOString();
}

/** Puede apelar: la marca es suya, dice «no asistió», no la apeló antes y sigue dentro de los 7 días. */
export function canAppeal(r: { attended: boolean; appealStatus?: AppealStatus | null; markedAt: ISODateTime }, now: Date): boolean {
  return !r.attended && !r.appealStatus && now.getTime() <= Date.parse(appealClosesAt(r.markedAt));
}

/** Texto de la apelación: entre 10 y 300 caracteres, sin contar espacios de los extremos. Devuelve el error o null. */
export function appealTextError(text: string): string | null {
  const n = text.trim().length;
  if (n < APPEAL_MIN_CHARS || n > APPEAL_MAX_CHARS) {
    return `Explica en ${APPEAL_MIN_CHARS} a ${APPEAL_MAX_CHARS} caracteres por qué la marca no es correcta.`;
  }
  return null;
}

export function standingFrom(records: AttendanceRecord[], accountId: ID, now: Date): AttendanceStanding {
  const starts = absenceStarts(records, accountId, new Date(now.getTime() - ABSENCE_PERIOD_DAYS * DAY));
  const third = starts[ABSENCE_LIMIT - 1];
  return {
    absences: starts.length,
    limit: ABSENCE_LIMIT,
    periodDays: ABSENCE_PERIOD_DAYS,
    // El bloqueo termina cuando la más antigua de esas inasistencias sale del periodo.
    blockedUntil: third ? new Date(Date.parse(third) + ABSENCE_PERIOD_DAYS * DAY).toISOString() : null,
  };
}

/** Aviso para la persona: bloqueada, a una inasistencia del bloqueo, o nada. */
export function standingNotice(s: AttendanceStanding, formatWhen: (iso: ISODateTime) => string):
  { tone: 'error' | 'info'; text: string } | null {
  if (s.blockedUntil) {
    return {
      tone: 'error',
      text: `Tienes ${s.absences} inasistencias en los últimos ${s.periodDays} días. Podrás agendar tutorías nuevas desde el ${formatWhen(s.blockedUntil)}. Las que ya tienes agendadas siguen igual.`,
    };
  }
  if (s.absences === s.limit - 1) {
    return {
      tone: 'info',
      text: `Llevas ${s.absences} ${s.absences === 1 ? 'inasistencia' : 'inasistencias'} en los últimos ${s.periodDays} días. Con ${s.limit} no podrás agendar tutorías nuevas por un tiempo.`,
    };
  }
  return null;
}
