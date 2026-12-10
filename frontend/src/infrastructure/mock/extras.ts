/**
 * Chat, favoritos, lista de espera, nuevo horario, pagos y asistente en el adaptador en memoria.
 * Es la demo sin servidor: lo que depende del servidor (pagos, cambio de horario, entregar un cupo)
 * avisa con claridad que no está disponible en vez de simular un resultado.
 */
import type {
  AssistantRepository, ChatRepository, FavoritesRepository, PaymentsRepository, ReschedulesRepository,
  WaitlistRepository,
} from '@/domain/ports';
import type { ChatMessage, ID, PostResponse, TutorCard, WaitlistEntry } from '@/domain/types';
import { DomainError } from '@/domain/rules';
import { normalizeForSearch } from '@/domain/search';
import { activateReservation, expireReservations, findResponse, learnerOf } from './reservations';
import type { MockContext } from './mockContext';

const NEEDS_SERVER = 'Esta función solo está disponible con el servidor real, no en la demo.';

export function createChatMock(ctx: MockContext): ChatRepository {
  const { db, delay, nextId, now } = ctx;
  const messages: ChatMessage[] = [];
  const me = () => db.currentAccountId!;
  const assertParticipant = (sessionId: string) => {
    const s = db.sessions.find((x) => x.id === sessionId);
    if (!s || !s.participants.some((p) => p.accountId === me())) {
      throw new DomainError('FORBIDDEN', 'No participas en esta tutoría.');
    }
    return s;
  };
  return {
    async list(sessionId, afterId) {
      assertParticipant(sessionId);
      const after = afterId ? Number(afterId.replace(/\D/g, '')) : 0;
      return delay(messages.filter((m) => m.sessionId === sessionId && Number(m.id.replace(/\D/g, '')) > after)
        .map((m) => ({ ...m, mine: m.senderId === me() })));
    },
    async send(sessionId, body) {
      const s = assertParticipant(sessionId);
      if (s.status !== 'SCHEDULED') throw new DomainError('STATE', 'El chat solo está abierto en tutorías programadas.');
      const text = body.trim();
      if (!text) throw new DomainError('INVALID', 'Escribe un mensaje.');
      const sender = ctx.account(me());
      const msg: ChatMessage = {
        id: nextId('m'), sessionId, senderId: sender.id, senderName: sender.fullName, mine: true,
        body: text.slice(0, 500), wasFiltered: false, createdAt: now(),
      };
      messages.push(msg);
      return delay(msg);
    },
  };
}

export function createFavoritesMock(ctx: MockContext): FavoritesRepository {
  const { db, delay, stored, toReputed } = ctx;
  const followed = new Set<string>();
  const cards = (): TutorCard[] => [...followed]
    .map((id) => stored(id))
    .filter((a) => a.tutorProfile?.active)
    .map((a) => ({ ...toReputed(a), program: a.program, semester: a.semester ?? null, tutorProfile: a.tutorProfile! }));
  return {
    list: async () => delay(cards()),
    offers: async () => delay(db.posts
      .filter((p) => p.type === 'OFFER' && p.status === 'OPEN' && followed.has(p.authorId) && new Date(p.startsAt) > new Date())
      .sort((a, b) => a.startsAt.localeCompare(b.startsAt))
      .map(ctx.viewPost)),
    async follow(id) {
      if (id === db.currentAccountId) throw new DomainError('OWN_PROFILE', 'No puedes agregarte a tus propios favoritos.');
      followed.add(id);
      return delay(undefined);
    },
    async unfollow(id) { followed.delete(id); return delay(undefined); },
  };
}

export function createWaitlistMock(ctx: MockContext): WaitlistRepository {
  const { db, delay, viewPost, getPost, nextId, now } = ctx;
  const entries: { id: string; postId: string; createdAt: string }[] = [];
  return {
    async mine() {
      const rows: WaitlistEntry[] = entries.map((e, i) => ({
        id: e.id, postId: e.postId, status: 'WAITING', position: i + 1, createdAt: e.createdAt, post: viewPost(getPost(e.postId)),
      }));
      return delay(rows);
    },
    async join(postId) {
      const post = getPost(postId);
      if (post.type !== 'OFFER') throw new DomainError('NOT_OFFER', 'La lista de espera es solo para clases con cupo.');
      if (post.authorId === db.currentAccountId) throw new DomainError('OWN_POST', 'Es tu publicación.');
      if (post.status === 'OPEN') throw new DomainError('HAS_SEATS', 'Todavía hay cupo: tómalo directamente.');
      if (entries.some((e) => e.postId === postId)) throw new DomainError('DUPLICATE', 'Ya estás en la lista de espera.');
      entries.push({ id: nextId('w'), postId, createdAt: now() });
      return delay(undefined);
    },
    async leave(postId) {
      const i = entries.findIndex((e) => e.postId === postId);
      if (i >= 0) entries.splice(i, 1);
      return delay(undefined);
    },
    async giveUpSeat() { throw new DomainError('DEMO', NEEDS_SERVER); },
  };
}

export function createReschedulesMock(): ReschedulesRepository {
  const fail = async (): Promise<never> => { throw new DomainError('DEMO', NEEDS_SERVER); };
  return { propose: fail, accept: fail, reject: fail, withdraw: fail };
}

export function createPaymentsMock(ctx: MockContext): PaymentsRepository {
  const forSession: PaymentsRepository['forSession'] = async (sessionId) => {
    const s = ctx.db.sessions.find((x) => x.id === sessionId);
    const price = s ? ctx.getPost(s.postId).price : 0;
    return ctx.delay({ sessionId, price, currency: 'COP', payments: [], myStatus: 'NOT_PAID' as const });
  };

  const liveReservation = (responseId: ID): PostResponse => {
    expireReservations(ctx);
    const r = findResponse(ctx, responseId);
    if (r.status !== 'AWAITING_PAYMENT') throw new DomainError('RESERVATION_EXPIRED', 'La reserva ya no está vigente: venció o ya se confirmó.');
    return r;
  };

  /**
   * Demo: no se cobra nada. El "checkout" lleva a la página de resultado de la demo, que aprueba el pago.
   * Así se ven los mismos estados que con Wompi (pendiente, pagado, tutoría agendada).
   */
  const checkoutReservation: PaymentsRepository['checkoutReservation'] = async (responseId) => {
    const r = liveReservation(responseId);
    const p = ctx.getPost(r.postId);
    if (learnerOf(p, r) !== ctx.db.currentAccountId) throw new DomainError('FORBIDDEN', 'Solo quien toma la tutoría la paga.');
    return ctx.delay({
      paymentId: `demo-${r.id}`, amount: p.price,
      checkoutUrl: `/pago/resultado?reserva=${encodeURIComponent(r.id)}&demo=1`,
    });
  };

  const confirmReservation: PaymentsRepository['confirmReservation'] = async (responseId) => {
    expireReservations(ctx);
    const r = findResponse(ctx, responseId);
    const p = ctx.getPost(r.postId);
    if (r.status === 'AWAITING_PAYMENT') activateReservation(ctx, r); // el pago demo se aprueba aquí
    ctx.save();
    const paid = r.status === 'ACCEPTED';
    return ctx.delay({
      responseId, status: r.status, price: p.price, currency: 'COP', paymentDueAt: r.paymentDueAt ?? null,
      myStatus: paid ? 'PAID' as const : 'NOT_PAID' as const,
    });
  };

  const myReservations: PaymentsRepository['myReservations'] = async () => {
    expireReservations(ctx);
    const me = ctx.db.currentAccountId;
    const rows = ctx.db.responses
      .filter((r) => r.status === 'AWAITING_PAYMENT' && r.paymentDueAt && new Date(r.paymentDueAt).getTime() > Date.now())
      .map((r) => ({ r, p: ctx.getPost(r.postId) }))
      .filter(({ r, p }) => r.responderId === me || p.authorId === me)
      .sort((a, b) => String(a.r.paymentDueAt).localeCompare(String(b.r.paymentDueAt)));
    return ctx.delay(rows.map(({ r, p }) => {
      const learnerId = learnerOf(p, r);
      const tutorId = learnerId === p.authorId ? r.responderId : p.authorId;
      return {
        id: r.id, myRole: learnerId === me ? 'LEARNER' as const : 'TUTOR' as const,
        status: r.status, price: p.price, currency: 'COP', paymentDueAt: r.paymentDueAt!,
        post: ctx.viewPost(p), learnerName: ctx.account(learnerId).fullName, tutorName: ctx.account(tutorId).fullName,
        myStatus: learnerId === me ? 'NOT_PAID' as const : null,
      };
    }));
  };

  return {
    async checkout() {
      throw new DomainError('PAYMENTS_DISABLED', 'Los pagos en línea no están disponibles por ahora.');
    },
    forSession,
    confirm: (sessionId) => forSession(sessionId),
    checkoutReservation,
    confirmReservation,
    myReservations,
  };
}

export function createAssistantMock(ctx: MockContext): AssistantRepository {
  const { db, delay } = ctx;
  return {
    async search(query) {
      const text = query.trim();
      if (text.length < 3) throw new DomainError('INVALID', 'Cuéntanos qué necesitas, por ejemplo "tutor de cálculo mañana en la tarde".');
      const said = normalizeForSearch(text);
      const subject = db.subjects.find((x) => normalizeForSearch(x.name).split(' ').some((w) => w.length >= 5 && said.includes(w)));
      if (!subject) {
        return delay({ understood: [], relaxed: [], tutors: [], offers: [],
          message: 'No entendimos la materia. Prueba con algo como "tutor de cálculo mañana en la tarde".' });
      }
      const tutors = db.accounts
        .filter((a) => a.id !== db.currentAccountId && a.tutorProfile?.active && a.tutorProfile.subjectIds.includes(subject.id))
        .map((a) => ({
          ...ctx.toReputed(a), program: a.program, semester: a.semester ?? null, tutorProfile: a.tutorProfile!,
          reasons: [`Enseña ${subject.name}`],
        }));
      const offers = db.posts.filter((p) => p.type === 'OFFER' && p.status === 'OPEN' && p.subjectId === subject.id
        && new Date(p.startsAt) > new Date()).map(ctx.viewPost);
      return delay({
        understood: [`Materia: ${subject.name}`], relaxed: [], tutors, offers,
        message: tutors.length || offers.length ? '' : 'Todavía no hay tutores ni clases para eso. Prueba con otra materia o publica tu solicitud.',
      });
    },
  };
}
