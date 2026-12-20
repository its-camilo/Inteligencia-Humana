/**
 * Cómo se ve una tutoría agendada en un calendario. Regla pura: no sabe de Google.
 */
import type { Account, ISODateTime, SessionView } from './types';
import { calendarSyncable } from './sessionAccess.ts';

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
 * Sesiones sincronizadas que ya no están en la agenda de la cuenta: quien las tenía entregó su cupo o pidió la
 * devolución, y el evento quedó huérfano en Google Calendar. `agenda` debe ser la lista completa (también las
 * tutorías con pago pendiente): una tutoría que solo está oculta por pagos no es huérfana.
 */
export function calendarOrphans(agenda: Pick<SessionView, 'id'>[], syncedIds: string[]): string[] {
  const inAgenda = new Set(agenda.map((x) => x.id));
  return syncedIds.filter((id) => !inAgenda.has(id));
}

/** Plan completo de una corrida: lo de planCalendarSync más los huérfanos que hay que quitar. */
export interface CalendarPlan extends CalendarSyncPlan {
  /** Ids de sesión sincronizados que ya no están en la agenda. Se borran sin mirar su estado. */
  orphans: string[];
}

/**
 * Plan de una corrida a partir de la agenda completa. Las altas y cambios solo consideran las tutorías que
 * pueden ir al calendario (ver calendarSyncable); los huérfanos se calculan sobre toda la agenda.
 */
export function planAgendaSync(
  agenda: SessionView[],
  isSynced: (sessionId: string) => boolean,
  syncedStartsAt: (sessionId: string) => string | null,
  syncedIds: string[],
  nowMs: number,
): CalendarPlan {
  return { ...planCalendarSync(calendarSyncable(agenda), isSynced, syncedStartsAt, nowMs), orphans: calendarOrphans(agenda, syncedIds) };
}

/** El calendario se usa solo si está configurado y la cuenta no es de demostración. */
export function canUseCalendar(enabled: boolean, account: Pick<Account, 'institutionalEmail'>): boolean {
  return enabled && !isDemoAccount(account);
}

export interface CalendarRunCounts {
  created: number;
  updated: number;
  removed: number;
  orphaned: number;
  errors: number;
}

/**
 * Resumen de una corrida en pocas palabras. Sin cambios devuelve null, salvo que la corrida la pidió la persona
 * (`report`): entonces dice que ya estaba al día.
 */
export function syncSummary(c: CalendarRunCounts, report: boolean): string | null {
  const parts = [
    c.created ? `${c.created} ${c.created === 1 ? 'tutoría agregada' : 'tutorías agregadas'} a Google Calendar` : '',
    c.updated ? `${c.updated} ${c.updated === 1 ? 'tutoría actualizada' : 'tutorías actualizadas'} en Google Calendar` : '',
    c.removed ? `${c.removed} ${c.removed === 1 ? 'cancelada quitada' : 'canceladas quitadas'} de Google Calendar` : '',
    c.orphaned
      ? `${c.orphaned} ${c.orphaned === 1 ? 'tutoría quitada' : 'tutorías quitadas'} de Google Calendar porque ya no están en tu agenda`
      : '',
  ].filter(Boolean);
  if (parts.length) return `${parts.join('; ')}.`;
  return report && c.errors === 0 ? 'Tus tutorías ya están al día en Google Calendar.' : null;
}

/**
 * ¿Abrir ahora la ventana de permiso de Google? Solo si hay algo que sincronizar, falta el permiso
 * y Google no lo rechazó ni se cerró la ventana en esta pantalla (así no se repite tras cada acción).
 */
export function shouldAskPermission(p: { pending: number; hasAccess: boolean; refused: boolean }): boolean {
  return p.pending > 0 && !p.hasAccess && !p.refused;
}
