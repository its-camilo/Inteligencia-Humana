/**
 * Estado del adaptador en memoria: la base guardada en localStorage y las consultas que
 * comparten los puertos (cuentas con reputación, publicaciones con sus conteos).
 */
import type { Account, ID, Post, PostView, PublicAccount, TutorReputation } from '@/domain/types';
import { DomainError } from '@/domain/rules';
import { buildSeed, type MockDb, type StoredAccount, type StoredReview } from './seed';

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
  /** Promedio y cantidad de reseñas visibles; sin reseñas el promedio es null, nunca 0 (igual que el backend). */
  const ratingOf = (id: ID): { ratingAvg: number | null; ratingCount: number } => {
    const rows = reviews().filter((r) => r.tutorId === id && r.status === 'VISIBLE');
    const avg = rows.length ? rows.reduce((sum, r) => sum + r.rating, 0) / rows.length : null;
    return { ratingAvg: avg === null ? null : Math.round(avg * 10) / 10, ratingCount: rows.length };
  };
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
    db, seedAccountIds, save, delay, nextId, now, reviews, stored, account, withReputation, toPublic, toReputed,
    viewPost, getPost,
  };
}
