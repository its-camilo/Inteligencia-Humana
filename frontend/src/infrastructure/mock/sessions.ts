/** Agenda y cancelación de tutorías en el adaptador en memoria. */
import type { SessionRepository } from '@/domain/ports';
import type { SessionView } from '@/domain/types';
import { DomainError } from '@/domain/rules';
import type { MockContext } from './mockContext';

export function createSessionsMock(ctx: MockContext): SessionRepository {
  const { db, save, delay, account, toPublic, viewPost, getPost, seedAccountIds, reviews } = ctx;

  return {
    async mine(accountId) {
      const views: SessionView[] = db.sessions
        .filter((s) => s.participants.some((p) => p.accountId === accountId))
        .map((s) => {
          const me = s.participants.find((p) => p.accountId === accountId)!;
          const counterparts = s.participants
            .filter((p) => p.accountId !== accountId && (me.role === 'LEARNER' ? p.role === 'TUTOR' : true))
            .map((p) => {
              const a = account(p.accountId);
              // Las cuentas de ejemplo tienen correos inventados que podrían ser de personas reales:
              // nunca se exponen, así Google Calendar no les manda invitaciones.
              // El teléfono solo en tutorías programadas, igual que el backend.
              const phone = s.status === 'SCHEDULED' ? { phone: a.phone ?? '' } : {};
              return { ...toPublic(a), institutionalEmail: seedAccountIds.has(a.id) ? '' : a.institutionalEmail, ...phone };
            });
          const mine = reviews().find((r) => r.sessionId === s.id && r.reviewerId === accountId);
          const myReview = mine ? { id: mine.id, rating: mine.rating, comment: mine.comment, status: mine.status, createdAt: mine.createdAt } : null;
          return { ...s, post: viewPost(getPost(s.postId)), counterparts, myRole: me.role, myReview };
        })
        .sort((a, b) => a.post.startsAt.localeCompare(b.post.startsAt));
      return delay(views);
    },
    async cancel(accountId, sessionId) {
      const s = db.sessions.find((x) => x.id === sessionId);
      if (!s || !s.participants.some((p) => p.accountId === accountId)) {
        throw new DomainError('FORBIDDEN', 'No participas en esta tutoría.');
      }
      s.status = 'CANCELLED'; save();
      return delay(undefined);
    },
  };
}
