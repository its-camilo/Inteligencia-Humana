/** Agenda, cancelación y asistencia (HU-21) de tutorías en el adaptador en memoria. */
import type { SessionRepository } from '../../domain/ports.ts';
import type { SessionView } from '../../domain/types.ts';
import { DomainError } from '../../domain/rules.ts';
import { appealClosesAt, appealTextError, attendanceClosesAt, attendanceWindow, canAppeal } from '../../domain/attendance.ts';
import type { MockContext } from './mockContext';

const firstName = (name: string) => name.split(/\s+/)[0] ?? name;
/** Identificador de la marca en la demo (el servidor usa el id del registro de asistencia). */
export const reportKey = (r: { sessionId: string; reporterId: string; attendeeId: string }) =>
  `${r.sessionId}|${r.reporterId}|${r.attendeeId}`;

export function createSessionsMock(ctx: MockContext): SessionRepository {
  const { db, save, delay, account, toPublic, viewPost, getPost, seedAccountIds, reviews, attendance } = ctx;

  return {
    async mine(accountId) {
      const views: SessionView[] = db.sessions
        .filter((s) => s.participants.some((p) => p.accountId === accountId))
        .map((s) => {
          const me = s.participants.find((p) => p.accountId === accountId)!;
          const records = attendance().filter((r) => r.sessionId === s.id);
          const counterparts = s.participants
            .filter((p) => p.accountId !== accountId && (me.role === 'LEARNER' ? p.role === 'TUTOR' : true))
            .map((p) => {
              const a = account(p.accountId);
              // Las cuentas de ejemplo tienen correos inventados que podrían ser de personas reales:
              // nunca se exponen, así Google Calendar no les manda invitaciones.
              // El teléfono solo en tutorías programadas, igual que el backend.
              const phone = s.status === 'SCHEDULED' ? { phone: a.phone ?? '' } : {};
              const attended = records.find((r) => r.reporterId === accountId && r.attendeeId === p.accountId)?.attended ?? null;
              return { ...toPublic(a), institutionalEmail: seedAccountIds.has(a.id) ? '' : a.institutionalEmail, ...phone, attended };
            });
          const mine = reviews().find((r) => r.sessionId === s.id && r.reviewerId === accountId);
          const myReview = mine ? { id: mine.id, rating: mine.rating, comment: mine.comment, status: mine.status, createdAt: mine.createdAt } : null;
          const aboutMe = records.filter((r) => r.attendeeId === accountId).map((r) => r.attended);
          const post = getPost(s.postId);
          const now = new Date();
          // Marcas «no asistió» que me pusieron, con su apelación (issue #93, punto 2).
          const myAbsenceAppeals = records
            .filter((r) => r.attendeeId === accountId && !r.attended)
            .map((r) => ({
              reportId: reportKey(r),
              appealStatus: r.appeal?.status ?? null,
              appealText: r.appeal?.text ?? '',
              canAppeal: canAppeal({ attended: false, appealStatus: r.appeal?.status ?? null, markedAt: r.createdAt }, now),
              appealClosesAt: appealClosesAt(r.createdAt),
            }));
          return {
            ...s, post: viewPost(post), counterparts, myRole: me.role, myReview,
            myAttendance: aboutMe.length ? aboutMe.some(Boolean) : null,
            attendanceClosesAt: attendanceClosesAt(post.endsAt),
            myAbsenceAppeals,
          };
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
    async reportAttendance(accountId, sessionId, attendeeId, attended) {
      // Mismas reglas que backend/tutoring/attendance.py.
      const s = db.sessions.find((x) => x.id === sessionId);
      const me = s?.participants.find((p) => p.accountId === accountId);
      if (!s || !me) throw new DomainError('FORBIDDEN', 'No participas en esta tutoría.');
      if (s.status === 'CANCELLED') throw new DomainError('STATE', 'Esta tutoría fue cancelada.');
      const other = s.participants.find((p) => p.accountId === attendeeId);
      if (!other || other.role === me.role) throw new DomainError('INVALID', 'Solo puedes responder por la otra parte de la tutoría.');
      const window = attendanceWindow(getPost(s.postId), undefined, new Date());
      if (window === 'before') throw new DomainError('TOO_EARLY', 'Podrás responder cuando empiece la tutoría.');
      if (window === 'closed') throw new DomainError('WINDOW_CLOSED', 'Ya pasó el plazo: se puede responder hasta 48 horas después de la tutoría.');
      if (attendance().some((r) => r.sessionId === sessionId && r.reporterId === accountId && r.attendeeId === attendeeId)) {
        throw new DomainError('DUPLICATE', `Ya respondiste si ${firstName(account(attendeeId).fullName)} asistió.`);
      }
      attendance().push({ sessionId, reporterId: accountId, attendeeId, attended, createdAt: ctx.now() });
      save();
      return delay(undefined);
    },
    async attendanceStanding(accountId) {
      return delay(ctx.standing(accountId));
    },
    async appealAbsence(accountId, reportId, text) {
      // Mismas reglas que backend/tutoring/attendance.py (appeal_absence).
      const record = attendance().find((r) => reportKey(r) === reportId);
      if (!record || record.attendeeId !== accountId) throw new DomainError('FORBIDDEN', 'Solo puedes apelar una marca que se hizo sobre ti.');
      if (record.attended) throw new DomainError('INVALID', 'Esa marca dice que sí asististe: no hay nada que apelar.');
      if (record.appeal) throw new DomainError('DUPLICATE', 'Ya apelaste esta marca. Solo se puede apelar una vez.');
      if (!canAppeal({ attended: false, markedAt: record.createdAt }, new Date())) {
        throw new DomainError('APPEAL_CLOSED', 'Ya pasaron 7 días desde que se registró la marca: ya no se puede apelar.');
      }
      const problem = appealTextError(text);
      if (problem) throw new DomainError('INVALID', problem);
      record.appeal = { status: 'PENDING', text: text.trim(), createdAt: ctx.now(), resolvedAt: null, resolvedById: null, resolutionNote: '' };
      save();
      return delay(undefined);
    },
  };
}
