/**
 * Reglas de negocio puras (sin React ni red). El front las usa para avisar
 * antes de enviar; backend/tutoring/services.py aplica las mismas y es el que decide.
 */
import type { Account, AvailabilitySlot, ISODateTime, Post, PostType, Modality, COP, TutorApproval } from './types';

export const INSTITUTIONAL_DOMAIN = '@unal.edu.co';

/** Límites de una publicación nueva. Espejo de backend/tutoring/limits.py. */
export const PRICE_MIN = 15000; // pesos COP, total de la sesión (tutorías pagas)
export const PRICE_MAX = 500000;
export const CAPACITY_MIN = 1; // personas por oferta
export const CAPACITY_MAX = 40;
/** Plazo mínimo antes del inicio para postularse o tomar cupo. Espejo de backend/tutoring/limits.py. */
export const APPLY_DEADLINE_MINUTES = 30;
/** Plazo mínimo antes del inicio para cancelar o entregar cupo. Espejo de backend/tutoring/limits.py. */
export const CANCEL_DEADLINE_MINUTES = 15;

/** 15000 → "$15.000" (pesos colombianos con punto de miles). */
export const formatPesosLimit = (n: number) => `$${n.toLocaleString('es-CO')}`;

/** Precio 0 o entre PRICE_MIN y PRICE_MAX. Entre 1 y PRICE_MIN - 1 devuelve mensaje de error. */
export function validatePublishPrice(price: number): string | undefined {
  if (!Number.isInteger(price)) return 'El valor es un monto total en pesos, sin decimales.';
  if (price === 0) return undefined;
  if (price >= PRICE_MIN && price <= PRICE_MAX) return undefined;
  if (price >= 1 && price < PRICE_MIN) {
    return `El precio mínimo de una tutoría paga es ${formatPesosLimit(PRICE_MIN)} COP. Si la tutoría es gratuita, usa $0.`;
  }
  if (price > PRICE_MAX) return `El precio máximo es ${formatPesosLimit(PRICE_MAX)} COP.`;
  return 'El valor es un monto total en pesos, sin decimales.';
}

export class DomainError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
    this.name = 'DomainError';
  }
}

/** Lo pedido no existe (404). Distinto de "no pudimos cargarlo" (red o servidor), que se puede reintentar. */
export function isNotFound(e: unknown): boolean {
  return e instanceof DomainError && e.code === 'NOT_FOUND';
}

/** No hubo respuesta útil: sin red o el servidor falló (5xx). Reintentar puede funcionar; no es "no tienes permiso". */
export function isUnavailable(e: unknown): boolean {
  return e instanceof DomainError && (e.code === 'NETWORK' || /^HTTP_5\d\d$/.test(e.code));
}

/** Mensaje apto para una persona: el de una regla o del backend; nunca un error técnico del navegador. */
export function friendlyMessage(e: unknown, fallback = 'Revisa tu conexión y vuelve a intentarlo.'): string {
  return e instanceof DomainError && e.message ? e.message : fallback;
}

export function isInstitutionalEmail(email: string): boolean {
  const e = email.trim().toLowerCase();
  return e.endsWith(INSTITUTIONAL_DOMAIN) && e.length > INSTITUTIONAL_DOMAIN.length;
}

/** Datos académicos y de contacto de la propia cuenta. Espejo de backend/accounts/models.py. */
export interface AccountDetailsDraft {
  program: string;
  semester: number | null;
  phone: string;
}

export type AccountDetailsErrors = Partial<Record<keyof AccountDetailsDraft, string>>;

/** Teléfono: dígitos, prefijo + opcional, espacios, guiones o paréntesis; 7 a 20 caracteres. */
export const PHONE_PATTERN = /^\+?[0-9 ()-]{7,20}$/;

/** Obligatorio al guardar el perfil. Espejo de accounts/serializers.py (validate_phone) y de models.PHONE_VALIDATOR. */
export function validateAccountDetails(d: AccountDetailsDraft): AccountDetailsErrors {
  const errors: AccountDetailsErrors = {};
  if (d.program.trim().length > 120) errors.program = 'El programa admite hasta 120 caracteres.';
  if (d.semester !== null && (!Number.isInteger(d.semester) || d.semester < 1 || d.semester > 20)) {
    errors.semester = 'El semestre va de 1 a 20.';
  }
  const phone = d.phone.trim();
  if (!phone) {
    errors.phone = 'Escribe tu teléfono. Lo necesitamos para que tus contrapartes te contacten.';
  } else if (!PHONE_PATTERN.test(phone)) {
    errors.phone = 'Escribe un teléfono válido, con 7 a 20 caracteres (dígitos, espacios, guiones o paréntesis).';
  }
  return errors;
}

/** Enlace tel: para un teléfono guardado con espacios o guiones. Vacío si no hay teléfono. */
export function telephoneHref(phone: string): string {
  const digits = phone.replace(/[^+\d]/g, '');
  return digits ? `tel:${digits}` : '';
}

export interface PostDraft {
  type: PostType;
  subjectId: string;
  title: string;
  description: string;
  modality: Modality;
  place?: string;
  price: COP;
  capacity: number;
  date: string; // yyyy-mm-dd
  startTime: string; // HH:mm
  endTime: string; // HH:mm
}

export type DraftErrors = Partial<Record<keyof PostDraft, string>>;

/** BR-03, BR-04, BR-05 y coherencia de horario. */
export function validatePostDraft(d: PostDraft, now: Date = new Date()): DraftErrors {
  const errors: DraftErrors = {};
  if (!d.subjectId) errors.subjectId = 'Elige la materia.';
  if (d.title.trim().length < 6) errors.title = 'Escribe un título de al menos 6 caracteres.';
  if (d.title.trim().length > 120) errors.title = 'El título admite hasta 120 caracteres.';
  if (!d.date) errors.date = 'Elige la fecha.';
  if (!d.startTime) errors.startTime = 'Indica la hora de inicio.';
  if (!d.endTime) errors.endTime = 'Indica la hora de fin.';
  if (d.modality === 'IN_PERSON' && !d.place?.trim()) {
    errors.place = 'Si es presencial, indica el lugar (edificio, salón o sitio).';
  }
  const priceError = validatePublishPrice(d.price);
  if (priceError) errors.price = priceError;
  if (d.type === 'REQUEST' && d.capacity !== 1) errors.capacity = 'Una solicitud es para una persona.';
  if (d.type === 'OFFER' && !(Number.isInteger(d.capacity) && d.capacity >= CAPACITY_MIN && d.capacity <= CAPACITY_MAX)) {
    errors.capacity = `El cupo va de ${CAPACITY_MIN} a ${CAPACITY_MAX} personas.`;
  }
  if (d.date && d.startTime && d.endTime) {
    const start = toDate(d.date, d.startTime);
    const end = toDate(d.date, d.endTime);
    if (end <= start) errors.endTime = 'La hora de fin debe ser posterior a la de inicio.';
    else if (start <= now) errors.date = 'La sesión debe ser en el futuro.';
  }
  return errors;
}

/** Solicitud directa: siempre es para una persona y no lleva tipo. */
export type DirectRequestDraft = Omit<PostDraft, 'type' | 'capacity'>;

/** "14:00" → minutos desde la medianoche. */
const minutesOf = (hhmm: string) => {
  const [h = 0, m = 0] = hhmm.split(':').map(Number);
  return h * 60 + m;
};

/**
 * HU-08: la sesión pedida debe caber completa en una franja semanal del tutor.
 * Debe empezar y terminar el mismo día, en el día de la semana de la franja (o cualquiera si es de todos los días).
 */
export function fitsAvailability(slots: AvailabilitySlot[], startsAt: Date, endsAt: Date): boolean {
  if (startsAt.toDateString() !== endsAt.toDateString()) return false;
  const weekday = (startsAt.getDay() + 6) % 7; // JS: domingo = 0; aquí lunes = 0
  const from = startsAt.getHours() * 60 + startsAt.getMinutes();
  const to = endsAt.getHours() * 60 + endsAt.getMinutes();
  return slots.some((s) => (s.weekday === null || s.weekday === weekday)
    && minutesOf(s.startTime) <= from && to <= minutesOf(s.endTime));
}

export function validateDirectRequest(
  d: DirectRequestDraft, slots: AvailabilitySlot[], now: Date = new Date(),
): DraftErrors {
  const errors = validatePostDraft({ ...d, type: 'REQUEST', capacity: 1 }, now);
  if (!errors.date && !errors.endTime && d.date && d.startTime && d.endTime
      && !fitsAvailability(slots, toDate(d.date, d.startTime), toDate(d.date, d.endTime))) {
    errors.startTime = 'Elige un horario dentro de una de las franjas disponibles del tutor.';
  }
  return errors;
}

export function toDate(date: string, time: string): Date {
  return new Date(`${date}T${time}:00`);
}

/** ¿Aún se puede cancelar la tutoría o entregar el cupo? (15 min antes del inicio). */
export function cancelWindowOpen(post: Pick<Post, 'startsAt'>, now: Date = new Date()): { ok: boolean; reason?: string } {
  const start = new Date(post.startsAt);
  if (start.getTime() <= now.getTime()) {
    return { ok: false, reason: 'La tutoría ya empezó y no se puede cancelar.' };
  }
  const deadline = start.getTime() - CANCEL_DEADLINE_MINUTES * 60_000;
  if (now.getTime() >= deadline) {
    return {
      ok: false,
      reason: 'Ya no se pueden cancelar ni entregar cupos con menos de 15 minutos para el inicio.',
    };
  }
  return { ok: true };
}

/** ¿Aún se puede postular o tomar cupo? (30 min antes del inicio, como en el backend). */
export function applyWindowOpen(post: Pick<Post, 'startsAt'>, now: Date = new Date()): { ok: boolean; reason?: string } {
  const start = new Date(post.startsAt);
  if (start.getTime() <= now.getTime()) {
    return { ok: false, reason: 'Esta publicación ya no recibe respuestas.' };
  }
  const deadline = start.getTime() - APPLY_DEADLINE_MINUTES * 60_000;
  if (now.getTime() >= deadline) {
    return {
      ok: false,
      reason: 'Ya no se aceptan postulaciones ni cupos con menos de 30 minutos para el inicio.',
    };
  }
  return { ok: true };
}

/** BR-06 y BR-08: quién puede responder a una publicación. */
export function canRespond(account: Account | null, post: Post): { ok: boolean; reason?: string } {
  if (!account) return { ok: false, reason: 'Ingresa con tu cuenta institucional para responder.' };
  if (post.authorId === account.id) return { ok: false, reason: 'Es tu publicación.' };
  if (post.status !== 'OPEN' || post.targetTutorId) return { ok: false, reason: 'Esta publicación ya no recibe respuestas.' };
  const window = applyWindowOpen(post);
  if (!window.ok) return window;
  if (post.type === 'REQUEST' && !account.tutorProfile?.active) {
    return { ok: false, reason: 'Activa tu perfil de tutor para postularte a solicitudes.' };
  }
  if (post.type === 'REQUEST' && approvalOf(account) === 'PENDING') {
    return { ok: false, reason: 'Tu perfil de tutor está en revisión. Podrás postularte apenas lo aprueben.' };
  }
  if (post.type === 'REQUEST' && approvalOf(account) === 'REJECTED') {
    return { ok: false, reason: 'Tu perfil de tutor no fue aprobado. Corrígelo en tu perfil y envíalo de nuevo.' };
  }
  return { ok: true };
}

/** BR-10: dos franjas se cruzan si una empieza antes de que la otra termine. */
export function overlaps(
  a: { startsAt: ISODateTime; endsAt: ISODateTime },
  b: { startsAt: ISODateTime; endsAt: ISODateTime },
): boolean {
  return new Date(a.startsAt) < new Date(b.endsAt) && new Date(b.startsAt) < new Date(a.endsAt);
}

/** Estado de revisión del perfil de tutor. Sin el campo (datos de ejemplo) se considera aprobado. */
export function approvalOf(account: Pick<Account, 'tutorProfile'>): TutorApproval | null {
  const tp = account.tutorProfile;
  if (!tp?.active) return null;
  return tp.approvalStatus ?? 'APPROVED';
}

/**
 * Cartelera y búsquedas: las ofertas de un tutor rechazado no aparecen. Si lo aprueban de nuevo, vuelven.
 * Espejo de backend/tutoring/services.py (on_board).
 */
export function isOnBoard(post: Pick<Post, 'type'>, authorApproval: TutorApproval | null | undefined): boolean {
  return !(post.type === 'OFFER' && authorApproval === 'REJECTED');
}

/** Tutor activo y aprobado: puede publicar, postularse y recibir solicitudes. */
export const isApprovedTutor = (account: Pick<Account, 'tutorProfile'> | null): boolean =>
  !!account && approvalOf(account) === 'APPROVED';
