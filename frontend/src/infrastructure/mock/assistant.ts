/**
 * Asistente de la demo (sin servidor). Mismo contrato que el backend: el planificador propone,
 * `confirm` ejecuta la propuesta guardada una sola vez y `cancel` la descarta.
 *
 * En la demo no se cobra nada: el \"checkout\" de Wompi lo simula el repositorio de pagos (ver extras.ts).
 * Las propuestas viven en memoria: si se recarga la página, las tarjetas pendientes vuelven a pedirse.
 */
import type { AssistantRepository, DataRepositories } from '@/domain/ports';
import type { AssistantMessageInput, AssistantReply, ConfirmOutcome } from '@/domain/assistant';
import type { AssistantResult } from '@/domain/types';
import { normalizeForSearch } from '../../domain/search.ts';
import type { MockContext } from './mockContext';
import {
  detect, fold, isEntityPick, plan, PLANNED_INTENTS, SEARCH, type MockProposal, type PlanResult, type Slots,
} from './assistantPlanner.ts';

/** Error con código de la demo. El controlador lo lee igual que el DomainError del servidor (por `code`). */
class DemoError extends Error {
  readonly code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
    this.name = 'DomainError';
  }
}

const PROPOSAL_TTL_MS = 15 * 60_000;
const MAX_TEXT = 300;

interface Stored {
  proposal: MockProposal;
  expiresAt: number;
  status: 'PENDING' | 'DONE' | 'CANCELLED';
  result?: ConfirmOutcome;
}

export function createAssistantMock(ctx: MockContext, repos: () => DataRepositories): AssistantRepository {
  const { db, delay } = ctx;
  const proposals = new Map<string, Stored>();
  const me = () => ctx.account(db.currentAccountId!);

  const search = async (query: string): Promise<AssistantResult> => {
    const text = query.trim();
    if (text.length < 3) throw new DemoError('INVALID', 'Cuéntanos qué necesitas, por ejemplo \"tutor de cálculo mañana en la tarde\".');
    const said = normalizeForSearch(text);
    const subject = db.subjects.find((x) => normalizeForSearch(x.name).split(' ').some((w) => w.length >= 5 && said.includes(w)));
    if (!subject) {
      return delay({ understood: [], relaxed: [], tutors: [], offers: [],
        message: 'No entendimos la materia. Prueba con algo como \"tutor de cálculo mañana en la tarde\".' });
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
  };

  const register = (proposal: MockProposal): { id: string; expiresAt: string } => {
    const id = ctx.nextId('pr');
    const expiresAt = Date.now() + PROPOSAL_TTL_MS;
    proposals.set(id, { proposal, expiresAt, status: 'PENDING' });
    return { id, expiresAt: new Date(expiresAt).toISOString() };
  };

  const toReply = (result: PlanResult): AssistantReply => {
    switch (result.type) {
      case 'message': return { type: 'message', message: result.message, tone: result.tone };
      case 'clarify': return { type: 'clarify', message: result.message, draftToken: encode(result.intent, result.slots) };
      case 'options': return { type: 'options', message: result.message, draftToken: encode(result.intent, result.slots), options: result.options };
      case 'proposal': {
        const { id, expiresAt } = register(result.proposal);
        return { type: 'proposal', message: result.message, card: { ...result.proposal.card, id, expiresAt } };
      }
    }
  };

  const encode = (intent: string | null, slots: Slots) => JSON.stringify({ intent, slots });
  const decode = (token: string | null | undefined): { intent: string | null; slots: Slots } | null => {
    if (!token) return null;
    try {
      const d = JSON.parse(token) as { intent?: unknown; slots?: unknown };
      if (!d.slots || typeof d.slots !== 'object') return null;
      return { intent: typeof d.intent === 'string' && d.intent ? d.intent : null, slots: d.slots as Slots };
    } catch {
      return null;
    }
  };

  const message = async ({ text, draftToken, pick }: AssistantMessageInput): Promise<AssistantReply> => {
    const raw = (text ?? '').replace(/\s+/g, ' ').trim().slice(0, MAX_TEXT);
    const draft = decode(draftToken);
    if (pick && !draft) throw new DemoError('STALE', 'Esa opción ya no está disponible. Vuelve a pedirlo.');
    let intent = draft?.intent ?? null;
    const slots: Slots = { ...(draft?.slots ?? {}) };

    if (pick) {
      const [kind, value = ''] = pick.split(/:(.*)/s);
      if (kind === 'intent' && (PLANNED_INTENTS.has(value) || value === SEARCH)) intent = value;
      else if (kind === 'choice' && value.includes(':')) {
        const [key, val] = value.split(/:(.*)/s);
        if (key === 'subjectId' && db.subjects.some((s) => s.id === val)) slots.subjectId = val;
        else if (key === 'modality' && (val === 'VIRTUAL' || val === 'IN_PERSON')) slots.modality = val;
        else if (key === 'accept' && (val === 'yes' || val === 'no')) slots.accept = val;
        else throw new DemoError('INVALID', 'Opción no válida.');
      } else if (isEntityPick(pick)) slots.entity = pick;
      else throw new DemoError('INVALID', 'Opción no válida.');
      if (!intent) throw new DemoError('STALE', 'Esa opción ya no está disponible. Vuelve a pedirlo.');
      return toReply(await plan({ me: me(), repos: repos(), today: new Date() }, '', intent, slots, true));
    }

    if (!raw) return { type: 'message', message: 'Escribe qué necesitas.', tone: 'info' };
    const detected = detect(fold(raw));
    const asksForTutors = /\b(busc\w*|necesit\w*|recomiend\w*|alguien|tutor(?:es|a)?|profe\w*)\b/.test(fold(raw));
    const continued = intent !== null && (detected === null || detected === 'publish_ambiguous' || detected === intent
      || (detected === SEARCH && !asksForTutors));
    if (continued) {
      return toReply(await plan({ me: me(), repos: repos(), today: new Date() }, raw, intent!, slots, true));
    }
    if (detected === 'publish_ambiguous') {
      return { type: 'options', message: '¿Quieres publicar una clase con cupo o una solicitud para que te enseñen?',
        draftToken: encode(null, {}), options: [
          { label: 'Publicar una clase (yo enseño)', pick: 'intent:publish_offer' },
          { label: 'Publicar una solicitud (busco tutor)', pick: 'intent:publish_request' },
        ] };
    }
    if (detected === SEARCH) return { type: 'search', ...(await search(raw)) };
    if (!detected) {
      return { type: 'message', tone: 'info', message: 'Puedo buscar tutores y clases, publicar una clase o una solicitud, tomar un cupo, pagar, cancelar una tutoría, escribir en el chat o manejar favoritos. Por ejemplo: \"tutor de cálculo mañana en la tarde\".' };
    }
    return toReply(await plan({ me: me(), repos: repos(), today: new Date() }, raw, detected, {}, false));
  };

  const run = async (action: string, args: Record<string, unknown>): Promise<ConfirmOutcome> => {
    const r = repos();
    const me_ = me().id;
    const num = (v: unknown) => String(v);
    switch (action) {
      case 'publish_offer':
      case 'publish_request': {
        const subject = db.subjects.find((s) => s.id === args.subjectId);
        await r.posts.create(me_, {
          type: action === 'publish_offer' ? 'OFFER' : 'REQUEST', subjectId: String(args.subjectId), title: String(args.title),
          description: '', modality: args.modality as 'VIRTUAL' | 'IN_PERSON', place: String(args.place ?? ''),
          price: Number(args.price), capacity: Number(args.capacity), date: String(args.day),
          startTime: String(args.startTime), endTime: String(args.endTime),
        });
        return { type: 'done', message: `Publicado${subject ? `: ${subject.name}` : ''}. Ya aparece en la cartelera.` };
      }
      case 'book_offer': {
        const res = await r.posts.respond(me_, num(args.postId), '');
        return { type: 'done', message: res.status === 'AWAITING_PAYMENT'
          ? 'Tu cupo está apartado 30 minutos. Pide \"pagar\" para ir al pago.' : 'Listo, tomaste el cupo. La tutoría ya está en tu agenda.' };
      }
      case 'pay': {
        const link = await r.payments.checkoutReservation(num(args.responseId));
        return { type: 'checkout', message: 'Te llevamos al pago. En la demo no se cobra nada.', checkoutUrl: link.checkoutUrl };
      }
      case 'cancel_session':
        await r.sessions.cancel(me_, num(args.sessionId));
        return { type: 'done', message: 'Tutoría cancelada. El horario quedó libre para las dos personas.' };
      case 'cancel_post':
        await r.posts.cancel(me_, num(args.postId));
        return { type: 'done', message: 'Publicación retirada de la cartelera.' };
      case 'withdraw_response':
        await r.posts.withdraw(me_, num(args.responseId));
        return { type: 'done', message: 'Postulación retirada.' };
      case 'choose_response':
        await r.posts.accept(me_, num(args.responseId));
        return { type: 'done', message: 'Elegiste a esta persona.' };
      case 'answer_direct':
        await r.posts.answer(me_, num(args.postId), Boolean(args.accepted));
        return { type: 'done', message: args.accepted ? 'Solicitud aceptada.' : 'Solicitud rechazada.' };
      case 'join_waitlist':
        await r.waitlist.join(num(args.postId));
        return { type: 'done', message: 'Estás en la lista de espera.' };
      case 'leave_waitlist':
        await r.waitlist.leave(num(args.postId));
        return { type: 'done', message: 'Saliste de la lista de espera.' };
      case 'favorite_add':
        await r.favorites.follow(num(args.tutorId));
        return { type: 'done', message: 'Quedó en tus favoritos.' };
      case 'favorite_remove':
        await r.favorites.unfollow(num(args.tutorId));
        return { type: 'done', message: 'Quitado de favoritos.' };
      case 'send_message':
        await r.chat.send(num(args.sessionId), String(args.body));
        return { type: 'done', message: 'Mensaje enviado al chat de la tutoría.' };
      case 'review_session':
        await r.reviews.create(num(args.sessionId), Number(args.rating), String(args.comment ?? ''));
        return { type: 'done', message: 'Gracias. Tu reseña ya está publicada.' };
      default:
        throw new DemoError('DEMO', 'Esta acción solo está disponible con el servidor real, no en la demo.');
    }
  };

  return {
    search,
    message,
    async confirm(proposalId) {
      const stored = proposals.get(proposalId);
      if (!stored) throw new DemoError('NOT_FOUND', 'Esa acción ya no existe.');
      if (stored.result) return stored.result;  // ya confirmada: no se ejecuta otra vez
      if (stored.status === 'CANCELLED') throw new DemoError('CANCELLED', 'Cancelaste esta acción. Vuelve a pedirla si todavía la necesitas.');
      if (stored.expiresAt <= Date.now()) throw new DemoError('EXPIRED', 'La propuesta venció. Vuelve a pedirla.');
      const result = await run(stored.proposal.action, stored.proposal.args);
      stored.status = 'DONE';
      stored.result = result;
      return result;
    },
    async cancel(proposalId) {
      const stored = proposals.get(proposalId);
      if (stored && stored.status === 'PENDING') stored.status = 'CANCELLED';
      await delay(undefined);
    },
    async clearHistory() {
      proposals.clear();
      await delay(undefined);
    },
  };
}
