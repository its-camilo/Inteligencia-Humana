/**
 * Calendario secundario "Tutorias" de Google Calendar: encontrarlo o crearlo, y poner ahí los eventos.
 *
 * Solo lógica y llamadas HTTP inyectadas (`Http`): no sabe de tokens, React ni del navegador, así se prueba
 * con `npm test`. No importa nada con el alias `@/` por la misma razón.
 *
 * Permisos de Google que necesita (los pide GoogleCalendar.ts):
 *  - calendar.app.created           → crear el calendario secundario.
 *  - calendar.calendarlist.readonly → buscarlo por nombre en la lista de calendarios.
 *  - calendar.events                → crear, mover y borrar eventos.
 */

export const TUTORIAS_NAME = 'Tutorias';
const API = 'https://www.googleapis.com/calendar/v3';
const TZ = 'America/Bogota';

export interface HttpResult<T> { status: number; data: T | null }
export type Http = <T>(method: string, url: string, body?: unknown) => Promise<HttpResult<T>>;

/** Dónde se guarda el id del calendario de cada cuenta (en el navegador: localStorage). */
export interface CalendarIdStore {
  get(account: string): string | null;
  set(account: string, calendarId: string): void;
  clear(account: string): void;
}

export class CalendarApiError extends Error {
  status: number;
  constructor(status: number) {
    super(`Google Calendar respondió ${status}`);
    this.name = 'CalendarApiError';
    this.status = status;
  }
}

interface ListEntry { id: string; summary?: string; accessRole?: string; deleted?: boolean }
export interface GEvent { id: string; status?: string; htmlLink?: string; hangoutLink?: string; organizer?: { self?: boolean } }
export type SyncStatus = 'created' | 'updated' | 'already-there';
export interface SyncResult { status: SyncStatus; event: GEvent }

const enc = encodeURIComponent;
const sameName = (e: ListEntry) => (e.summary ?? '').trim().toLowerCase() === TUTORIAS_NAME.toLowerCase();
const canWrite = (e: ListEntry) => e.accessRole === 'owner' || e.accessRole === 'writer';
const accountKey = (account?: string) => (account ?? '').trim().toLowerCase();

/**
 * Devuelve el id del calendario "Tutorias" de la cuenta si ya existe, sin crearlo.
 * Primero el id guardado (si Google aún lo tiene); si no, busca por nombre en la lista de calendarios.
 */
export async function findTutoriasCalendar(http: Http, store: CalendarIdStore, account?: string): Promise<string | null> {
  const key = accountKey(account);
  const saved = store.get(key);
  if (saved) {
    const r = await http<ListEntry>('GET', `${API}/users/me/calendarList/${enc(saved)}`);
    if (r.status === 200 && r.data && !r.data.deleted && canWrite(r.data)) return saved;
    if (r.status !== 200 && r.status !== 404 && r.status !== 410) throw new CalendarApiError(r.status);
    store.clear(key); // lo borraron o ya no se puede escribir: se busca de nuevo
  }

  const matches: ListEntry[] = [];
  let pageToken = '';
  do {
    const page = `${API}/users/me/calendarList?minAccessRole=writer&showHidden=true&maxResults=250${pageToken ? `&pageToken=${enc(pageToken)}` : ''}`;
    const r = await http<{ items?: ListEntry[]; nextPageToken?: string }>('GET', page);
    if (r.status !== 200 || !r.data) throw new CalendarApiError(r.status);
    matches.push(...(r.data.items ?? []).filter((e) => !e.deleted && sameName(e) && canWrite(e)));
    pageToken = r.data.nextPageToken ?? '';
  } while (pageToken);
  if (!matches.length) return null;

  // Si hubiera varios (p. ej. creados desde dos dispositivos a la vez), siempre se elige el mismo: el propio, y el de menor id.
  matches.sort((a, b) => Number(b.accessRole === 'owner') - Number(a.accessRole === 'owner') || a.id.localeCompare(b.id));
  store.set(key, matches[0].id);
  return matches[0].id;
}

const inflight = new Map<string, Promise<string>>();

/** Busca el calendario "Tutorias" y, solo si no existe, lo crea. Llamadas simultáneas comparten un único intento. */
export function ensureTutoriasCalendar(http: Http, store: CalendarIdStore, account?: string): Promise<string> {
  const key = accountKey(account);
  const running = inflight.get(key);
  if (running) return running;
  const attempt = (async () => {
    const found = await findTutoriasCalendar(http, store, account);
    if (found) return found;
    const r = await http<{ id?: string }>('POST', `${API}/calendars`, {
      summary: TUTORIAS_NAME,
      description: 'Tutorías de Inteligencia Humana. Se crea y se mantiene sola.',
      timeZone: TZ,
    });
    if (r.status !== 200 || !r.data?.id) throw new CalendarApiError(r.status);
    store.set(key, r.data.id);
    return r.data.id;
  })().finally(() => inflight.delete(key));
  inflight.set(key, attempt);
  return attempt;
}

/**
 * Pone el evento en el calendario `calendarId` sin duplicarlo. El id del evento es el mismo para todos y
 * es estable, así que volver a sincronizar lo actualiza en vez de crear otro.
 *
 * Antes mira el calendario principal, donde las versiones anteriores ponían los eventos y donde Google
 * deja las invitaciones:
 *  - Un evento propio ahí se MUEVE a Tutorias (conserva invitados, sin avisarles de nuevo).
 *  - Una invitación de otra persona se deja como está y se crea la copia propia en Tutorias SIN invitados,
 *    para no devolverle una invitación a quien ya nos invitó.
 */
export async function syncEvent(http: Http, calendarId: string, eventId: string, body: Record<string, unknown>): Promise<SyncResult> {
  const eventsUrl = `${API}/calendars/${enc(calendarId)}/events`;
  const primaryUrl = `${API}/calendars/primary/events/${enc(eventId)}`;

  const inPrimary = await http<GEvent>('GET', primaryUrl);
  if (inPrimary.status !== 200 && inPrimary.status !== 404 && inPrimary.status !== 410) throw new CalendarApiError(inPrimary.status);
  let invitedByOther = false;
  if (inPrimary.status === 200 && inPrimary.data && inPrimary.data.status !== 'cancelled') {
    if (inPrimary.data.organizer?.self) {
      const moved = await http<GEvent>('POST', `${primaryUrl}/move?destination=${enc(calendarId)}&sendUpdates=none`);
      if (moved.status === 200 && moved.data) return { status: 'updated', event: moved.data };
      // Si Google no deja moverlo, se sigue con el camino normal.
    } else {
      invitedByOther = true;
    }
  }

  const { attendees: _attendees, ...withoutGuests } = body;
  const payload = invitedByOther ? withoutGuests : body;
  const q = `?sendUpdates=${invitedByOther ? 'none' : 'all'}&conferenceDataVersion=1`;

  const created = await http<GEvent>('POST', eventsUrl + q, payload);
  if (created.status === 200 && created.data) return { status: 'created', event: created.data };
  if (created.status !== 409) throw new CalendarApiError(created.status);

  // Ya existe ese id en Tutorias: es una resincronización.
  const existing = await http<GEvent>('GET', `${eventsUrl}/${enc(eventId)}`);
  if (existing.status !== 200 || !existing.data) throw new CalendarApiError(existing.status);
  if (!existing.data.organizer?.self) return { status: 'already-there', event: existing.data };
  const updated = await http<GEvent>('PUT', `${eventsUrl}/${enc(eventId)}${q}`, payload); // también revive uno borrado
  if (updated.status !== 200 || !updated.data) throw new CalendarApiError(updated.status);
  return { status: 'updated', event: updated.data };
}

/** Borra el evento de Tutorias. Que ya no exista cuenta como borrado. */
export async function deleteEvent(http: Http, calendarId: string, eventId: string): Promise<boolean> {
  const r = await http('DELETE', `${API}/calendars/${enc(calendarId)}/events/${enc(eventId)}?sendUpdates=all`);
  return r.status === 204 || r.status === 404 || r.status === 410;
}
