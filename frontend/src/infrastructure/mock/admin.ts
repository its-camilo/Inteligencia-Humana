/** Interruptor de datos de ejemplo (solo administradores) en el adaptador en memoria. */
import type { AdminRepository } from '../../domain/ports.ts';
import type {
  AdminAccount, AdminAttendanceAppeal, AdminMetrics, AdminReview, AdminSubject, AppealStatus, Page, SubjectDraft,
  SubjectMetric, SyntheticDataStatus, TutorMetric, TutorReview,
} from '../../domain/types.ts';
import { checkSubjectName, deleteBlockReason } from '../../domain/adminCatalog.ts';
import { pageOf } from '../../domain/pagination.ts';
import { matchesSearch } from '../../domain/search.ts';
import type { MetricsFilters } from '../../domain/ports.ts';
import { DomainError } from '../../domain/rules.ts';
import type { MockContext } from './mockContext';
import type { StoredAttendance } from './seed.ts';
import { reportKey } from './sessions.ts';

/** Las operaciones de pagos a tutores están en payouts.ts y se suman en MockRepositories. */
type PayoutAdminKeys = 'payouts' | 'approvePayout' | 'rejectPayout' | 'markPayoutSent' | 'payoutEvidence';

export function createAdminMock(ctx: MockContext): Omit<AdminRepository, PayoutAdminKeys> {
  const { db, delay, seedAccountIds, save, nextId, now, stored, account } = ctx;
  /** Solo en memoria: el interruptor no sobrevive a recargar la página, y los datos de ejemplo siguen visibles. */
  let syntheticEnabled = true;

  const syntheticStatus = (): SyntheticDataStatus => ({
    enabled: syntheticEnabled,
    demoAccounts: syntheticEnabled ? seedAccountIds.size : 0,
    demoPosts: syntheticEnabled ? db.posts.filter((p) => seedAccountIds.has(p.authorId)).length : 0,
  });

  /**
   * Issue #93 (puntos 1 y 3): cancela las tutorías futuras de una cuenta que sale. Igual que el servidor, solo las
   * programadas que todavía no empezaron. Con `asTutorOnly`, solo donde enseña. Devuelve cuántas canceló.
   */
  const cancelFutureSessions = (accountId: string, asTutorOnly: boolean): number => {
    const t = Date.now();
    let cancelled = 0;
    for (const session of db.sessions) {
      if (session.status !== 'SCHEDULED') continue;
      const mine = session.participants.find((p) => p.accountId === accountId && (!asTutorOnly || p.role === 'TUTOR'));
      const post = db.posts.find((p) => p.id === session.postId);
      if (!mine || !post || Date.parse(post.startsAt) <= t) continue;
      session.status = 'CANCELLED';
      cancelled++;
    }
    return cancelled;
  };

  const appealRow = (r: StoredAttendance): AdminAttendanceAppeal => {
    const session = db.sessions.find((x) => x.id === r.sessionId)!;
    const post = db.posts.find((p) => p.id === session.postId)!;
    const subject = db.subjects.find((x) => x.id === post.subjectId)!;
    const appeal = r.appeal!;
    return {
      id: reportKey(r), status: appeal.status, text: appeal.text, createdAt: appeal.createdAt,
      sessionId: session.id, postTitle: post.title, subject: subject.name, startsAt: post.startsAt,
      reporterName: account(r.reporterId).fullName, attendeeName: account(r.attendeeId).fullName,
      markedAt: r.createdAt, resolvedAt: appeal.resolvedAt,
      resolvedBy: appeal.resolvedById ? account(appeal.resolvedById).fullName : null,
      resolutionNote: appeal.resolutionNote,
    };
  };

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

  const adminAccount = (a: ReturnType<typeof stored>): AdminAccount => ({
    id: a.id, fullName: a.fullName, email: a.institutionalEmail, faculty: a.faculty ?? '', program: a.program ?? '',
    role: a.activeRole, isActive: !a.deactivated, protected: a.isAdmin,
    tutorStatus: a.tutorProfile ? (a.tutorProfile.approvalStatus ?? 'APPROVED') : null, dateJoined: now(),
  });
  const adminSubject = (x: (typeof db.subjects)[number]): AdminSubject => ({
    id: x.id, categoryId: x.categoryId, categoryName: db.categories.find((c) => c.id === x.categoryId)?.name ?? '',
    name: x.name,
    posts: db.posts.filter((p) => p.subjectId === x.id).length,
    tutors: db.accounts.filter((a) => a.tutorProfile?.subjectIds.includes(x.id)).length,
  });
  /** Mismo criterio que el servidor: sin distinguir mayúsculas ni acentos, y el nombre no se repite. */
  const assertNewName = (name: string, exceptId?: string) => {
    const clash = db.subjects.find((x) => x.id !== exceptId && x.name.toLowerCase() === name.toLowerCase());
    if (clash) throw new DomainError('DUPLICATE', `Ya existe una materia llamada «${name}».`);
  };
  const subjectOrThrow = (id: string) => {
    const found = db.subjects.find((x) => x.id === id);
    if (!found) throw new DomainError('NOT_FOUND', 'Lo que buscas ya no existe.');
    return found;
  };

  return {
    async accounts(filters = {}): Promise<Page<AdminAccount>> {
      assertAdmin();
      const rows = db.accounts
        .filter((a) => matchesSearch(filters.q, a.fullName, a.institutionalEmail))
        .map(adminAccount);
      return delay(pageOf(rows, filters.page ?? 1, 20));
    },
    async setAccountActive(id, active) {
      assertAdmin();
      const me = db.currentAccountId;
      const target = stored(id);
      if (!active && id === me) throw new DomainError('SELF', 'No puedes desactivar tu propia cuenta.');
      if (!active && target.isAdmin) throw new DomainError('PROTECTED', 'No se puede desactivar una cuenta de administración.');
      target.deactivated = !active;
      // Issue #93, punto 1: al desactivar, sus tutorías futuras se cancelan (los pagos quedan por reembolsar).
      const cancelledSessions = active ? 0 : cancelFutureSessions(id, false);
      save();
      return delay({ ...adminAccount(target), cancelledSessions });
    },
    async subjects() {
      assertAdmin();
      return delay(db.subjects.map(adminSubject));
    },
    async createSubject(draft: SubjectDraft) {
      assertAdmin();
      const problem = checkSubjectName(draft.name);
      if (problem) throw new DomainError('INVALID', problem);
      assertNewName(draft.name.trim());
      const subject = { id: nextId('sub'), categoryId: draft.categoryId, name: draft.name.trim() };
      db.subjects.push(subject);
      save();
      return delay(adminSubject(subject));
    },
    async updateSubject(id, draft: SubjectDraft) {
      assertAdmin();
      const problem = checkSubjectName(draft.name);
      if (problem) throw new DomainError('INVALID', problem);
      const subject = subjectOrThrow(id);
      assertNewName(draft.name.trim(), id);
      subject.name = draft.name.trim();
      subject.categoryId = draft.categoryId;
      save();
      return delay(adminSubject(subject));
    },
    async deleteSubject(id) {
      assertAdmin();
      const subject = subjectOrThrow(id);
      const reason = deleteBlockReason(adminSubject(subject));
      if (reason) throw new DomainError('IN_USE', reason);
      db.subjects.splice(db.subjects.indexOf(subject), 1);
      save();
      return delay(undefined);
    },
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
      // Issue #93, punto 3: un tutor rechazado pierde sus tutorías futuras como tutor.
      const cancelledSessions = approve ? 0 : cancelFutureSessions(id, true);
      ctx.save();
      return delay({ ...review(id), cancelledSessions });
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
    async attendanceAppeals(status: AppealStatus = 'PENDING') {
      assertAdmin();
      const rows = db.attendance?.filter((r) => r.appeal?.status === status) ?? [];
      return delay(rows.map(appealRow).sort((a, b) => a.createdAt.localeCompare(b.createdAt)));
    },
    async resolveAttendanceAppeal(id, { uphold, note }) {
      assertAdmin();
      const record = db.attendance?.find((r) => reportKey(r) === id);
      if (!record?.appeal) throw new DomainError('NOT_FOUND', 'Esta apelación ya no existe.');
      if (record.appeal.status !== 'PENDING') throw new DomainError('STATE', 'Esta apelación ya se resolvió.');
      const reason = note.trim();
      if (reason.length < 5) throw new DomainError('REASON_REQUIRED', 'Escribe el motivo de la decisión (mínimo 5 caracteres).');
      record.appeal = {
        ...record.appeal, status: uphold ? 'UPHELD' : 'REVOKED', resolvedAt: now(),
        resolvedById: db.currentAccountId, resolutionNote: reason,
      };
      save();
      return delay(appealRow(record));
    },
    async refunds() {
      assertAdmin();
      return delay([]);
    },
    async markRefunded() {
      assertAdmin();
      throw new DomainError('DEMO', 'Esta función necesita el servidor real: en la demo no hay cobros que devolver.');
    },
  };
}
