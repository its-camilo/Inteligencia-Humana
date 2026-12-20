/**
 * Estado del adaptador en memoria: la base guardada en localStorage y las consultas que
 * comparten los puertos (cuentas con reputación, publicaciones con sus conteos).
 */
import { summarizeRatings } from '../../domain/reputation.ts';
import { standingFrom, standingNotice, type AttendanceRecord } from '../../domain/attendance.ts';
import type { Account, AttendanceStanding, ID, Post, PostView, PublicAccount, TutorReputation } from '../../domain/types.ts';
import { DomainError } from '../../domain/rules.ts';
import { buildSeed, type MockDb, type StoredAccount, type StoredAttendance, type StoredReview } from './seed.ts';

const STORAGE_KEY = 'ih-mock-db-v1';
const LATENCY_MS = 220;

function load(): MockDb {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw) as MockDb;
  } catch { /* almacenamiento no disponible: seguimos en memoria */ }
  return buildSeed();
}

export interface MockContext {
  db: MockDb;
  /** Ids de las cuentas de ejemplo: sus correos son inventados y no se exponen. */
  seedAccountIds: ReadonlySet<ID>;
  save(): void;
  delay<T>(value: T): Promise<T>;
  nextId(prefix: string): string;
  now(): string;
  /** Reseñas guardadas (se crea la lista si la base venía de una versión anterior). */
  reviews(): StoredReview[];
  /** Registros de asistencia guardados (HU-21), igual que `reviews`. */
  attendance(): StoredAttendance[];
  /** RF-34: inasistencias recientes de la cuenta y si puede agendar tutorías nuevas. */
  standing(accountId: ID): AttendanceStanding;
  /** RF-34: lanza el mismo error que el servidor si la cuenta no puede agendar tutorías nuevas. */
  /** RF-34. `who` es el nombre de la otra parte: a ella no se le cuentan las inasistencias (igual que el backend). */
  assertCanSchedule(accountId: ID, who?: string): void;
  /** Cuenta guardada (para escribir). */
  stored(id: ID): StoredAccount;
  account(id: ID): Account;
  withReputation(a: StoredAccount): Account;
  toPublic(a: StoredAccount): PublicAccount;
  toReputed(a: StoredAccount): PublicAccount & TutorReputation;
  viewPost(p: Post): PostView;
  getPost(id: ID): Post;
}

export function createMockContext(): MockContext {
  const db = load();
  const seedAccountIds = new Set(buildSeed().accounts.map((a) => a.id));

  const save = () => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(db)); } catch { /* noop */ }
  };
  const delay = <T,>(value: T): Promise<T> =>
    new Promise((resolve) => setTimeout(() => resolve(structuredClone(value)), LATENCY_MS));
  const nextId = (prefix: string) => `${prefix}-${++db.seq}`;
  const now = () => new Date().toISOString();

  const stored = (id: ID): StoredAccount => {
    const a = db.accounts.find((x) => x.id === id);
    if (!a) throw new DomainError('NOT_FOUND', 'No encontramos esa cuenta.');
    return a;
  };
  /** Tutorías realizadas como tutor: sesiones realizadas en las que la persona es TUTOR (igual que el backend). */
  const completedAsTutor = (id: ID): number => db.sessions.filter((s) =>
    s.status === 'COMPLETED' && s.participants.some((p) => p.accountId === id && p.role === 'TUTOR')).length;
  const reviews = (): StoredReview[] => (db.reviews ??= []);
  const attendance = (): StoredAttendance[] => (db.attendance ??= []);
  const standing = (accountId: ID): AttendanceStanding => {
    const startsOf = new Map(db.sessions.map((s) => [s.id, db.posts.find((p) => p.id === s.postId)?.startsAt]));
    const records: AttendanceRecord[] = attendance().flatMap((r) => {
      const sessionStartsAt = startsOf.get(r.sessionId);
      return sessionStartsAt ? [{
        sessionId: r.sessionId, attendeeId: r.attendeeId, attended: r.attended, sessionStartsAt,
        markedAt: r.createdAt, appealStatus: r.appeal?.status ?? null,
      }] : [];
    });
    return standingFrom(records, accountId, new Date());
  };
  const assertCanSchedule = (accountId: ID, who?: string) => {
    const s = standing(accountId);
    if (s.blockedUntil && who) throw new DomainError('ABSENCE_BLOCK', `${who} no puede agendar tutorías nuevas por ahora. Elige a otra persona.`);
    const when = (iso: string) => new Date(iso).toLocaleString('es-CO', { day: 'numeric', month: 'long', hour: 'numeric', minute: '2-digit' });
    if (s.blockedUntil) throw new DomainError('ABSENCE_BLOCK', standingNotice(s, when)!.text);
  };
  /** Promedio y cantidad de reseñas visibles; sin reseñas el promedio es null, nunca 0 (igual que el backend). */
  const ratingOf = (id: ID): { ratingAvg: number | null; ratingCount: number } =>
    summarizeRatings(reviews().filter((r) => r.tutorId === id));
  const withReputation = (a: StoredAccount): Account => ({ ...a, completedTutorings: completedAsTutor(a.id), ...ratingOf(a.id) });
  const account = (id: ID): Account => withReputation(stored(id));
  const toPublic = (a: StoredAccount): PublicAccount => ({
    id: a.id, fullName: a.fullName, faculty: a.faculty, hasTutorProfile: !!a.tutorProfile?.active,
  });
  const toReputed = (a: StoredAccount): PublicAccount & TutorReputation => ({
    ...toPublic(a), completedTutorings: completedAsTutor(a.id), ...ratingOf(a.id),
  });

  const viewPost = (p: Post): PostView => {
    const subject = db.subjects.find((s) => s.id === p.subjectId)!;
    const category = db.categories.find((c) => c.id === subject.categoryId)!;
    const rs = db.responses.filter((r) => r.postId === p.id && r.status !== 'WITHDRAWN');
    return {
      ...p,
      author: toPublic(account(p.authorId)),
      subject,
      category,
      responseCount: rs.length,
      acceptedCount: rs.filter((r) => r.status === 'ACCEPTED').length,
    };
  };

  const getPost = (id: ID): Post => {
    const p = db.posts.find((x) => x.id === id);
    if (!p) throw new DomainError('NOT_FOUND', 'Esta publicación ya no existe.');
    return p;
  };

  return {
    db, seedAccountIds, save, delay, nextId, now, reviews, attendance, standing, assertCanSchedule, stored, account,
    withReputation, toPublic, toReputed, viewPost, getPost,
  };
}
