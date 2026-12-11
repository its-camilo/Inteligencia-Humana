/**
 * Chat, favoritos, lista de espera, nuevo horario, pagos y asistente en el adaptador en memoria.
 * Es la demo sin servidor: lo que depende del servidor (pagos, cambio de horario, entregar un cupo)
 * avisa con claridad que no está disponible en vez de simular un resultado.
 */
import type {
  ChatRepository, FavoritesRepository, PaymentsRepository, ReschedulesRepository, WaitlistRepository,
} from '@/domain/ports';
import type { ChatMessage, ID, PaymentState, PostResponse, TutorCard, WaitlistEntry } from '@/domain/types';
import { DomainError } from '../../domain/rules.ts';
import { confirmSeat, findResponse, hasFreeSeat, learnerOf, scheduleBusy } from './reservations.ts';
import type { PendingPayment } from './seed';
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
  const pending = (): PendingPayment[] => (ctx.db.pendingPayments ??= []);
  const me = () => ctx.db.currentAccountId;

  const forSession: PaymentsRepository['forSession'] = async (sessionId) => {
    const s = ctx.db.sessions.find((x) => x.id === sessionId);
    const price = s ? ctx.getPost(s.postId).price : 0;
    return ctx.delay({ sessionId, price, currency: 'COP', payments: [], myStatus: 'NOT_PAID' as const });
  };

  /** Estado de pago de una publicación con precio, para quien la paga. */
  const statusOf = (postId: ID): { price: number; myStatus: PaymentState; sessionId: ID | null } => {
    const p = ctx.getPost(postId);
    const mineNow = pending().find((x) => x.postId === postId && x.payerId === me());
    const session = ctx.db.sessions.find((s) => s.postId === postId && s.status === 'SCHEDULED');
    const confirmed = !!session?.participants.some((pp) => pp.accountId === me() && pp.role === 'LEARNER');
    let myStatus: PaymentState = 'NOT_PAID';
    if (confirmed) myStatus = 'PAID';
    else if (mineNow?.status === 'REFUND_PENDING') myStatus = 'REFUND_PENDING';
    else if (mineNow?.status === 'REFUNDED') myStatus = 'REFUNDED';
    else if (mineNow?.status === 'DECLINED') myStatus = 'DECLINED';
    // Un pago PENDING se muestra como NOT_PAID: no se confirma ni se ocupa el cupo hasta que Wompi apruebe.
    return { price: p.price, myStatus, sessionId: confirmed ? session!.id : null };
  };

  const postStatus: PaymentsRepository['postStatus'] = async (postId) => {
    const { price, myStatus, sessionId } = statusOf(postId);
    return ctx.delay({ postId, price, currency: 'COP', myStatus, sessionId });
  };

  /**
   * Demo: no se cobra nada. El "checkout" lleva a la página de resultado de la demo, que aprueba el pago.
   * No se toma el cupo ni se agenda nada: eso solo pasa si el pago se aprueba y hay capacidad.
   */
  const startPayment = (postId: ID, responseId: ID | null) => {
    const p = ctx.getPost(postId);
    if (p.price <= 0) throw new DomainError('INVALID', 'Esta publicación no tiene precio.');
    const list = pending();
    const existing = list.find((x) => x.postId === postId && x.payerId === me());
    if (existing) { existing.responseId = responseId; existing.status = 'PENDING'; }
    else list.push({ postId, responseId, payerId: me()!, status: 'PENDING' });
    ctx.save();
    return ctx.delay({
      paymentId: `demo-${postId}`, amount: p.price,
      checkoutUrl: `/pago/resultado?post=${encodeURIComponent(postId)}&demo=1`,
    });
  };

  const checkoutOffer: PaymentsRepository['checkoutOffer'] = async (postId) => {
    const p = ctx.getPost(postId);
    if (p.type !== 'OFFER') throw new DomainError('INVALID', 'Esta publicación no es una oferta.');
    return startPayment(postId, null);
  };

  const checkoutRequest: PaymentsRepository['checkoutRequest'] = async (responseId) => {
    const r = findResponse(ctx, responseId);
    const p = ctx.getPost(r.postId);
    if (learnerOf(p, r) !== me()) throw new DomainError('FORBIDDEN', 'Solo quien pidió la tutoría la paga.');
    return startPayment(p.id, responseId);
  };

  /**
   * Al volver de Wompi (demo): el pago se aprueba. El cupo se confirma solo si hay capacidad y no hay
   * cruce de horario en ese momento; si no, el pago queda por devolución del administrador (REFUND_PENDING)
   * y no se agenda nada.
   */
  const confirmPost: PaymentsRepository['confirmPost'] = async (postId) => {
    const p = ctx.getPost(postId);
    const payment = pending().find((x) => x.postId === postId && x.payerId === me());
    if (payment && payment.status === 'PENDING') {
      let response: PostResponse | null = payment.responseId ? findResponse(ctx, payment.responseId) : null;
      if (p.type === 'OFFER') {
        // La inscripción se crea al aprobar el pago (no antes).
        response = { id: ctx.nextId('r'), postId, responderId: payment.payerId, message: '', createdAt: ctx.now(), status: 'PENDING' };
      }
      const seatAvailable = p.type === 'OFFER' ? hasFreeSeat(ctx, p) : p.status === 'OPEN' && response?.status === 'PENDING';
      const learnerId = learnerOf(p, response);
      const conflict = scheduleBusy(ctx, learnerId, p) || (p.type === 'REQUEST' && response && scheduleBusy(ctx, response.responderId, p));
      if (seatAvailable && !conflict && response) {
        if (p.type === 'OFFER') ctx.db.responses.push(response);
        confirmSeat(ctx, response);
        payment.status = 'PAID';
      } else {
        payment.status = 'REFUND_PENDING';
      }
      ctx.save();
    }
    const { price, myStatus, sessionId } = statusOf(postId);
    return ctx.delay({ postId, price, currency: 'COP', myStatus, sessionId });
  };

  return {
    async checkout() {
      throw new DomainError('PAYMENTS_DISABLED', 'Los pagos en línea no están disponibles por ahora.');
    },
    forSession,
    confirm: (sessionId) => forSession(sessionId),
    checkoutOffer,
    checkoutRequest,
    postStatus,
    confirmPost,
  };
}
