/** Reseñas y avisos del adaptador en memoria: mismas reglas que backend/reviews y backend/notifications. */
import type { NotificationsRepository, ReviewsRepository } from '@/domain/ports';
import type { AppNotification } from '@/domain/types';
import { DomainError } from '@/domain/rules';
import type { MockContext } from './mockContext';

const shortName = (full: string) => {
  const [first, second] = full.split(/\s+/).filter(Boolean);
  return !first ? 'Estudiante' : second ? `${first} ${second[0]}.` : first;
};

export function createReviewsMock(ctx: MockContext): ReviewsRepository {
  const { db, delay, save, nextId, now, reviews } = ctx;
  return {
    async forTutor(tutorId) {
      const rows = reviews().filter((r) => r.tutorId === tutorId && r.status === 'VISIBLE')
        .sort((a, b) => b.createdAt.localeCompare(a.createdAt)).slice(0, 50);
      const { ratingAvg, ratingCount } = ctx.toReputed(ctx.stored(tutorId));
      return delay({
        average: ratingAvg, count: ratingCount,
        results: rows.map((r) => ({
          id: r.id, sessionId: r.sessionId, rating: r.rating, comment: r.comment,
          reviewerName: shortName(ctx.stored(r.reviewerId).fullName), createdAt: r.createdAt,
        })),
      });
    },
    async create(sessionId, rating, comment) {
      const me = db.currentAccountId;
      const session = db.sessions.find((x) => x.id === sessionId);
      const mine = session?.participants.find((p) => p.accountId === me);
      if (!session || !mine) throw new DomainError('FORBIDDEN', 'No participas en esta tutoría.');
      if (mine.role !== 'LEARNER') throw new DomainError('NOT_LEARNER', 'Solo quien recibió la tutoría puede reseñar al tutor.');
      if (session.status !== 'COMPLETED') throw new DomainError('NOT_COMPLETED', 'Podrás calificar cuando la tutoría se haya realizado.');
      // HU-21: igual que el servidor, quien quedó registrado como ausente no califica esa tutoría.
      const aboutMe = ctx.attendance().filter((r) => r.sessionId === sessionId && r.attendeeId === me);
      if (aboutMe.some((r) => !r.attended) && !aboutMe.some((r) => r.attended)) {
        throw new DomainError('ABSENT', 'Quedó registrado que no asististe a esta tutoría, así que no puedes calificarla.');
      }
      if (!Number.isInteger(rating) || rating < 1 || rating > 5) {
        throw new DomainError('INVALID_RATING', 'La calificación debe ser un número entero de 1 a 5.');
      }
      if (reviews().some((r) => r.sessionId === sessionId && r.reviewerId === me)) {
        throw new DomainError('ALREADY_REVIEWED', 'Ya calificaste esta tutoría.');
      }
      const text = comment.trim();
      if (text.length > 500) throw new DomainError('COMMENT_TOO_LONG', 'El comentario puede tener hasta 500 caracteres.');
      const tutor = session.participants.find((p) => p.role === 'TUTOR')!;
      const row = {
        id: nextId('r'), sessionId, reviewerId: me!, tutorId: tutor.accountId, rating, comment: text,
        status: 'VISIBLE' as const, moderationReason: '', createdAt: now(),
      };
      reviews().push(row);
      save();
      return delay({ id: row.id, rating, comment: text, status: row.status, createdAt: row.createdAt });
    },
  };
}

/**
 * Sin servidor no hay eventos: los avisos de la demo son los recordatorios de las tutorías
 * programadas que empiezan en las próximas 24 horas. "Leído" vive en memoria.
 */
export function createNotificationsMock(ctx: MockContext): NotificationsRepository {
  const { db, delay } = ctx;
  const read = new Set<string>();
  const build = (): AppNotification[] => {
    const me = db.currentAccountId;
    const now = Date.now();
    return db.sessions
      .filter((s) => s.status === 'SCHEDULED' && s.participants.some((p) => p.accountId === me))
      .flatMap((s) => {
        const post = ctx.getPost(s.postId);
        const left = new Date(post.startsAt).getTime() - now;
        if (left <= 0 || left > 24 * 3600_000) return [];
        const soon = left <= 3600_000;
        const id = `${soon ? 'rem1' : 'rem24'}-${s.id}`;
        return [{
          id, kind: soon ? 'REMINDER_1H' : 'REMINDER_24H', link: '/mis-tutorias', read: read.has(id), createdAt: new Date(now).toISOString(),
          title: soon ? 'Tu tutoría empieza en menos de una hora' : 'Tu tutoría es mañana', body: post.title,
        } satisfies AppNotification];
      });
  };
  return {
    async list() {
      const results = build();
      return delay({ unreadCount: results.filter((n) => !n.read).length, results });
    },
    async unreadCount() { return delay(build().filter((n) => !n.read).length); },
    async markRead(id) { read.add(id); return delay(undefined); },
    async markAllRead() { build().forEach((n) => read.add(n.id)); return delay(undefined); },
  };
}
