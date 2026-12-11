/** Interruptor de datos de ejemplo (solo administradores) en el adaptador en memoria. */
import type { AdminRepository } from '@/domain/ports';
import type { AdminMetrics, AdminReview, DailyMetric, SubjectMetric, SyntheticDataStatus, TutorMetric, TutorReview } from '@/domain/types';
import type { MetricsFilters } from '@/domain/ports';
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
    async metrics(filters: MetricsFilters = {}) {
      assertAdmin();
      // Demo: sin cobros reales. Los ingresos son el precio de las tutorías no canceladas, con precio.
      const tps = active().map((a) => a.tutorProfile!.approvalStatus ?? 'APPROVED');
      const sessionTutor = (sid: string) => db.sessions.find((x) => x.id === sid)
        && db.posts.find((p) => p.id === db.sessions.find((x) => x.id === sid)!.postId)?.authorId;
      const rows = db.sessions.filter((x) => (!filters.subjectId || ctx.getPost(x.postId).subjectId === filters.subjectId)
        && (!filters.tutorId || sessionTutor(x.id) === filters.tutorId)
        && (!filters.status || x.status === filters.status));
      const count = (s: string) => rows.filter((x) => x.status === s).length;
      const bySubject: SubjectMetric[] = db.subjects.map((sub) => {
        const subRows = rows.filter((x) => ctx.getPost(x.postId).subjectId === sub.id);
        const cancelled = subRows.filter((x) => x.status === 'CANCELLED').length;
        return {
          subjectId: sub.id, subject: sub.name, category: db.categories.find((c) => c.id === sub.categoryId)?.name ?? '',
          total: subRows.length, completed: subRows.filter((x) => x.status === 'COMPLETED').length, cancelled,
          cancellationRate: subRows.length ? cancelled / subRows.length : 0,
        };
      }).filter((x) => x.total > 0).sort((a, b) => b.total - a.total);
      const tutorIds = [...new Set(db.sessions.map((x) => sessionTutor(x.id)).filter(Boolean) as string[])];
      const byTutor: TutorMetric[] = tutorIds.map((tid) => {
        const tRows = rows.filter((x) => sessionTutor(x.id) === tid);
        const cancelled = tRows.filter((x) => x.status === 'CANCELLED').length;
        return {
          tutorId: tid, tutor: ctx.stored(tid).fullName, total: tRows.length,
          completed: tRows.filter((x) => x.status === 'COMPLETED').length, cancelled,
          cancellationRate: tRows.length ? cancelled / tRows.length : 0,
        };
      }).filter((x) => x.total > 0).sort((a, b) => b.total - a.total);
      const days = new Map<string, DailyMetric>();
      for (const x of rows) {
        const day = ctx.getPost(x.postId).startsAt.slice(0, 10);
        const row = days.get(day) ?? { date: day, total: 0, scheduled: 0, completed: 0, cancelled: 0, collected: 0 };
        row.total += 1;
        if (x.status === 'SCHEDULED') row.scheduled += 1;
        if (x.status === 'COMPLETED') row.completed += 1;
        if (x.status === 'CANCELLED') row.cancelled += 1;
        const price = ctx.getPost(x.postId).price;
        if (x.status !== 'CANCELLED') row.collected += price;
        days.set(day, row);
      }
      const paying = rows.filter((x) => x.status !== 'CANCELLED' && ctx.getPost(x.postId).price > 0);
      const collected = paying.reduce((sum, x) => sum + ctx.getPost(x.postId).price, 0);
      const total = rows.length;
      const result: AdminMetrics = {
        users: {
          total: db.accounts.length, newInPeriod: null, tutorsApproved: tps.filter((x) => x === 'APPROVED').length,
          tutorsPending: tps.filter((x) => x === 'PENDING').length, tutorsRejected: tps.filter((x) => x === 'REJECTED').length,
        },
        sessions: {
          total, scheduled: count('SCHEDULED'), completed: count('COMPLETED'), cancelled: count('CANCELLED'),
          cancellationRate: total ? count('CANCELLED') / total : 0, bySubject, byTutor,
        },
        revenue: {
          collected, paidSeats: paying.length, averageTicket: paying.length ? Math.round(collected / paying.length) : 0,
          refunded: 0, refundPending: 0,
        },
        daily: [...days.values()].sort((a, b) => a.date.localeCompare(b.date)),
        cancellations: {
          sessionsCancelled: count('CANCELLED'), rate: total ? count('CANCELLED') / total : 0,
          postsWithdrawn: db.posts.filter((p) => p.status === 'CANCELLED').length, bySubject: bySubject.filter((x) => x.cancelled),
        },
        filters: { subjectId: filters.subjectId ?? null, tutorId: filters.tutorId ?? null, status: filters.status ?? null },
        options: {
          subjects: db.subjects.filter((sub) => db.sessions.some((x) => ctx.getPost(x.postId).subjectId === sub.id))
            .map((sub) => ({ id: sub.id, name: sub.name })),
          tutors: tutorIds.map((tid) => ({ id: tid, name: ctx.stored(tid).fullName })),
        },
      };
      return delay(result);
    },
    async timelinePosts() {
      assertAdmin();
      throw new DomainError('DEMO', 'La línea de tiempo necesita el servidor real: en la demo no hay pagos ni registros de auditoría.');
    },
    async timeline() {
      assertAdmin();
      throw new DomainError('DEMO', 'La línea de tiempo necesita el servidor real: en la demo no hay pagos ni registros de auditoría.');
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
