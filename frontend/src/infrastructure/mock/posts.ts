/** Cartelera, postulaciones y solicitudes directas en el adaptador en memoria. */
import type { PostRepository } from '@/domain/ports';
import type { ID, Post, PostResponse, PostResponseView, ResponseResult } from '@/domain/types';
import {
  DomainError, canRespond, isOnBoard, toDate, validateDirectRequest, validatePostDraft,
  type PostDraft,
} from '../../domain/rules.ts';
import { matchesSearch } from '../../domain/search.ts';
import type { MockContext } from './mockContext';
import { confirmSeat, hasFreeSeat, scheduleBusy } from './reservations.ts';

export function createPostsMock(ctx: MockContext): PostRepository {
  const { db, save, delay, nextId, now, account, stored, toReputed, viewPost, getPost } = ctx;

  const refreshExpired = () => {
    const t = Date.now();
    db.posts.forEach((p) => {
      if (p.status === 'OPEN' && new Date(p.startsAt).getTime() < t) p.status = 'EXPIRED';
    });
  };

  /** BR-10: ninguno de los dos puede tener otra tutoría agendada en esa franja. */
  const assertFree = (accountId: ID, slot: Post, whoLabel: string) => {
    if (scheduleBusy(ctx, accountId, slot)) {
      throw new DomainError('SCHEDULE_CONFLICT', `${whoLabel} ya tiene una tutoría programada que se cruza con este horario.`);
    }
  };

  const result = (r: PostResponse, p: Post): ResponseResult => ({
    id: r.id, postId: r.postId, status: r.status, price: p.price,
  });

  return {
    async list(filters = {}) {
      refreshExpired();
      const rows = db.posts
        .filter((p) => (filters.authorId
          ? p.authorId === filters.authorId && p.status !== 'CANCELLED'
          : p.status === 'OPEN' && !p.targetTutorId
            && isOnBoard(p, ctx.stored(p.authorId).tutorProfile?.approvalStatus)))
        .map(viewPost)
        .filter((p) =>
          (!filters.type || p.type === filters.type) &&
          (!filters.categoryId || p.category.id === filters.categoryId) &&
          (!filters.subjectId || p.subjectId === filters.subjectId) &&
          (!filters.modality || p.modality === filters.modality) &&
          matchesSearch(filters.text, p.title, p.description, p.subject.name, p.category.name, p.author.fullName))
        .sort((a, b) => a.startsAt.localeCompare(b.startsAt));
      return delay(rows);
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
      const base = { id: nextId('r'), postId, responderId: tutorId, message: '', createdAt: now(), respondedAt: now() };
      if (!accept) {
        db.responses.push({ ...base, status: 'REJECTED' });
        p.status = 'DECLINED'; save();
        return delay(undefined);
      }
      assertFree(tutorId, p, 'Tú');
      assertFree(p.authorId, p, account(p.authorId).fullName.split(' ')[0]!);
      // Con precio, la respuesta del tutor queda PENDING: la tutoría se agenda cuando el aprendiz pague.
      const r: PostResponse = { ...base, status: 'PENDING' };
      db.responses.push(r);
      if (p.price <= 0) confirmSeat(ctx, r);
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
      if (p.type === 'OFFER') {
        if (!hasFreeSeat(ctx, p)) throw new DomainError('FULL', 'No quedan cupos en esta clase.');
        // Oferta con precio: no se toma el cupo sin pagar (409 PAYMENT_REQUIRED). Se paga con checkoutOffer.
        if (p.price > 0) throw new DomainError('PAYMENT_REQUIRED', 'Esta clase tiene precio: toma el cupo pagando.');
        const r: PostResponse = { id: nextId('r'), postId, responderId: actorId, message: message.trim(), createdAt: now(), status: 'PENDING' };
        db.responses.push(r);
        confirmSeat(ctx, r);
        save();
        return delay(result(r, p));
      }
      const r: PostResponse = { id: nextId('r'), postId, responderId: actorId, message: message.trim(), createdAt: now(), status: 'PENDING' };
      db.responses.push(r);
      save();
      return delay(result(r, p));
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
      // BR-10: ninguno de los dos puede tener otra tutoría en la franja.
      assertFree(actorId, p, 'Tú');
      assertFree(r.responderId, p, account(r.responderId).fullName.split(' ')[0]!);
      // Con precio, elegir se hace pagando (409 PAYMENT_REQUIRED): se confirma solo al aprobarse el pago.
      if (p.price > 0) throw new DomainError('PAYMENT_REQUIRED', 'Esta solicitud tiene precio: elige pagando.');
      confirmSeat(ctx, r);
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
