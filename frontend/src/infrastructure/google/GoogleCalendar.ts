/**
 * Google Calendar desde el navegador.
 * Pone las tutorías en un calendario secundario llamado "Tutorias" en la cuenta de quien hace clic (se busca por
 * nombre y solo se crea si no existe; ver tutoriasCalendar.ts) e invita a los demás participantes. El id del
 * evento es estable, así que volver a sincronizar no lo duplica.
 *
 * En producción conviene que el backend lo haga solo al agendar (ver README):
 * este adaptador es lo que funciona hoy sin servidor.
 */
import type { CalendarEvent } from '@/domain/calendar';
import type { CalendarPort, CalendarSyncResult } from '@/domain/ports';
import { DomainError } from '@/domain/rules';
import { createOffCalendar } from '../calendar/offCalendar';
import { UNAL_DOMAIN, loadGis, type TokenResponse } from './gis';
import {
  CalendarApiError, deleteEvent, ensureTutoriasCalendar, findTutoriasCalendar, syncEvent,
  type CalendarIdStore, type Http,
} from './tutoriasCalendar';

// Mínimo necesario: eventos, crear el calendario secundario y buscarlo por nombre en la lista.
const SCOPE = ['calendar.events', 'calendar.app.created', 'calendar.calendarlist.readonly']
  .map((s) => `https://www.googleapis.com/auth/${s}`).join(' ');
// v2: las tutorías sincronizadas con la versión anterior (calendario principal) se vuelven a revisar y se mueven a Tutorias.
const SYNCED_KEY = 'ih-calendar-synced-v2';
const CALENDAR_ID_KEY = 'ih-calendar-tutorias-v1';
const TZ = 'America/Bogota';

function readSynced(): Record<string, string> {
  try { return JSON.parse(localStorage.getItem(SYNCED_KEY) ?? '{}') as Record<string, string>; } catch { return {}; }
}
function writeSynced(m: Record<string, string>) {
  try { localStorage.setItem(SYNCED_KEY, JSON.stringify(m)); } catch { /* noop */ }
}

function readCalendarIds(): Record<string, string> {
  try { return JSON.parse(localStorage.getItem(CALENDAR_ID_KEY) ?? '{}') as Record<string, string>; } catch { return {}; }
}
/** El id del calendario Tutorias de cada cuenta. Si se pierde, se vuelve a encontrar por nombre. */
const calendarIds: CalendarIdStore = {
  get: (account) => readCalendarIds()[account] ?? null,
  set: (account, id) => { try { localStorage.setItem(CALENDAR_ID_KEY, JSON.stringify({ ...readCalendarIds(), [account]: id })); } catch { /* noop */ } },
  clear: (account) => {
    const ids = readCalendarIds();
    delete ids[account];
    try { localStorage.setItem(CALENDAR_ID_KEY, JSON.stringify(ids)); } catch { /* noop */ }
  },
};

export function createGoogleCalendar(clientId: string | undefined): CalendarPort {
  if (!clientId) return createOffCalendar();

  let token: { value: string; expiresAt: number } | null = null;
  // Precarga para que el clic abra la ventana de permisos sin esperar la red.
  void loadGis().catch(() => {});

  const hasToken = () => !!token && token.expiresAt > Date.now() + 30_000;

  /** Con `silent` nunca abre la ventana de Google: sin permiso vigente, falla. */
  const requestToken = async (loginHint?: string, silent = false): Promise<string> => {
    if (hasToken()) return token!.value;
    if (silent) throw new DomainError('CALENDAR_NEEDS_CONSENT', 'Vuelve a conectar Google Calendar para sincronizar.');
    const gis = await loadGis();
    return new Promise<string>((resolve, reject) => {
      const client = gis.accounts.oauth2.initTokenClient({
        client_id: clientId,
        scope: SCOPE,
        hosted_domain: UNAL_DOMAIN,
        login_hint: loginHint,
        callback: (r: TokenResponse) => {
          if (!r.access_token) {
            reject(new DomainError('CALENDAR_DENIED', 'Sin permiso de Google Calendar no podemos agregar la tutoría.'));
            return;
          }
          token = { value: r.access_token, expiresAt: Date.now() + (r.expires_in ?? 3600) * 1000 };
          resolve(r.access_token);
        },
        error_callback: (e) => reject(new DomainError('CALENDAR_DENIED',
          e.type === 'popup_closed' ? 'Cerraste la ventana de Google antes de dar permiso.'
            : e.type === 'popup_failed_to_open' ? 'El navegador bloqueó la ventana de Google. Permite ventanas emergentes para este sitio.'
              : 'Google no dio permiso para tu calendario.')),
      });
      client.requestAccessToken({ prompt: '', login_hint: loginHint });
    });
  };

  const call = async <T,>(method: string, url: string, body?: unknown): Promise<{ status: number; data: T | null }> => {
    const res = await fetch(url, {
      method,
      headers: { Authorization: `Bearer ${token!.value}`, 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (res.status === 401) token = null;
    const data = res.status === 204 ? null : ((await res.json().catch(() => null)) as T | null);
    return { status: res.status, data };
  };

  const toBody = (e: CalendarEvent) => ({
    id: e.id,
    summary: e.title,
    description: e.description,
    location: e.location,
    start: { dateTime: new Date(e.startsAt).toISOString(), timeZone: TZ },
    end: { dateTime: new Date(e.endsAt).toISOString(), timeZone: TZ },
    attendees: e.attendees.map((email) => ({ email })),
    reminders: { useDefault: false, overrides: [{ method: 'popup', minutes: 60 }, { method: 'popup', minutes: 1440 }] },
    status: 'confirmed',
    source: { title: 'Inteligencia Humana', url: window.location.origin + import.meta.env.BASE_URL },
    ...(e.virtual ? {
      conferenceData: { createRequest: { requestId: e.id, conferenceSolutionKey: { type: 'hangoutsMeet' } } },
    } : {}),
  });

  const remember = (sessionId: string, link?: string) => {
    if (!link) return;
    writeSynced({ ...readSynced(), [sessionId]: link });
  };

  const failed = (status: number): never => {
    if (status === 401 || status === 403) {
      throw new DomainError('CALENDAR_DENIED', 'Google rechazó el acceso a tu calendario. Vuelve a intentarlo y acepta el permiso.');
    }
    throw new DomainError('CALENDAR_ERROR', 'Google Calendar no respondió. Intenta de nuevo en un momento.');
  };

  const http: Http = (method, url, body) => call(method, url, body);
  /** Traduce los errores de Google a los del dominio. */
  const guard = async <T,>(work: () => Promise<T>): Promise<T> => {
    try { return await work(); } catch (e) { return e instanceof CalendarApiError ? failed(e.status) : Promise.reject(e); }
  };

  return {
    enabled: true,

    hasAccess: () => hasToken(),

    async connect(loginHint) {
      await requestToken(loginHint);
    },

    async addEvent(e, loginHint, opts): Promise<CalendarSyncResult> {
      await requestToken(loginHint, opts?.silent);
      return guard(async () => {
        const calendarId = await ensureTutoriasCalendar(http, calendarIds, loginHint);
        const { status, event } = await syncEvent(http, calendarId, e.id, toBody(e));
        remember(e.sessionId, event.htmlLink);
        return { status, link: event.htmlLink, meetLink: event.hangoutLink };
      });
    },

    async removeEvent(e, loginHint, opts) {
      const synced = readSynced();
      if (!synced[e.sessionId]) return false;
      if (opts?.silent && !hasToken()) return false;
      await requestToken(loginHint, opts?.silent);
      return guard(async () => {
        const calendarId = await findTutoriasCalendar(http, calendarIds, loginHint);
        // Sin calendario Tutorias no hay evento que quitar.
        const gone = calendarId === null || await deleteEvent(http, calendarId, e.id);
        if (gone) { delete synced[e.sessionId]; writeSynced(synced); }
        return gone;
      });
    },

    syncedLink: (sessionId) => readSynced()[sessionId] ?? null,
  };
}
