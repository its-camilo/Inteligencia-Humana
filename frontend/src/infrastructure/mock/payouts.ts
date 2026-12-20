/**
 * Pago manual a tutores en el adaptador en memoria. Imita backend/payments/payouts.py.
 *
 * Como no hay Wompi en la demo, se asume que todos los aprendices de la tutoría pagaron el precio.
 * Por eso el monto es precio × aprendices. Las opiniones son las reseñas del mock (reviews.ts): cuando
 * llegan todas, la solicitud pasa a revisión al leerla, igual que hace `send_payout_emails` en el servidor.
 */
import type { AdminRepository, PayoutsRepository, PayoutRequestInput } from '@/domain/ports';
import type { AdminPayout, LearnerPayoutView, PayoutRequestView, PayoutStatus, TutorPayoutView, TutoringSession } from '@/domain/types';
import { DomainError } from '@/domain/rules';
import { checkEvidenceFiles, checkRejectReason, checkSummary, checkTransfer, isPhoto, localIsoDay, tutorShare } from '@/domain/payouts';
import type { MockContext } from './mockContext';
import type { StoredPayout } from './seed';

const LABEL: Record<PayoutStatus, string> = {
  PENDING_OPINIONS: 'Esperando opiniones de los estudiantes',
  IN_REVIEW: 'En revisión del administrador',
  APPROVED: 'Aprobada, pendiente de envío',
  REJECTED: 'Rechazada',
  SENT: 'Pago enviado',
};

export function createPayoutsMock(ctx: MockContext): PayoutsRepository & Pick<AdminRepository,
  'payouts' | 'approvePayout' | 'rejectPayout' | 'markPayoutSent' | 'payoutEvidence'> {
  const { db, delay, save, nextId, now, reviews } = ctx;
  const all = (): StoredPayout[] => (db.payouts ??= []);
  const me = () => db.currentAccountId;

  const sessionOf = (id: string): TutoringSession => {
    const s = db.sessions.find((x) => x.id === id);
    if (!s) throw new DomainError('NOT_FOUND', 'No encontramos esa tutoría.');
    return s;
  };
  const learnersOf = (s: TutoringSession) => s.participants.filter((p) => p.role === 'LEARNER').map((p) => p.accountId);
  const priceOf = (s: TutoringSession) => ctx.getPost(s.postId).price;

  /** Igual que el servidor: pasa a revisión cuando ya están todas las opiniones de quienes pagaron. */
  const advance = (p: StoredPayout) => {
    if (p.status !== 'PENDING_OPINIONS') return;
    const done = new Set(reviews().filter((r) => r.sessionId === p.sessionId).map((r) => r.reviewerId));
    if (!p.expectedIds.every((id) => done.has(id))) return;
    p.status = 'IN_REVIEW';
    save();
  };

  const view = (p: StoredPayout): PayoutRequestView => {
    const done = new Set(reviews().filter((r) => r.sessionId === p.sessionId).map((r) => r.reviewerId));
    return {
      id: p.id, status: p.status, statusLabel: LABEL[p.status], amount: p.amount, tutorAmount: tutorShare(p.amount),
      currency: 'COP', summary: p.summary,
      expectedCount: p.expectedIds.length, receivedCount: p.expectedIds.filter((id) => done.has(id)).length,
      rejectionReason: p.rejectionReason, sentOn: p.sentOn, transferReference: p.transferReference,
      createdAt: p.createdAt, evidences: p.evidences,
    };
  };

  const requireAdmin = () => {
    const who = me() ? db.accounts.find((a) => a.id === me()) : undefined;
    if (!who?.isAdmin) throw new DomainError('FORBIDDEN', 'Solo administradores pueden revisar pagos.');
  };
  const requireStatus = (p: StoredPayout, ...allowed: PayoutStatus[]) => {
    if (!allowed.includes(p.status)) {
      throw new DomainError('STATE', `Esta solicitud está “${LABEL[p.status]}”; no se puede hacer esta acción.`);
    }
  };
  const stored = (id: string): StoredPayout => {
    const p = all().find((x) => x.id === id);
    if (!p) throw new DomainError('NOT_FOUND', 'No encontramos esa solicitud de pago.');
    return p;
  };
  const adminView = (p: StoredPayout): AdminPayout => {
    const session = sessionOf(p.sessionId);
    const tutor = ctx.stored(p.tutorId);
    const name = (id: string | null) => (id ? ctx.stored(id).fullName : null);
    return {
      ...view(p), sessionId: p.sessionId, postTitle: ctx.getPost(session.postId).title,
      tutorId: p.tutorId, tutorName: tutor.fullName, tutorEmail: tutor.institutionalEmail,
      reviewedBy: name(p.reviewedById), sentBy: name(p.sentById),
    };
  };
  const decide = (id: string, mutate: (p: StoredPayout) => void): AdminPayout => {
    requireAdmin();
    const p = stored(id);
    mutate(p);
    save();
    return adminView(p);
  };

  return {
    async tutorView(sessionId): Promise<TutorPayoutView> {
      const s = sessionOf(sessionId);
      if (!s.participants.some((x) => x.accountId === me() && x.role === 'TUTOR')) {
        throw new DomainError('FORBIDDEN', 'Solo el tutor de esta tutoría puede ver su pago.');
      }
      const p = all().find((x) => x.sessionId === sessionId);
      if (p) advance(p);
      const paying = learnersOf(s).length;
      const price = priceOf(s);
      return delay({
        sessionId, price, currency: 'COP', payingLearners: paying,
        canRequest: s.status === 'COMPLETED' && price > 0 && paying > 0 && !p,
        payout: p ? view(p) : null,
      });
    },

    async request(sessionId, input: PayoutRequestInput) {
      const s = sessionOf(sessionId);
      if (!s.participants.some((x) => x.accountId === me() && x.role === 'TUTOR')) {
        throw new DomainError('FORBIDDEN', 'Solo el tutor de esta tutoría puede pedir el pago.');
      }
      if (s.status !== 'COMPLETED') throw new DomainError('NOT_COMPLETED', 'Podrás pedir el pago cuando la tutoría se haya realizado.');
      if (priceOf(s) <= 0) throw new DomainError('FREE', 'Esta tutoría no tuvo costo, no hay pago que pedir.');
      if (all().some((x) => x.sessionId === sessionId)) {
        throw new DomainError('ALREADY_REQUESTED', 'Ya enviaste la solicitud de pago de esta tutoría.');
      }
      const problem = checkSummary(input.summary) ?? checkEvidenceFiles(input.files);
      if (problem) throw new DomainError('INVALID', problem);
      const expected = learnersOf(s);
      const row: StoredPayout = {
        id: nextId('pay'), sessionId, tutorId: me()!, summary: input.summary.trim(),
        amount: priceOf(s) * expected.length, status: 'PENDING_OPINIONS', expectedIds: expected,
        evidences: input.files.map((f) => ({
          id: nextId('ev'), kind: isPhoto(f) ? 'PHOTO' : 'DOCUMENT', originalName: f.name, sizeBytes: f.size, contentType: f.type,
        })),
        rejectionReason: '', reviewedById: null, reviewedAt: null, sentOn: null, transferReference: '', sentById: null,
        createdAt: now(),
      };
      all().push(row);
      advance(row);
      save();
      return delay({
        sessionId, price: priceOf(s), currency: 'COP', payingLearners: expected.length, canRequest: false, payout: view(row),
      });
    },

    async learnerView(sessionId): Promise<LearnerPayoutView> {
      const s = sessionOf(sessionId);
      const mine = s.participants.find((x) => x.accountId === me());
      if (!mine || mine.role !== 'LEARNER') throw new DomainError('NOT_LEARNER', 'Solo quien recibió la tutoría ve este estado.');
      const review = reviews().find((r) => r.sessionId === sessionId && r.reviewerId === me());
      return delay({
        sessionId, paid: true,
        opinion: { required: true, done: !!review, reviewId: review?.id ?? null, rating: review?.rating ?? null },
      });
    },

    async payouts(status) {
      requireAdmin();
      all().forEach(advance);
      return delay(all().filter((p) => !status || p.status === status).sort((a, b) => b.id.localeCompare(a.id, undefined, { numeric: true }))
        .slice(0, 100).map(adminView));
    },

    async approvePayout(id) {
      return delay(decide(id, (p) => {
        requireStatus(p, 'IN_REVIEW');
        const live = learnersOf(sessionOf(p.sessionId)).length * priceOf(sessionOf(p.sessionId));
        if (live !== p.amount) {
          throw new DomainError('AMOUNT_CHANGED', `El cobro cambió: al pedir el pago eran ${p.amount} COP y ahora son ${live} COP. Revísalo antes de aprobar.`);
        }
        p.status = 'APPROVED';
        p.reviewedById = me();
        p.reviewedAt = now();
      }));
    },

    async rejectPayout(id, reason) {
      const problem = checkRejectReason(reason);
      if (problem) throw new DomainError('REASON_REQUIRED', problem);
      return delay(decide(id, (p) => {
        requireStatus(p, 'IN_REVIEW');
        p.status = 'REJECTED';
        p.rejectionReason = reason.trim();
        p.reviewedById = me();
        p.reviewedAt = now();
      }));
    },

    async markPayoutSent(id, sentOn, reference) {
      const problem = checkTransfer(sentOn, reference, localIsoDay());
      if (problem) throw new DomainError('TRANSFER_INVALID', problem);
      return delay(decide(id, (p) => {
        requireStatus(p, 'APPROVED');
        p.status = 'SENT';
        p.sentOn = sentOn;
        p.transferReference = reference.trim();
        p.sentById = me();
      }));
    },

    async payoutEvidence(payoutId, evidenceId) {
      requireAdmin();
      const p = stored(payoutId);
      const ev = p.evidences.find((e) => e.id === evidenceId);
      if (!ev) throw new DomainError('NOT_FOUND', 'No encontramos esa evidencia.');
      // En la demo no hay archivos reales: se descarga un texto que dice qué archivo era.
      return delay(new Blob([`Evidencia de demostración: ${ev.originalName}`], { type: 'text/plain' }));
    },
  };
}
