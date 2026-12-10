/** Interruptor de datos de ejemplo (solo administradores) en el adaptador en memoria. */
import type { AdminRepository } from '@/domain/ports';
import type { AdminMetrics, AdminReview, SubjectMetric, SyntheticDataStatus, TutorReview } from '@/domain/types';
import { DomainError } from '@/domain/rules';
import type { MockContext } from './mockContext';

/** Las operaciones de pagos a tutores están en payouts.ts y se suman en MockRepositories. */
type PayoutAdminKeys = 'payouts' | 'approvePayout' | 'rejectPayout' | 'markPayoutSent' | 'payoutEvidence';

export function createAdminMock(ctx: MockContext): Omit<AdminRepository, PayoutAdminKeys> {
  const { db, delay, seedAccountIds } = ctx;
  /** Solo en memoria: el interruptor no sobrevive a recargar la página, y los datos de ejemplo siguen visibles. */
  let syntheticEnabled = true;

  const syntheticStatus = (): SyntheticDataStatus => ({
    enabled: syntheticEnabled,
    demoAccounts: syntheticEnabled ? seedAccountIds.size : 0,
    demoPosts: syntheticEnabled ? db.posts.filter((p) => seedAccountIds.has(p.authorId)).length : 0,
  });

  const assertAdmin = () => {
    const me = db.currentAccountId ? db.accounts.find((a) => a.id === db.currentAccountId) : undefined;
    if (!me?.isAdmin) throw new DomainError('FORBIDDEN', 'Solo administradores pueden cambiar los datos de prueba.');
  };

  const review = (id: string): TutorReview => {
    const a = ctx.stored(id);
    const tp = a.tutorProfile!;
    return {
      id: a.id, fullName: a.fullName, institutionalEmail: a.institutionalEmail, faculty: a.faculty, program: a.program,
      bio: tp.bio, subjects: tp.subjectIds.map((sid) => db.subjects.find((x) => x.id === sid)?.name ?? sid),
      approvalStatus: tp.approvalStatus ?? 'APPROVED', reviewNote: tp.reviewNote ?? '', reviewedAt: null, reviewedBy: null,
    };
  };
  const adminReview = (r: ReturnType<typeof ctx.reviews>[number]): AdminReview => ({
    id: r.id, sessionId: r.sessionId, postTitle: ctx.getPost(ctx.db.sessions.find((x) => x.id === r.sessionId)!.postId).title,
    reviewer: ctx.stored(r.reviewerId).fullName, tutor: ctx.stored(r.tutorId).fullName, tutorId: r.tutorId,
    rating: r.rating, comment: r.comment, status: r.status, moderationReason: r.moderationReason,
    moderatedBy: null, moderatedAt: null, createdAt: r.createdAt,
  });
  const active = () => db.accounts.filter((a) => a.tutorProfile?.active);

  return {
    async tutors(status) {
      assertAdmin();
      return delay(active().filter((a) => (a.tutorProfile!.approvalStatus ?? 'APPROVED') === status).map((a) => review(a.id)));
    },
    async reviewTutor(id, { approve, reason }) {
      assertAdmin();
      const text = reason.trim();
      if (!approve && text.length < 5) {
        throw new DomainError('REASON_REQUIRED', 'Escribe el motivo del rechazo (mínimo 5 caracteres). El tutor lo verá.');
      }
      const tp = ctx.stored(id).tutorProfile!;
      tp.approvalStatus = approve ? 'APPROVED' : 'REJECTED';
      tp.reviewNote = text;
      ctx.save();
      return delay(review(id));
    },
    async audit() {
      assertAdmin();
      return delay({ count: 0, page: 1, pageSize: 50, results: [] });
    },
    async metrics() {
      assertAdmin();
      const tps = active().map((a) => a.tutorProfile!.approvalStatus ?? 'APPROVED');
      const count = (s: string) => db.sessions.filter((x) => x.status === s).length;
      const bySubject: SubjectMetric[] = db.subjects.map((sub) => {
        const rows = db.sessions.filter((x) => ctx.getPost(x.postId).subjectId === sub.id);
        const cancelled = rows.filter((x) => x.status === 'CANCELLED').length;
        return {
          subjectId: sub.id, subject: sub.name, category: db.categories.find((c) => c.id === sub.categoryId)?.name ?? '',
          total: rows.length, completed: rows.filter((x) => x.status === 'COMPLETED').length, cancelled,
          cancellationRate: rows.length ? cancelled / rows.length : 0,
        };
      }).filter((x) => x.total > 0).sort((a, b) => b.total - a.total);
      const total = db.sessions.length;
      const result: AdminMetrics = {
        users: {
          total: db.accounts.length, newInPeriod: null, tutorsApproved: tps.filter((x) => x === 'APPROVED').length,
          tutorsPending: tps.filter((x) => x === 'PENDING').length, tutorsRejected: tps.filter((x) => x === 'REJECTED').length,
        },
        sessions: {
          total, scheduled: count('SCHEDULED'), completed: count('COMPLETED'), cancelled: count('CANCELLED'),
          cancellationRate: total ? count('CANCELLED') / total : 0, bySubject,
        },
        cancellations: {
          sessionsCancelled: count('CANCELLED'), rate: total ? count('CANCELLED') / total : 0,
          postsWithdrawn: db.posts.filter((p) => p.status === 'CANCELLED').length, bySubject: bySubject.filter((x) => x.cancelled),
        },
      };
      return delay(result);
    },
    async reviews(status) {
      assertAdmin();
      return delay(ctx.reviews().filter((r) => !status || r.status === status)
        .sort((a, b) => b.createdAt.localeCompare(a.createdAt)).map(adminReview));
    },
    async moderateReview(id, { hide, reason }) {
      assertAdmin();
      const row = ctx.reviews().find((r) => r.id === id);
      if (!row) throw new DomainError('NOT_FOUND', 'Lo que buscas ya no existe.');
      const text = (reason ?? '').trim();
      if (hide && text.length < 5) throw new DomainError('REASON_REQUIRED', 'Escribe el motivo para ocultarla (mínimo 5 caracteres).');
      row.status = hide ? 'HIDDEN' : 'VISIBLE';
      row.moderationReason = hide ? text : '';
      ctx.save();
      return delay(adminReview(row));
    },
    async syntheticData() {
      assertAdmin();
      return delay(syntheticStatus());
    },
    async setSyntheticDataEnabled(enabled) {
      assertAdmin();
      syntheticEnabled = enabled;
      return delay(syntheticStatus());
    },
    async refunds() {
      assertAdmin();
      return delay([]);
    },
    async retryRefund() {
      assertAdmin();
      throw new DomainError('DEMO', 'Esta función necesita el servidor real: en la demo no hay cobros que devolver.');
    },
    async markRefunded() {
      assertAdmin();
      throw new DomainError('DEMO', 'Esta función necesita el servidor real: en la demo no hay cobros que devolver.');
    },
  };
}
