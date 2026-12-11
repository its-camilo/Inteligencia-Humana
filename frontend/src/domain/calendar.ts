/**
 * Cómo se ve una tutoría agendada en un calendario. Regla pura: no sabe de Google.
 */
import type { Account, ISODateTime, SessionView } from './types';

/** Las cuentas de demostración tienen correos `demo.*`: nunca reciben invitaciones. */
export const DEMO_EMAIL_PREFIX = 'demo.';

export const isDemoEmail = (email: string) => email.toLowerCase().startsWith(DEMO_EMAIL_PREFIX);

export const isDemoAccount = (account: Pick<Account, 'institutionalEmail'>) => isDemoEmail(account.institutionalEmail);

export interface CalendarEvent {
  /** Id estable derivado de la tutoría: evita duplicados entre tutor y aprendices. */
  id: string;
  sessionId: string;
  title: string;
  description: string;
  location?: string;
  startsAt: ISODateTime;
  endsAt: ISODateTime;
  /** Correos de las demás personas de la tutoría (se les envía invitación). */
  attendees: string[];
  /** Virtual: se pide un enlace de videollamada al crear el evento. */
  virtual: boolean;
}

/**
 * Google Calendar acepta ids en base32hex (0-9, a-v), de 5 a 1024 caracteres.
 * Pasamos el id de la tutoría a hexadecimal, que es un subconjunto válido.
 */
export function calendarEventId(sessionId: string): string {
  const hex = Array.from(new TextEncoder().encode(sessionId), (b) => b.toString(16).padStart(2, '0')).join('');
  return `ihts${hex}`;
}

export function sessionToEvent(session: SessionView, appUrl: string): CalendarEvent {
  const p = session.post;
  const teaching = session.myRole === 'TUTOR';
  const who = session.counterparts.map((c) => c.fullName).join(', ');
  const lines = [
    teaching ? `Enseñas ${p.subject.name}.` : `Aprendes ${p.subject.name}.`,
    who ? `Con ${who}.` : '',
    p.price > 0 ? `Valor acordado: $${p.price.toLocaleString('es-CO')} COP (se paga entre las partes).` : 'Tutoría gratuita.',
    '',
    p.description,
    '',
    `Detalle: ${appUrl}/publicaciones/${p.id}`,
  ];
  return {
    id: calendarEventId(session.id),
    sessionId: session.id,
    title: `Tutoría: ${p.title}`,
    description: lines.filter((l, i, xs) => l !== '' || xs[i - 1] !== '').join('\n').trim(),
    location: p.modality === 'IN_PERSON' ? session.placeOrLink ?? p.place : undefined,
    startsAt: p.startsAt,
    endsAt: p.endsAt,
    attendees: session.counterparts.map((c) => c.institutionalEmail).filter((e) => e && !isDemoEmail(e)),
    virtual: p.modality === 'VIRTUAL',
  };
}

export interface CalendarSyncPlan {
  /** Programadas y futuras que aún no están en este calendario. */
  create: SessionView[];
  /** Programadas, ya sincronizadas, pero con horario distinto al guardado (reprogramación). */
  update: SessionView[];
  /** Canceladas que sí están en este calendario. */
  remove: SessionView[];
}

/** Qué falta sincronizar. Pura: el adaptador decide si puede hacerlo sin pedir permiso. */
export function planCalendarSync(
  sessions: SessionView[],
  isSynced: (sessionId: string) => boolean,
  syncedStartsAt: (sessionId: string) => string | null,
  nowMs: number,
): CalendarSyncPlan {
  const future = (x: SessionView) => x.status === 'SCHEDULED' && Date.parse(x.post.startsAt) > nowMs;
  return {
    create: sessions.filter((x) => future(x) && !isSynced(x.id)),
    update: sessions.filter((x) => {
      if (!future(x) || !isSynced(x.id)) return false;
      const saved = syncedStartsAt(x.id);
      return saved !== null && saved !== x.post.startsAt;
    }),
    remove: sessions.filter((x) => x.status === 'CANCELLED' && isSynced(x.id)),
  };
}

/**
 * ¿Abrir ahora la ventana de permiso de Google? Solo si hay algo que sincronizar, falta el permiso
 * y Google no lo rechazó ni se cerró la ventana en esta pantalla (así no se repite tras cada acción).
 */
export function shouldAskPermission(p: { pending: number; hasAccess: boolean; refused: boolean }): boolean {
  return p.pending > 0 && !p.hasAccess && !p.refused;
}
