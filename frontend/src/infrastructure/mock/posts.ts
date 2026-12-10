/** Cartelera, postulaciones y solicitudes directas en el adaptador en memoria. */
import type { PostRepository } from '@/domain/ports';
import type { ID, Post, PostResponse, PostResponseView, ReservationResult } from '@/domain/types';
import {
  DomainError, canRespond, overlaps, toDate, validateDirectRequest, validatePostDraft,
  type PostDraft,
} from '@/domain/rules';
import { matchesSearch } from '@/domain/search';
import type { MockContext } from './mockContext';
import { activateReservation, expireReservations, hold, reservedBusy, seatsTaken } from './reservations';

export function createPostsMock(ctx: MockContext): PostRepository {
  const { db, save, delay, nextId, now, account, stored, toReputed, viewPost, getPost } = ctx;

  const refreshExpired = () => {
    const t = Date.now();
    db.posts.forEach((p) => {
      if (p.status === 'OPEN' && new Date(p.startsAt).getTime() < t) p.status = 'EXPIRED';
    });
    expireReservations(ctx);
  };

  /** BR-10: ¿la persona ya tiene una tutoría programada (o un cupo apartado) en esa franja? */
  const assertFree = (accountId: ID, slot: Post, whoLabel: string) => {
    const busy = db.sessions.some((s) => {
      if (s.status !== 'SCHEDULED') return false;
      if (!s.participants.some((pp) => pp.accountId === accountId)) return false;
      const other = getPost(s.postId);
      return other.id !== slot.id && overlaps(other, slot);
    });
    if (busy || reservedBusy(ctx, accountId, slot)) {
      throw new DomainError('SCHEDULE_CONFLICT', `${whoLabel} ya tiene una tutoría programada que se cruza con este horario.`);
    }
  };

  const reservationResult = (r: PostResponse, p: Post): ReservationResult => ({
    id: r.id, postId: r.postId, status: r.status, paymentDueAt: r.paymentDueAt ?? null, price: p.price,
  });

  return {
    async list(filters = {}) {
      refreshExpired();
      const result = db.posts
        .filter((p) => (filters.authorId
          ? p.authorId === filters.authorId && p.status !== 'CANCELLED'
          : p.status === 'OPEN' && !p.targetTutorId))
        .map(viewPost)
        .filter((p) =>
          (!filters.type || p.type === filters.type) &&
          (!filters.categoryId || p.category.id === filters.categoryId) &&
          (!filters.subjectId || p.subjectId === filters.subjectId) &&
          (!filters.modality || p.modality === filters.modality) &&
          matchesSearch(filters.text, p.title, p.description, p.subject.name, p.category.name, p.author.fullName))
        .sort((a, b) => a.startsAt.localeCompare(b.startsAt));
      return delay(result);
    },
    async get(id) {
      refreshExpired();
      return delay(viewPost(getPost(id)));
    },
    async create(authorId, draft: PostDraft) {
      const author = account(authorId);
      const errors = validatePostDraft(draft);
      if (Object.keys(errors).length) throw new DomainError('INVALID', Object.values(errors)[0]!);
      if (draft.type === 'OFFER' && !author.tutorProfile?.active) {
        throw new DomainError('NOT_TUTOR', 'Activa tu perfil de tutor para publicar ofertas.');
      }
      const p: Post = {
        id: nextId('p'), authorId, type: draft.type, subjectId: draft.subjectId,
        title: draft.title.trim(), description: draft.description.trim(),
        modality: draft.modality, place: draft.modality === 'IN_PERSON' ? draft.place?.trim() : undefined,
        price: draft.price, capacity: draft.type === 'REQUEST' ? 1 : draft.capacity,
        startsAt: toDate(draft.date, draft.startTime).toISOString(),
        endsAt: toDate(draft.date, draft.endTime).toISOString(),
        status: 'OPEN', publishedAt: now(),
      };
      db.posts.push(p); save();
      return delay(viewPost(p));
    },
    async cancel(actorId, postId) {
      const p = getPost(postId);
      if (p.authorId !== actorId) throw new DomainError('FORBIDDEN', 'Solo quien publicó puede retirarla.');
      p.status = 'CANCELLED';
      db.sessions.filter((s) => s.postId === p.id).forEach((s) => { s.status = 'CANCELLED'; });
      save();
      return delay(undefined);
    },
    async requestTutor(authorId, tutorId, draft) {
      const tutor = account(tutorId);
      const tp = tutor.tutorProfile;
      if (!tp?.active) throw new DomainError('NOT_TUTOR', 'Esa persona no tiene un perfil de tutor activo.');
      if (tutorId === authorId) throw new DomainError('OWN_PROFILE', 'No puedes pedirte una tutoría a ti mismo.');
      if (!tp.subjectIds.includes(draft.subjectId)) throw new DomainError('SUBJECT', `${tutor.fullName} no enseña esa materia.`);
      const errors = validateDirectRequest(draft, tp.availability);
      if (Object.keys(errors).length) throw new DomainError('INVALID', Object.values(errors)[0]!);
      const p: Post = {
        id: nextId('p'), authorId, type: 'REQUEST', subjectId: draft.subjectId, targetTutorId: tutorId,
        title: draft.title.trim(), description: draft.description.trim(),
        modality: draft.modality, place: draft.modality === 'IN_PERSON' ? draft.place?.trim() : undefined,
        price: draft.price, capacity: 1,
        startsAt: toDate(draft.date, draft.startTime).toISOString(),
        endsAt: toDate(draft.date, draft.endTime).toISOString(),
        status: 'OPEN', publishedAt: now(),
      };
      assertFree(authorId, p, 'Tú');
      db.posts.push(p); save();
      return delay(viewPost(p));
    },
    async incoming(tutorId) {
      refreshExpired();
      return delay(db.posts.filter((p) => p.targetTutorId === tutorId && p.status === 'OPEN')
        .map(viewPost).sort((a, b) => a.startsAt.localeCompare(b.startsAt)));
    },
    async answer(tutorId, postId, accept) {
      const p = getPost(postId);
      if (p.targetTutorId !== tutorId) throw new DomainError('FORBIDDEN', 'Esta solicitud no es para ti.');
      if (p.status !== 'OPEN') throw new DomainError('STATE', 'Esta solicitud ya fue respondida o venció.');
      const r = { id: nextId('r'), postId, responderId: tutorId, message: '', createdAt: now(), respondedAt: now() };
      if (!accept) {
        db.responses.push({ ...r, status: 'REJECTED' });
        p.status = 'DECLINED'; save();
        return delay(undefined);
      }
      if (db.responses.some((x) => x.postId === p.id && x.status === 'AWAITING_PAYMENT' && new Date(x.paymentDueAt ?? 0).getTime() > Date.now())) {
        throw new DomainError('STATE', 'Esta solicitud ya tiene una tutoría esperando pago.');
      }
      assertFree(tutorId, p, 'Tú');
      assertFree(p.authorId, p, account(p.authorId).fullName.split(' ')[0]!);
      const accepted: PostResponse = { ...r, status: 'PENDING' };
      db.responses.push(accepted);
      if (p.price > 0) hold(ctx, accepted, p);
      else activateReservation(ctx, accepted);
      save();
      return delay(undefined);
    },
    async responses(actorId, postId) {
      const p = getPost(postId);
      const rs = db.responses.filter((r) =>
        r.postId === postId && r.status !== 'WITHDRAWN' && (p.authorId === actorId || r.responderId === actorId));
      return delay(rs.map<PostResponseView>((r) => ({ ...r, responder: toReputed(stored(r.responderId)) })));
    },
    async respond(actorId, postId, message) {
      const me = account(actorId);
      const p = getPost(postId);
      const check = canRespond(me, p);
      if (!check.ok) throw new DomainError('CANNOT_RESPOND', check.reason!);
      if (db.responses.some((r) => r.postId === postId && r.responderId === actorId
        && r.status !== 'WITHDRAWN' && r.status !== 'RELEASED')) {
        throw new DomainError('DUPLICATE', 'Ya respondiste a esta publicación.');
      }
      assertFree(actorId, p, 'Tú');
      const r: PostResponse = { id: nextId('r'), postId, responderId: actorId, message: message.trim(), createdAt: now(), status: 'PENDING' };
      if (p.type === 'OFFER') {
        if (seatsTaken(ctx, p) >= p.capacity) throw new DomainError('FULL', 'No quedan cupos: están tomados o reservados por quienes pagan.');
        db.responses.push(r);
        // Oferta con precio: el cupo se aparta hasta que pague. Sin precio: queda agendado al instante.
        if (p.price > 0) hold(ctx, r, p);
        else activateReservation(ctx, r);
        save();
        return delay(reservationResult(r, p));
      }
      db.responses.push(r);
      save();
      return delay(reservationResult(r, p));
    },
    async withdraw(actorId, responseId) {
      const r = db.responses.find((x) => x.id === responseId);
      if (!r || r.responderId !== actorId) throw new DomainError('FORBIDDEN', 'No puedes retirar esta postulación.');
      if (r.status !== 'PENDING') throw new DomainError('STATE', 'Solo puedes retirar postulaciones pendientes.');
      r.status = 'WITHDRAWN'; save();
      return delay(undefined);
    },
    async accept(actorId, responseId) {
      const r = db.responses.find((x) => x.id === responseId);
      if (!r) throw new DomainError('NOT_FOUND', 'Esa postulación ya no existe.');
      const p = getPost(r.postId);
      if (p.authorId !== actorId) throw new DomainError('FORBIDDEN', 'Solo quien publicó puede elegir.');
      if (p.status !== 'OPEN' || r.status !== 'PENDING') throw new DomainError('STATE', 'Esta postulación ya no se puede aceptar.');
      if (db.responses.some((x) => x.postId === p.id && x.status === 'AWAITING_PAYMENT' && new Date(x.paymentDueAt ?? 0).getTime() > Date.now())) {
        throw new DomainError('STATE', 'Ya elegiste a alguien y está pendiente de pago.');
      }
      // BR-10: ninguno de los dos puede tener otra tutoría en la franja.
      assertFree(actorId, p, 'Tú');
      assertFree(r.responderId, p, account(r.responderId).fullName.split(' ')[0]!);
      if (p.price > 0) {
        // Con precio, la tutoría queda reservada hasta que el aprendiz pague (las demás siguen pendientes).
        hold(ctx, r, p);
      } else {
        // BR-09: se acepta una y se rechazan las demás, todo junto.
        activateReservation(ctx, r);
      }
      save();
      return delay(undefined);
    },
    async myResponses(actorId) {
      const mine = db.responses.filter((r) =>
        r.responderId === actorId && r.status !== 'WITHDRAWN' && !getPost(r.postId).targetTutorId);
      return delay(mine.map((r) => ({
        ...r, responder: toReputed(stored(r.responderId)), post: viewPost(getPost(r.postId)),
      })));
    },
  };
}
