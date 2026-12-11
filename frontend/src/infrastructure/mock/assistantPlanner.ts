/**
 * Planificador del asistente en la demo (sin servidor). Es un espejo simplificado de
 * backend/ai/assistant: mismas intenciones y mismas tarjetas, pero con reglas más cortas.
 *
 * Solo importa tipos y no toca el almacenamiento: los datos llegan por `repos` y las acciones se
 * ejecutan en el adaptador (ver assistant.ts). Así se puede probar con repositorios falsos.
 *
 * Límites de la demo: no hay reprogramación, ni entrega de cupo, ni confirmación de tutoría
 * (solo existen con el servidor real). Esas intenciones responden que requieren el servidor.
 */
import type { AssistantCard, AssistantOption } from '@/domain/assistant';
import type { Account, PostResponseView, PostView, SessionView, Subject, TutorCard, WaitlistEntry } from '@/domain/types';
import type { DataRepositories } from '@/domain/ports';

export const SERVER_ONLY = 'Esta acción solo está disponible con el servidor real, no en la demo.';
const MAX_OPTIONS = 6;
const MAX_BODY = 500;
const MIN_PRICE = 500;
const MAX_PRICE = 1_000_000;

/** Todo lo que necesita el planificador de la demo, leído de los repositorios en memoria. */
export interface PlannerDeps {
  me: Account;
  repos: Pick<DataRepositories, 'sessions' | 'posts' | 'favorites' | 'profiles' | 'waitlist' | 'catalog'>;
  today: Date;
}

export interface Cand {
  pick: string;
  label: string;
  haystack: string;
  starts: Date | null;
}

/** Acción lista: qué guardar como propuesta y qué ejecutar al confirmar. */
export interface MockProposal {
  action: string;
  args: Record<string, unknown>;
  card: Omit<AssistantCard, 'id' | 'expiresAt'>;
}

export type PlanResult =
  | { type: 'message'; message: string; tone?: 'info' | 'error' }
  | { type: 'clarify'; message: string; slots: Slots; intent: string }
  | { type: 'options'; message: string; slots: Slots; intent: string; options: AssistantOption[] }
  | { type: 'proposal'; message: string; proposal: MockProposal };

export type Slots = Record<string, string | number | boolean | null>;

// ---------- Texto ----------

export function fold(text: string): string {
  return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().split(/\s+/).filter(Boolean).join(' ');
}

const ACTION_WORDS = new Set(`cancela cancelar cancelo anula anular tutoria tutorias clase clases sesion sesiones reserva
reservas cupo cupos publica publicar publicacion oferta solicitud postulacion postulo acepta aceptar rechaza rechazar
elige elegir favorito favoritos sigue seguir quitar retira retirar mensaje mensajes escribe escribele dile avisa
reprograma reprogramar horario cambia cambiar califica calificar calificacion resena opinion estrellas paga pagar
pago tomar toma reservar espera fila lista entrega entregar libera liberar propuesta pasa mover nuevo nueva favor para
con que dame quiero necesito busco quisiera mis mi tu del las los una uno unos unas este esta hora fecha dia manana
tarde noche semana lugar sitio salon virtual presencial gratis gratuita porfa ayuda esa ese esto eso sobre desde hasta
cual cuales vez puedo puedes agrega agregar marca marcar guarda guardar quita quitar desmarca desmarcar mil pesos
favorito dias proxima proximo primera primero segunda segundo tercera tercero confirma confirmar confirmo
confirmada hizo realizo realizada termina termino fue`.split(/\s+/));

const nameTokens = (text: string): string[] =>
  [...new Set(fold(text).split(' ').filter((w) => w.length >= 3 && !ACTION_WORDS.has(w)))];

const matchScore = (words: string[], haystack: string): number => {
  const hay = new Set(fold(haystack).split(' '));
  return words.filter((w) => hay.has(w)).length;
};

const WEEKDAYS: Record<string, number> = {
  lunes: 1, martes: 2, miercoles: 3, jueves: 4, viernes: 5, sabado: 6, domingo: 0,
};
const MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
  'noviembre', 'diciembre'];
const WEEKDAY_LONG = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];
const WEEKDAY_SHORT = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];

const pad = (n: number) => String(n).padStart(2, '0');
export const isoDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const nextWeekday = (today: Date, weekday: number) => addDays(today, (weekday - today.getDay() + 7) % 7);
const money = (value: number) => (value ? `$${value.toLocaleString('es-CO').replace(/,/g, '.')}` : 'Gratis');
const whenText = (d: Date) => `${WEEKDAY_LONG[d.getDay()]} ${pad(d.getDate())}/${pad(d.getMonth() + 1)} a las ${pad(d.getHours())}:${pad(d.getMinutes())}`;
const localLabel = (d: Date) => `${WEEKDAY_SHORT[d.getDay()]} ${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;

/** Fecha pedida y el texto sin esas palabras. Solo lo que la demo necesita: hoy, mañana, días y dd/mm. */
export function parseDay(folded: string, today: Date): { day: Date | null; rest: string } {
  const cut = (re: string | RegExp): string => folded.replace(re, ' ');
  if (/\bpasado manana\b/.test(folded)) return { day: addDays(today, 2), rest: cut(/\bpasado manana\b/) };
  if (/\bhoy\b/.test(folded)) return { day: today, rest: cut(/\bhoy\b/) };
  if (/\bmanana\b/.test(folded)) return { day: addDays(today, 1), rest: cut(/\bmanana\b/) };
  for (const [name, weekday] of Object.entries(WEEKDAYS)) {
    if (new RegExp(`\\b${name}\\b`).test(folded)) return { day: nextWeekday(today, weekday), rest: cut(new RegExp(`\\b${name}\\b`)) };
  }
  const numeric = /\b(\d{1,2})\/(\d{1,2})\b/.exec(folded);
  if (numeric) {
    const d = new Date(today.getFullYear(), Number(numeric[2]) - 1, Number(numeric[1]));
    if (!Number.isNaN(d.getTime()) && d.getDate() === Number(numeric[1])) {
      if (d < today) d.setFullYear(d.getFullYear() + 1);
      return { day: d, rest: cut(numeric[0]) };
    }
  }
  const named = new RegExp(`\\b(\\d{1,2}) de (${MONTHS.join('|')})\\b`).exec(folded);
  if (named) {
    const d = new Date(today.getFullYear(), MONTHS.indexOf(named[2]), Number(named[1]));
    if (d.getDate() === Number(named[1])) {
      if (d < today) d.setFullYear(d.getFullYear() + 1);
      return { day: d, rest: cut(named[0]) };
    }
  }
  return { day: null, rest: folded };
}

const PERIOD = '(?:\\s*(am|pm|de la manana|de la tarde|de la noche|de la madrugada|mediodia))?';

function clockOf(hour: number, minute: number, period: string | undefined): { h: number; m: number } | null {
  if (hour > 23 || minute > 59) return null;
  let h = hour;
  if (period && /tarde|noche|pm/.test(period)) h = hour < 12 ? hour + 12 : hour;
  else if (period && /manana|madrugada|am/.test(period)) h = hour === 12 ? 0 : hour;
  else if (!period) h = hour === 12 ? 12 : hour >= 1 && hour <= 6 ? hour + 12 : hour;
  return { h, m: minute };
}

/** Hora de una frase: \"a las 3 de la tarde\", \"15:30\", \"a las 9 am\". Sin periodo, 1 a 6 es tarde. */
export function parseClock(folded: string): { h: number; m: number } | null {
  const re = new RegExp(`(?:\\b(?:a las?|las?)\\s+)?\\b(\\d{1,2})(?::(\\d{2}))?${PERIOD}\\b`, 'g');
  for (const m of folded.matchAll(re)) {
    if (m[2] === undefined && m[3] === undefined && !new RegExp(`\\b(?:a las?|las?)\\s+${m[1]}\\b`).test(folded)) continue;
    const c = clockOf(Number(m[1]), Number(m[2] ?? 0), m[3]);
    if (c) return c;
  }
  return null;
}

export function parseRange(folded: string): { start: { h: number; m: number }; end: { h: number; m: number } } | null {
  const m = new RegExp(`\\bde\\s+(\\d{1,2})(?::(\\d{2}))?${PERIOD}\\s+a\\s+(\\d{1,2})(?::(\\d{2}))?${PERIOD}\\b`).exec(folded);
  if (!m) return null;
  const endPeriod = m[6] ?? m[3];
  const start = clockOf(Number(m[1]), Number(m[2] ?? 0), m[3] ?? endPeriod);
  const end = clockOf(Number(m[4]), Number(m[5] ?? 0), endPeriod);
  if (!start || !end || end.h * 60 + end.m <= start.h * 60 + start.m) return null;
  return { start, end };
}

export function parseDuration(folded: string): number | null {
  const hm = /\b(\d+)\s*h\s*(\d{1,2})\b|\b(\d+)\s*horas?\s+(\d{1,2})\s*(?:min|minutos?)\b/.exec(folded);
  if (hm) return hm[1] ? Number(hm[1]) * 60 + Number(hm[2]) : Number(hm[3]) * 60 + Number(hm[4]);
  if (/\bmedia hora\b/.test(folded)) return 30;
  const m = /\b(?:(?:dura|durante|de|por)\s+)?(\d+|una|media)\s*(horas?|h|minutos?|min)\b/.exec(folded);
  if (!m) return null;
  const amount = m[1] === 'una' ? 1 : m[1] === 'media' ? 0.5 : Number(m[1]);
  return Math.round(m[2].startsWith('min') ? amount : amount * 60);
}

/** Presupuesto o precio en pesos. Igual que el servidor: exige una señal (máximo, $, mil, pesos...). */
export function parsePrice(folded: string): number | null {
  const cue = /(?:menos de|no mas de|maximo|hasta|presupuesto(?: de| maximo)?|por debajo de|\$)\s*\$?\s*(\d{1,3}(?:[.,]\d{3})+|\d+)(?:\s*(mil|k|lucas?))?\b/g;
  const tail = /(\d{1,3}(?:[.,]\d{3})+|\d+)\s*(mil|k|lucas?|pesos|cop)\b/g;
  for (const re of [cue, tail]) {
    for (const m of folded.matchAll(re)) {
      let value = Number(m[1].replace(/[.,]/g, ''));
      if (m[2] && /mil|k|luca/.test(m[2]) && value < 1000) value *= 1000;
      if (value >= MIN_PRICE && value <= MAX_PRICE) return value;
    }
  }
  return null;
}

const RATING = /\b([1-5])\s*(?:estrellas?|\/\s*5)\b|\b(?:calificacion|calificar|califica|puntua\w*|con)\s+(?:de\s+|con\s+)?([1-5])\b/;
export const parseRating = (folded: string): number | null => {
  const m = RATING.exec(folded);
  return m ? Number(m[1] ?? m[2]) : null;
};

export function parseOrdinal(folded: string): number | null {
  const map: Record<string, number> = { primera: 0, primero: 0, segunda: 1, segundo: 1, tercera: 2, tercero: 2 };
  for (const w of folded.split(' ')) if (w in map) return map[w];
  return null;
}

export function extractBody(raw: string): string {
  const flat = raw.split(/\s+/).filter(Boolean).join(' ');
  const m = /:\s*(.+)$/.exec(flat) ?? /\b(?:que|diciendo)\s+(.+)$/i.exec(flat);
  return m ? m[1].trim() : '';
}

// ---------- Intenciones (mismas reglas que backend/ai/assistant/intents.py) ----------

const RULES: [string, RegExp][] = [
  ['list_sessions', /\b(mis|tengo)\s+(tutorias|clases|sesiones|agenda)\b(?!.*\b(cancel|pag|acept|rechaz))/],
  ['reschedule_withdraw', /\b(retir\w*|quit\w*|cancel\w*)\b.*\b(propuesta|reprogramacion|nuevo horario|cambio de horario)\b/],
  ['reschedule_answer', /\b(acept\w*|rechaz\w*|respond\w*)\b.*\b(horario|reprogramacion|cambio de horario|propuesta de horario|nueva hora)\b/],
  ['reschedule', /\b(reprogram\w*|cambi\w* (?:de )?(?:el )?(?:horario|hora|fecha|dia)|mover (?:la|mi|el) (?:tutoria|clase|sesion)|pasar (?:la|mi) (?:tutoria|clase)|proponer (?:un )?(?:nuevo )?horario|nuevo horario)\b/],
  ['review_session', /\b(calific\w*|resen\w*|opin\w*|estrellas?|puntu\w*)\b/],
  ['confirm_session', /\b(confirm\w*)\b.*\b(realiz\w*|tutoria|clase|sesion|termin\w*|se hizo|fue)\b|\b(ya (?:se )?(?:hizo|realizo|termino))\b/],
  ['cancel_post', /\b(cancel\w*|retir\w*|quit\w*|elimin\w*|borr\w*|anul\w*)\b.*\b(publicacion|mi oferta|mi solicitud|mi clase publicada|la oferta|la solicitud publicada)\b/],
  ['cancel_session', /\b(cancel\w*|anul\w*)\b.*\b(tutoria|clase|sesion|reserva|cita)\b|\b(cancel\w*|anul\w*)\b/],
  ['give_up_seat', /\b(entreg\w*\s+(?:mi\s+|el\s+|un\s+)?(?:cupo|lugar|puesto)|suelt\w*|libera\w*\s+(?:mi\s+|el\s+)?(?:cupo|reserva|lugar)|dejar (?:mi |el )?cupo|renunc\w* (?:a|al) (?:mi )?cupo|devolver (?:mi )?cupo)\b/],
  ['leave_waitlist', /\b(sal\w*|quit\w*|dej\w*|retir\w*)\b.*\b(lista de espera|la espera|la fila|espera)\b/],
  ['join_waitlist', /\b(lista de espera|la fila|en espera|a la espera|esperar un cupo|quiero esperar|entrar a la espera)\b/],
  ['withdraw_response', /\b(retir\w*|quit\w*|anul\w*|cancel\w*)\b.*\b(postulacion|postulo|postulaste|mi postulacion|mi respuesta)\b/],
  ['choose_response', /\b(elig\w*|eleg\w*|escog\w*|selecciona\w*)\b.*\b(postulacion\w*|postulante\w*|a [a-z]+)\b|\bacept\w*\b.*\b(postulacion\w*|postulante\w*)\b/],
  ['answer_direct', /\b(acept\w*|rechaz\w*|declin\w*|respond\w*)\b.*\b(solicitud|pedido|peticion|me pidieron|me pidio|directa)\b/],
  ['favorite_remove', /\b(quit\w*|desmarc\w*|dej\w* de seguir|elimin\w*|sac\w*)\b.*\b(favorit\w*|seguir|seguido)\b|\bdesmarc\w*\b/],
  ['favorite_add', /\b(favorit\w*|seguir|sigue|marc\w*|guard\w*|agreg\w*)\b/],
  ['publish_request', /\b(publica\w*|crea\w*|abr\w*|sube\w*)\b.*\b(solicitud|pedido|peticion)\b/],
  ['publish_offer', /\b(publica\w*|crea\w*|abr\w*|sube\w*|ofrec\w*|ofrezco|doy|dar|ense\w*)\b.*\b(clase|oferta|cupo|taller|curso|tutoria)\b|\b(quiero dar|quiero ense\w*|quiero ofrecer)\b/],
  ['pay', /\b(pag\w*|cobr\w*|abonar|cuanto (?:debo|pago))\b/],
  ['send_message', /\b(mensaje\w*|escrib\w*|mand\w*|envi\w*|dile|avis\w*|digale|dec\w* a)\b/],
  ['book_offer', /\b(tom\w*|reserv\w*|inscrib\w*|apunt\w*|anot\w*|me (?:anoto|apunto|inscribo|meto|pongo)|unir\w*|quiero (?:la|el|un|una) (?:clase|tutoria|cupo|curso)|quiero tomar|entr\w* a la clase)\b/],
];
const SEARCH_WORDS = /\b(busc\w*|necesit\w*|quier\w*|tutor(?:es|a)?|clases?|alguien|recomiend\w*|encontr\w*|hay|profe|profes|profesor\w*|monitor(?:es|a)?)\b/;
export const SEARCH = 'search';

export function detect(folded: string): string | null {
  if (!folded) return null;
  if (/\b(publica\w*|sube\w*|crea\w*)\b.*\b(tutoria|tutorias)\b/.test(folded)
    && !/\b(clase|oferta|cupo|solicitud|pedido|peticion|taller|curso)\b/.test(folded)) return 'publish_ambiguous';
  for (const [action, re] of RULES) if (re.test(folded)) return action;
  return SEARCH_WORDS.test(folded) ? SEARCH : null;
}

export const PLANNED = new Set(RULES.map(([a]) => a).concat(['publish_ambiguous']));

// ---------- Candidatos y elección ----------

export interface Ctx {
  deps: PlannerDeps;
  raw: string;
  folded: string;
  intent: string;
  slots: Slots;
  continued: boolean;
  day: Date | null;
  part: 'MORNING' | 'AFTERNOON' | 'EVENING' | null;
  rest: string;
}

const PART_WORDS: [RegExp, Ctx['part']][] = [
  [/\b(?:en|por|de|durante) la manana\b|\bmananas\b|\btemprano\b/, 'MORNING'],
  [/\bnoche\b/, 'EVENING'],
  [/\btardes?\b/, 'AFTERNOON'],
];

export function makeCtx(deps: PlannerDeps, raw: string, intent: string, slots: Slots, continued: boolean): Ctx {
  const folded = fold(raw);
  let part: Ctx['part'] = null;
  let cleaned = folded;
  for (const [re, value] of PART_WORDS) {
    if (!part && re.test(cleaned)) part = value;
    cleaned = cleaned.replace(new RegExp(re.source, 'g'), ' ');
  }
  const { day, rest } = parseDay(cleaned, deps.today);
  return { deps, raw, folded, intent, slots, continued, day, part, rest };
}

const partOf = (d: Date): string => (d.getHours() < 12 ? 'MORNING' : d.getHours() < 18 ? 'AFTERNOON' : 'EVENING');

function reply(_ctx: Ctx, text: string): PlanResult {
  return { type: 'message', message: text, tone: 'info' };
}

function choose(ctx: Ctx, cands: Cand[], noneText: string, question: string, byDate = true):
  { cand: Cand | null; reply: PlanResult | null } {
  if (!cands.length) return { cand: null, reply: reply(ctx, noneText) };
  const chosen = ctx.slots.entity;
  const exact = cands.find((c) => c.pick === chosen);
  if (exact) return { cand: exact, reply: null };
  delete ctx.slots.entity;
  let pool = [...cands];
  if (ctx.day && byDate) {
    const dayStr = isoDay(ctx.day);
    pool = pool.filter((c) => c.starts && isoDay(c.starts) === dayStr);
    if (!pool.length) return { cand: null, reply: reply(ctx, `No encontré nada para el ${pad(ctx.day.getDate())}/${pad(ctx.day.getMonth() + 1)} entre tus opciones.`) };
  }
  if (ctx.part) {
    const parted = pool.filter((c) => c.starts && partOf(c.starts) === ctx.part);
    if (parted.length) pool = parted;
  }
  const words = nameTokens(ctx.rest);
  if (words.length) {
    const scored = pool.map((c) => ({ c, s: matchScore(words, c.haystack) }));
    const best = Math.max(...scored.map((x) => x.s));
    if (best === 0) {
      return { cand: null, reply: { type: 'options', message: `No encontré nada con «${words.join(' ')}». Estas son tus opciones:`,
        slots: ctx.slots, intent: ctx.intent, options: pool.slice(0, MAX_OPTIONS).map((c) => ({ label: c.label, pick: c.pick })) } };
    }
    pool = scored.filter((x) => x.s === best).map((x) => x.c);
  }
  const ordinal = parseOrdinal(ctx.folded);
  if (ordinal !== null && ordinal < pool.length) return { cand: pool[ordinal], reply: null };
  if (pool.length === 1) return { cand: pool[0], reply: null };
  return { cand: null, reply: { type: 'options', message: question, slots: ctx.slots, intent: ctx.intent,
    options: pool.slice(0, MAX_OPTIONS).map((c) => ({ label: c.label, pick: c.pick })) } };
}

const otherName = (s: SessionView, me: Account) => s.counterparts.find((c) => c.id !== me.id)?.fullName ?? 'la otra persona';

const sessionCand = (s: SessionView, me: Account): Cand => ({
  pick: `session:${s.id}`,
  label: `${s.post.subject.name} con ${otherName(s, me)} · ${localLabel(new Date(s.post.startsAt))}`,
  haystack: `${s.post.subject.name} ${otherName(s, me)} ${s.post.title}`,
  starts: new Date(s.post.startsAt),
});

const postCand = (p: PostView, prefix = 'post'): Cand => ({
  pick: `${prefix}:${p.id}`,
  label: `${p.title} · ${localLabel(new Date(p.startsAt))}${p.price ? ` · ${money(p.price)}` : ''}`,
  haystack: `${p.title} ${p.subject.name} ${p.author.fullName}`,
  starts: new Date(p.startsAt),
});

export const isEntityPick = (pick: string) => /^(session|response|post|tutor|reschedule|waitlist):[^:\s]+$/.test(pick);

const ask = (ctx: Ctx, message: string): PlanResult => ({ type: 'clarify', message, slots: ctx.slots, intent: ctx.intent });

const proposal = (
  action: string, args: Record<string, unknown>, title: string, details: [string, string][],
  consequences: string[], confirmLabel: string, amount: number | null = null, checkout = false,
): PlanResult => ({
  type: 'proposal', message: 'Revisa la acción antes de confirmarla.',
  proposal: {
    action, args,
    card: { action, title, details: details.map(([label, value]) => ({ label, value })), amount, consequences,
      confirmLabel, checkout },
  },
});

// ---------- Planificadores ----------

async function planCancelSession(ctx: Ctx): Promise<PlanResult> {
  const rows = await ctx.deps.repos.sessions.mine(ctx.deps.me.id);
  const scheduled = rows.filter((s) => s.status === 'SCHEDULED');
  const { cand, reply: r } = choose(ctx, scheduled.map((s) => sessionCand(s, ctx.deps.me)),
    'No tienes tutorías programadas para cancelar.', '¿Cuál tutoría quieres cancelar?');
  if (r) return r;
  const s = scheduled.find((x) => `session:${x.id}` === cand!.pick)!;
  return proposal('cancel_session', { sessionId: s.id }, 'Cancelar tutoría',
    [['Materia', s.post.subject.name], ['Con', otherName(s, ctx.deps.me)], ['Cuándo', whenText(new Date(s.post.startsAt))]],
    ['La tutoría se cancela para las dos personas y el horario queda libre.',
      'Si ya pagaste, el reembolso lo revisa un administrador.'], 'Cancelar tutoría', s.post.price || null);
}

async function planPay(ctx: Ctx): Promise<PlanResult> {
  const subjects = await ctx.deps.repos.catalog.subjects();
  const offers = (await ctx.deps.repos.posts.list({ type: 'OFFER' })).filter((p) =>
    p.price > 0 && p.authorId !== ctx.deps.me.id && p.acceptedCount < p.capacity && new Date(p.startsAt) > ctx.deps.today);
  const matched = matchSubjects(ctx.rest, subjects);
  const pool = matched.length ? offers.filter((p) => matched.includes(p.subjectId)) : offers;
  const { cand, reply: r } = choose(ctx, pool.map((p) => postCand(p)),
    'No hay clases con precio para pagar ahora. Mira la cartelera.', '¿Cuál clase quieres pagar?');
  if (r) return r;
  const p = pool.find((x) => `post:${x.id}` === cand!.pick)!;
  return proposal('pay_offer', { postId: p.id }, 'Tomar el cupo y pagar',
    [['Clase', p.title], ['Materia', p.subject.name], ['Tutor', p.author.fullName], ['Cuándo', whenText(new Date(p.startsAt))]],
    ['Te llevamos al pago seguro de Wompi. Aquí no se cobra nada.',
      'El cupo queda confirmado solo cuando Wompi aprueba el pago, si todavía hay lugar.'],
    'Ir a pagar en Wompi', p.price, true);
}

async function planBookOffer(ctx: Ctx): Promise<PlanResult> {
  const subjects = await ctx.deps.repos.catalog.subjects();
  const offers = (await ctx.deps.repos.posts.list({ type: 'OFFER' })).filter((p) =>
    p.authorId !== ctx.deps.me.id && p.acceptedCount < p.capacity && new Date(p.startsAt) > ctx.deps.today);
  const matched = matchSubjects(ctx.rest, subjects);
  const pool = matched.length ? offers.filter((p) => matched.includes(p.subjectId)) : offers;
  const { cand, reply: r } = choose(ctx, pool.map((p) => postCand(p)),
    'No encontré clases con cupo libre para eso. Prueba con otra materia o mira la cartelera.', '¿Cuál clase quieres tomar?');
  if (r) return r;
  const p = pool.find((x) => `post:${x.id}` === cand!.pick)!;
  if (p.price > 0) {
    // Con precio no se toma el cupo sin pagar: el "tomar cupo" es ir a Wompi.
    return proposal('pay_offer', { postId: p.id }, 'Tomar el cupo y pagar',
      [['Clase', p.title], ['Materia', p.subject.name], ['Tutor', p.author.fullName], ['Cuándo', whenText(new Date(p.startsAt))]],
      ['Te llevamos al pago seguro de Wompi. Aquí no se cobra nada.',
        'El cupo queda confirmado solo cuando Wompi aprueba el pago, si todavía hay lugar.'],
      'Ir a pagar en Wompi', p.price, true);
  }
  return proposal('book_offer', { postId: p.id }, 'Tomar cupo en la clase',
    [['Clase', p.title], ['Materia', p.subject.name], ['Tutor', p.author.fullName], ['Cuándo', whenText(new Date(p.startsAt))]],
    ['Quedas agendado al instante, con el horario bloqueado.'],
    'Tomar cupo', null);
}

/** Materias que nombra el texto (la coincidencia más específica gana, igual que en el servidor). */
export function matchSubjects(text: string, subjects: Subject[]): string[] {
  const words = new Set(fold(text).split(' '));
  let best = 0;
  const scored: { id: string; s: number }[] = [];
  for (const sub of subjects) {
    const tokens = fold(sub.name).split(' ').filter((t) => t.length >= 4);
    const hits = tokens.filter((t) => [...words].some((w) => w === t || (w.length >= 5 && t.startsWith(w))));
    const score = hits.length + (fold(text).includes(fold(sub.name)) ? 3 : 0);
    if (score) { scored.push({ id: sub.id, s: score }); best = Math.max(best, score); }
  }
  return scored.filter((x) => x.s === best).map((x) => x.id);
}

/** Guarda en el borrador todo lo que la frase trae, aunque falte otra cosa (igual que en el servidor). */
function extractPublish(ctx: Ctx, subjectIds: string[]): void {
  if (!('subjectId' in ctx.slots) && subjectIds.length === 1) ctx.slots.subjectId = subjectIds[0];
  if (ctx.day) ctx.slots.day = isoDay(ctx.day);
  const range = parseRange(ctx.folded);
  if (range) {
    ctx.slots.start = `${pad(range.start.h)}:${pad(range.start.m)}`;
    ctx.slots.duration = (range.end.h * 60 + range.end.m) - (range.start.h * 60 + range.start.m);
  } else {
    const clock = parseClock(ctx.folded);
    if (clock) ctx.slots.start = `${pad(clock.h)}:${pad(clock.m)}`;
    const dur = parseDuration(ctx.folded);
    if (dur) ctx.slots.duration = dur;
  }
  if (/\b(gratis|gratuit[oa]|sin costo)\b/.test(ctx.folded)) {
    ctx.slots.price = 0;
    ctx.slots.freeRequested = true;
  } else {
    const price = parsePrice(ctx.folded);
    if (price !== null) {
      ctx.slots.price = price;
      ctx.slots.freeRequested = false;
    }
  }
  const m = /\b(virtual(?:es)?|en linea|online|remot[oa]|presencial(?:es)?|en persona)\b/.exec(ctx.folded);
  if (m) ctx.slots.modality = /virtual|linea|online|remot/.test(m[1]) ? 'VIRTUAL' : 'IN_PERSON';
  const c = /\b(\d{1,2})\s*(?:cupos?|personas?|estudiantes?|cupo)\b/.exec(ctx.folded);
  if (c) ctx.slots.capacity = Number(c[1]);
}

async function planPublish(ctx: Ctx, kind: 'offer' | 'request'): Promise<PlanResult> {
  const { me, repos, today } = ctx.deps;
  if (kind === 'offer' && !(me.tutorProfile?.active && me.tutorProfile.approvalStatus === 'APPROVED')) {
    return reply(ctx, 'Activa tu perfil de tutor para publicar clases. Mientras tanto puedes publicar una solicitud.');
  }
  const subjects = await repos.catalog.subjects();
  const matched = 'subjectId' in ctx.slots ? [] : matchSubjects(ctx.rest, subjects);
  extractPublish(ctx, matched);

  if (!('subjectId' in ctx.slots)) {
    if (!matched.length) return ask(ctx, kind === 'offer' ? '¿De qué materia es?' : '¿Con qué materia necesitas ayuda?');
    return { type: 'options', message: '¿Cuál de estas materias?', slots: ctx.slots, intent: ctx.intent,
      options: matched.map((id) => ({ label: subjects.find((s) => s.id === id)!.name, pick: `choice:subjectId:${id}` })) };
  }
  if (!ctx.slots.day) return ask(ctx, '¿Qué día es? Por ejemplo, "mañana" o "el viernes".');
  if (!ctx.slots.start) return ask(ctx, '¿A qué hora empieza?');
  if (!ctx.slots.duration) return ask(ctx, '¿Cuánto dura? Por ejemplo, "1 hora" o "2 horas".');
  if (ctx.slots.price === undefined) {
    return ask(ctx, kind === 'offer' ? '¿Cuánto cobras por persona? Gratis ($0) o entre $2.000 y $500.000 COP.'
      : '¿Cuánto pagarías por la tutoría en total? Gratis ($0) o entre $2.000 y $500.000 COP.');
  }
  if (ctx.slots.modality === undefined) {
    return { type: 'options', message: '¿La tutoría es virtual o presencial?', slots: ctx.slots, intent: ctx.intent,
      options: [{ label: 'Virtual', pick: 'choice:modality:VIRTUAL' }, { label: 'Presencial', pick: 'choice:modality:IN_PERSON' }] };
  }
  if (ctx.slots.modality === 'IN_PERSON') {
    if (ctx.slots.waiting === 'place' && ctx.raw.trim()) {
      ctx.slots.place = ctx.raw.trim().slice(0, 150);
      delete ctx.slots.waiting;
    }
    if (!ctx.slots.place) {
      ctx.slots.waiting = 'place';
      return ask(ctx, '¿En qué lugar? Escribe el edificio, salón o sitio.');
    }
  } else {
    ctx.slots.place = '';
  }
  const capacity = kind === 'offer' ? Number(ctx.slots.capacity ?? 1) : 1;
  if (capacity < 1 || capacity > 30) return reply(ctx, 'El cupo va de 1 a 30 personas.');
  const [h, mi] = String(ctx.slots.start).split(':').map(Number);
  const day = new Date(String(ctx.slots.day) + 'T00:00:00');
  const starts = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h, mi);
  if (starts <= today) return reply(ctx, 'Esa fecha y hora ya pasaron. Dime otra fecha.');
  const ends = new Date(starts.getTime() + Number(ctx.slots.duration) * 60_000);
  const subject = subjects.find((s) => s.id === ctx.slots.subjectId)!;
  const price = Number(ctx.slots.price);
  const modality = String(ctx.slots.modality);
  const place = String(ctx.slots.place ?? '');
  const title = `${kind === 'offer' ? 'Clase de' : 'Solicitud de'} ${subject.name}`.slice(0, 120);
  const details: [string, string][] = [
    ['Materia', subject.name], ['Cuándo', whenText(starts)], ['Duración', `${ctx.slots.duration} minutos`],
    ['Precio', kind === 'offer' ? money(price) : `${money(price)} en total`],
    ['Modalidad', modality === 'VIRTUAL' ? 'Virtual' : `Presencial, ${place}`],
  ];
  if (kind === 'offer') details.push(['Cupos', String(capacity)]);
  const consequences = kind === 'offer'
    ? (price > 0
      ? ['La clase aparece en la cartelera y los estudiantes pueden tomar un cupo.', 'El cupo se paga en Wompi antes de quedar agendado.']
      : ['La clase aparece en la cartelera y los estudiantes pueden tomar un cupo sin pago.',
        'El cupo queda agendado al instante, sin pasar por Wompi.'])
    : ['La solicitud aparece en la cartelera. Los tutores pueden postularse y tú eliges uno.',
      ...(price === 0 ? ['Al elegir tutor, la tutoría se agenda sin pasar por Wompi.']
        : ['Al elegir tutor, debe pagarse en Wompi para confirmar la tutoría.'])];
  return proposal(kind === 'offer' ? 'publish_offer' : 'publish_request', {
    kind, subjectId: subject.id, title, modality, place, price, capacity,
    startsAt: starts.toISOString(), endsAt: ends.toISOString(), day: isoDay(starts),
    startTime: `${pad(h)}:${pad(mi)}`, endTime: `${pad(ends.getHours())}:${pad(ends.getMinutes())}`,
  }, kind === 'offer' ? 'Publicar clase con cupo' : 'Publicar solicitud', details, consequences,
  kind === 'offer' ? 'Publicar clase' : 'Publicar solicitud', price || null);
}

/** Planifica la intención. Las acciones que no existen en la demo responden con el aviso. */
export async function plan(deps: PlannerDeps, raw: string, intent: string, slots: Slots, continued: boolean): Promise<PlanResult> {
  const ctx = makeCtx(deps, raw, intent, { ...slots }, continued);
  const { me, repos } = deps;
  switch (intent) {
    case 'list_sessions': {
      const rows = (await repos.sessions.mine(me.id)).filter((s) => s.status === 'SCHEDULED').slice(0, 5);
      if (!rows.length) return reply(ctx, 'No tienes tutorías programadas por ahora.');
      return reply(ctx, 'Tus próximas tutorías:\n' + rows.map((s, i) =>
        `${i + 1}. ${s.post.subject.name} con ${otherName(s, me)}, ${whenText(new Date(s.post.startsAt))}`).join('\n'));
    }
    case 'cancel_session': return planCancelSession(ctx);
    case 'pay': return planPay(ctx);
    case 'book_offer': return planBookOffer(ctx);
    case 'publish_offer': return planPublish(ctx, 'offer');
    case 'publish_request': return planPublish(ctx, 'request');
    case 'send_message': {
      const rows = (await repos.sessions.mine(me.id)).filter((s) => s.status === 'SCHEDULED' && !s.paymentRequired);
      const { cand, reply: r } = choose(ctx, rows.map((s) => sessionCand(s, me)), 'No tienes tutorías programadas con chat abierto.',
        '¿En cuál tutoría quieres escribir?');
      if (r) return r;
      const body = (extractBody(raw) || (ctx.continued ? raw.trim() : '')).slice(0, MAX_BODY);
      if (!body) {
        ctx.slots.entity = cand!.pick;
        return ask(ctx, '¿Qué mensaje le escribimos? Dilo tal cual; los datos de contacto se ocultan solos.');
      }
      const session = rows.find((s) => `session:${s.id}` === cand!.pick)!;
      return proposal('send_message', { sessionId: session.id, body }, 'Enviar mensaje en el chat',
        [['Para', otherName(session, me)], ['Tutoría', session.post.subject.name], ['Mensaje', body]],
        ['El mensaje queda en el chat de la tutoría y lo ven las dos personas.',
          'Los correos, teléfonos y enlaces de contacto se ocultan antes de guardarlo.'], 'Enviar mensaje');
    }
    case 'review_session': {
      const rows = (await repos.sessions.mine(me.id)).filter((s) => s.status === 'COMPLETED' && s.myRole === 'LEARNER' && !s.myReview);
      const { cand, reply: r } = choose(ctx, rows.map((s) => sessionCand(s, me)), 'No tienes tutorías realizadas pendientes de calificar.',
        '¿Cuál tutoría quieres calificar?');
      if (r) return r;
      let rating = parseRating(ctx.folded);
      if (rating === null && ctx.continued && /^\s*[1-5]\s*$/.test(raw)) rating = Number(raw.trim());
      if (rating === null) {
        ctx.slots.entity = cand!.pick;
        return ask(ctx, '¿Cuántas estrellas le das, de 1 a 5?');
      }
      const session = rows.find((s) => `session:${s.id}` === cand!.pick)!;
      const comment = extractBody(raw).slice(0, 500);
      return proposal('review_session', { sessionId: session.id, rating, comment }, 'Calificar tutoría',
        [['Tutor', otherName(session, me)], ['Materia', session.post.subject.name], ['Calificación', `${rating} de 5 estrellas`],
          ['Comentario', comment || 'Sin comentario']],
        ['Solo puedes calificar una vez cada tutoría.', 'La reseña aparece en el perfil del tutor y cuenta para su promedio.'],
        'Publicar reseña');
    }
    case 'cancel_post': {
      const rows = (await repos.posts.list({ authorId: me.id })).filter((p) => p.status === 'OPEN' && new Date(p.startsAt) > deps.today);
      const { cand, reply: r } = choose(ctx, rows.map((p) => postCand(p)), 'No tienes publicaciones abiertas para retirar.', '¿Cuál publicación quieres retirar?');
      if (r) return r;
      const p = rows.find((x) => `post:${x.id}` === cand!.pick)!;
      return proposal('cancel_post', { postId: p.id }, 'Retirar mi publicación', [['Publicación', p.title], ['Cuándo', whenText(new Date(p.startsAt))]],
        ['Deja de aparecer en la cartelera.', 'Las postulaciones que recibiste dejan de contar.'], 'Retirar publicación');
    }
    case 'withdraw_response': {
      const rows = (await repos.posts.myResponses(me.id)).filter((r) => r.status === 'PENDING' && r.post.type === 'REQUEST');
      const { cand, reply: r } = choose(ctx, rows.map((x) => ({ pick: `response:${x.id}`, label: `${x.post.title} · ${localLabel(new Date(x.post.startsAt))}`,
        haystack: `${x.post.title} ${x.post.subject.name} ${x.post.author.fullName}`, starts: new Date(x.post.startsAt) })),
      'No tienes postulaciones pendientes para retirar.', '¿Cuál postulación quieres retirar?');
      if (r) return r;
      const res = rows.find((x) => `response:${x.id}` === cand!.pick)!;
      return proposal('withdraw_response', { responseId: res.id }, 'Retirar mi postulación', [['Solicitud', res.post.title]],
        ['Tu postulación deja de contar. La persona que pidió la tutoría ya no la verá como pendiente.'], 'Retirar postulación');
    }
    case 'choose_response': {
      const mine = (await repos.posts.list({ authorId: me.id })).filter((p) => p.type === 'REQUEST' && p.status === 'OPEN');
      const cands: { cand: Cand; resp: PostResponseView }[] = [];
      for (const p of mine) {
        for (const resp of await repos.posts.responses(me.id, p.id)) {
          if (resp.status === 'PENDING') cands.push({ resp, cand: { pick: `response:${resp.id}`, label: `${resp.responder.fullName} para «${p.title}»`,
            haystack: `${resp.responder.fullName} ${p.subject.name} ${p.title}`, starts: new Date(p.startsAt) } });
        }
      }
      const { cand, reply: r } = choose(ctx, cands.map((x) => x.cand), 'Nadie se ha postulado a tus solicitudes abiertas.', '¿A cuál postulación quieres elegir?');
      if (r) return r;
      const picked = cands.find((x) => x.cand.pick === cand!.pick)!;
      return proposal('choose_response', { responseId: picked.resp.id }, 'Elegir a esta persona',
        [['Persona', picked.resp.responder.fullName]], ['Las demás postulaciones de esta solicitud se descartan.',
          'La tutoría queda agendada al instante con las dos personas.'], 'Elegir');
    }
    case 'answer_direct': {
      const rows = await repos.posts.incoming(me.id);
      const { cand, reply: r } = choose(ctx, rows.map((p) => postCand(p)), 'No tienes solicitudes directas pendientes.', '¿Cuál solicitud quieres responder?');
      if (r) return r;
      if (!('accept' in ctx.slots)) {
        if (/\b(rechaz\w*|declin\w*|no acept\w*)\b/.test(ctx.folded)) ctx.slots.accept = 'no';
        else if (/\b(acept\w*|si|ok)\b/.test(ctx.folded)) ctx.slots.accept = 'yes';
        else {
          ctx.slots.entity = cand!.pick;
          return { type: 'options', message: '¿Aceptas o rechazas esta solicitud?', slots: ctx.slots, intent: ctx.intent,
            options: [{ label: 'Aceptar', pick: 'choice:accept:yes' }, { label: 'Rechazar', pick: 'choice:accept:no' }] };
        }
      }
      const p = rows.find((x) => `post:${x.id}` === cand!.pick)!;
      const accepted = ctx.slots.accept === 'yes';
      return proposal('answer_direct', { postId: p.id, accepted }, accepted ? 'Aceptar solicitud' : 'Rechazar solicitud',
        [['Estudiante', p.author.fullName], ['Materia', p.subject.name], ['Cuándo', whenText(new Date(p.startsAt))]],
        accepted ? ['La tutoría se agenda y tu horario queda bloqueado.'] : ['La solicitud se rechaza y el estudiante lo ve en sus avisos.'],
        accepted ? 'Aceptar solicitud' : 'Rechazar solicitud');
    }
    case 'join_waitlist': {
      const full = (await repos.posts.list({ type: 'OFFER' })).filter((p) => p.acceptedCount >= p.capacity && p.authorId !== me.id);
      const { cand, reply: r } = choose(ctx, full.map((p) => postCand(p)), 'No hay clases llenas en las que puedas entrar a la lista de espera.', '¿En cuál clase quieres esperar?');
      if (r) return r;
      const p = full.find((x) => `post:${x.id}` === cand!.pick)!;
      return proposal('join_waitlist', { postId: p.id }, 'Entrar a la lista de espera', [['Clase', p.title], ['Cuándo', whenText(new Date(p.startsAt))]],
        ['Quedas en la fila. Si alguien deja su cupo, el primero de la fila lo recibe.', 'Puedes salir de la fila cuando quieras.'], 'Entrar a la fila');
    }
    case 'leave_waitlist': {
      const entries: WaitlistEntry[] = (await repos.waitlist.mine()).filter((e) => e.status === 'WAITING');
      const { cand, reply: r } = choose(ctx, entries.map((e) => postCand(e.post as PostView)), 'No estás en ninguna lista de espera.', '¿De cuál lista quieres salir?');
      if (r) return r;
      const e = entries.find((x) => `post:${x.postId}` === cand!.pick)!;
      return proposal('leave_waitlist', { postId: e.postId }, 'Salir de la lista de espera', [['Clase', e.post.title]],
        ['Pierdes tu lugar en la fila.'], 'Salir de la fila');
    }
    case 'favorite_add': {
      const words = nameTokens(ctx.rest);
      if (!words.length) return ask(ctx, '¿A qué tutor quieres agregar a favoritos? Escribe su nombre.');
      const followed = new Set((await repos.favorites.list()).map((t) => t.id));
      const tutors: TutorCard[] = (await repos.profiles.searchTutors({}));
      const cands = tutors.filter((t) => t.id !== me.id && !followed.has(t.id) && matchScore(words, t.fullName) > 0)
        .map((t) => ({ pick: `tutor:${t.id}`, label: t.fullName, haystack: t.fullName, starts: null }));
      const { cand, reply: r } = choose(ctx, cands, 'No encontré un tutor con ese nombre.', '¿Cuál de estos tutores?', false);
      if (r) return r;
      const t = tutors.find((x) => `tutor:${x.id}` === cand!.pick)!;
      return proposal('favorite_add', { tutorId: t.id }, 'Agregar a favoritos', [['Tutor', t.fullName]],
        ['Verás sus clases abiertas en la sección de favoritos.'], 'Agregar a favoritos');
    }
    case 'favorite_remove': {
      const favs = await repos.favorites.list();
      const cands = favs.map((t) => ({ pick: `tutor:${t.id}`, label: t.fullName, haystack: t.fullName, starts: null }));
      const { cand, reply: r } = choose(ctx, cands, 'No tienes tutores en favoritos.', '¿A cuál tutor quitas de favoritos?', false);
      if (r) return r;
      const t = favs.find((x) => `tutor:${x.id}` === cand!.pick)!;
      return proposal('favorite_remove', { tutorId: t.id }, 'Quitar de favoritos', [['Tutor', t.fullName]],
        ['Dejas de ver sus clases abiertas en favoritos.'], 'Quitar de favoritos');
    }
    case 'give_up_seat':
    case 'reschedule':
    case 'reschedule_answer':
    case 'reschedule_withdraw':
    case 'confirm_session':
      return reply(ctx, SERVER_ONLY);
    default:
      return reply(ctx, 'No entendí qué quieres hacer. Puedo buscar tutores y clases, publicar, tomar cupos, pagar, cancelar o escribir en el chat.');
  }
}

export { PLANNED as PLANNED_INTENTS };
