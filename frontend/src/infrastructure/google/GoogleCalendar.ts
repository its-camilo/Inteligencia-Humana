/**
 * Google Calendar desde el navegador.
 * Pone las tutorías en un calendario secundario llamado "Tutorias" en la cuenta de quien hace clic (se busca por
 * nombre y solo se crea si no existe; ver tutoriasCalendar.ts) e invita a los demás participantes. El id del
 * evento es estable, así que volver a sincronizar no lo duplica.
 *
 * El permiso (token) y las marcas de lo sincronizado pertenecen a cada cuenta (ver calendarAccess.ts).
 * Al cerrar sesión, `forgetAccess` quita el permiso de este navegador.
 *
 * En producción conviene que el backend lo haga solo al agendar (ver README):
 * este adaptador es lo que funciona hoy sin servidor.
 */
import type { CalendarEvent } from '@/domain/calendar';
import type { CalendarPort, CalendarSyncResult } from '@/domain/ports';
import { DomainError } from '@/domain/rules';
import { createOffCalendar } from '../calendar/offCalendar';
import { UNAL_DOMAIN, loadGis, type TokenResponse } from './gis';
import { createCredentialStore, createSyncedMarks, createTokenVault, recordCalendarOutcome } from './calendarAccess';
import {
  CalendarApiError, deleteEvent, ensureTutoriasCalendar, findTutoriasCalendar, syncEvent,
  type CalendarIdStore, type Http,
} from './tutoriasCalendar';

// Mínimo necesario: eventos, crear el calendario secundario y buscarlo por nombre en la lista.
const SCOPE = ['calendar.events', 'calendar.app.created', 'calendar.calendarlist.readonly']
  .map((s) => `https://www.googleapis.com/auth/${s}`).join(' ');
const CALENDAR_ID_KEY = 'ih-calendar-tutorias-v1';
const TZ = 'America/Bogota';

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

  const vault = createTokenVault();
  const marks = createSyncedMarks(localStorage);
  // Cuentas a las que Google rechazó el permiso (issue #93, punto 7). Se guardan para avisar aunque no haya sync.
  const credentials = createCredentialStore(localStorage);
  // Quien muestra el estado (banner, Mis tutorías) se suscribe: avisa cuando cambia la credencial de una cuenta.
  const listeners = new Set<() => void>();
  const notify = () => { listeners.forEach((l) => l()); };
  // Precarga para que el clic abra la ventana de permisos sin esperar la red.
  void loadGis().catch(() => {});

  /** Con `silent` nunca abre la ventana de Google: sin permiso vigente de esta cuenta, falla. */
  const requestToken = async (account: string, silent = false): Promise<string> => {
    const cached = vault.get(account, Date.now());
    if (cached) return cached;
    if (silent) throw new DomainError('CALENDAR_NEEDS_CONSENT', 'Vuelve a conectar Google Calendar para sincronizar.');
    const gis = await loadGis();
    return new Promise<string>((resolve, reject) => {
      const client = gis.accounts.oauth2.initTokenClient({
        client_id: clientId,
        scope: SCOPE,
        hosted_domain: UNAL_DOMAIN,
        login_hint: account,
        callback: (r: TokenResponse) => {
          if (!r.access_token) {
            reject(new DomainError('CALENDAR_DENIED', 'Sin permiso de Google Calendar no podemos agregar la tutoría.'));
            return;
          }
          vault.set(account, { value: r.access_token, expiresAt: Date.now() + (r.expires_in ?? 3600) * 1000 });
          credentials.clear(account); // permiso nuevo: la cuenta vuelve a estar conectada
          notify();
          resolve(r.access_token);
        },
        error_callback: (e) => reject(new DomainError('CALENDAR_DENIED',
          e.type === 'popup_closed' ? 'Cerraste la ventana de Google antes de dar permiso.'
            : e.type === 'popup_failed_to_open' ? 'El navegador bloqueó la ventana de Google. Permite ventanas emergentes para este sitio.'
              : 'Google no dio permiso para tu calendario.')),
      });
      client.requestAccessToken({ prompt: '', login_hint: account });
    });
  };

  /** Llamadas a la API con el token de UNA cuenta. Así una operación en curso no usa el token de otra. */
  const httpFor = (bearer: string): Http => async <T,>(method: string, url: string, body?: unknown) => {
    const res = await fetch(url, {
      method,
      headers: { Authorization: `Bearer ${bearer}`, 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (res.status === 401) vault.clear(); // el token venció o se revocó: la próxima vez se pide otro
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

  const failed = (status: number): never => {
    if (status === 401 || status === 403) {
      throw new DomainError('CALENDAR_DENIED', 'Google rechazó el acceso a tu calendario. Vuelve a intentarlo y acepta el permiso.');
    }
    throw new DomainError('CALENDAR_ERROR', 'Google Calendar no respondió. Intenta de nuevo en un momento.');
  };

  /**
   * Traduce los errores de Google a los del dominio. Un 401/403 significa que Google rechazó el permiso de la cuenta:
   * se marca para que la app lo muestre con la opción de reconectar. Un éxito lo quita.
   */
  const guard = async <T,>(account: string, work: () => Promise<T>): Promise<T> => {
    try {
      const result = await work();
      if (recordCalendarOutcome(credentials, account, { ok: true }, '') !== 'unchanged') notify();
      return result;
    } catch (e) {
      if (e instanceof CalendarApiError) {
        if (recordCalendarOutcome(credentials, account, { ok: false, status: e.status }, new Date().toISOString()) !== 'unchanged') {
          notify();
        }
        return failed(e.status);
      }
      return Promise.reject(e);
    }
  };

  return {
    enabled: true,

    hasAccess: (account) => vault.get(account, Date.now()) !== null,

    async connect(account) {
      await requestToken(account);
    },

    async addEvent(e, account, opts): Promise<CalendarSyncResult> {
      const http = httpFor(await requestToken(account, opts?.silent));
      return guard(account, async () => {
        const calendarId = await ensureTutoriasCalendar(http, calendarIds, account);
        const { status, event } = await syncEvent(http, calendarId, e.id, toBody(e));
        if (event.htmlLink) marks.save(account, e.sessionId, event.htmlLink, e.startsAt);
        return { status, link: event.htmlLink, meetLink: event.hangoutLink };
      });
    },

    async removeEvent(e, account, opts) {
      if (!marks.link(account, e.sessionId)) return false;
      if (opts?.silent && vault.get(account, Date.now()) === null) return false;
      const http = httpFor(await requestToken(account, opts?.silent));
      return guard(account, async () => {
        const calendarId = await findTutoriasCalendar(http, calendarIds, account);
        // Sin calendario Tutorias no hay evento que quitar.
        const gone = calendarId === null || await deleteEvent(http, calendarId, e.id);
        if (gone) marks.drop(account, e.sessionId);
        return gone;
      });
    },

    syncedLink: (sessionId, account) => marks.link(account, sessionId),

    syncedStartsAt: (sessionId, account) => marks.startsAt(account, sessionId),

    syncedSessionIds: (account) => marks.sessionIds(account),

    credentialBroken: (account) => credentials.isBroken(account),

    onChange(listener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },

    forgetAccess() {
      vault.clear();
    },
  };
}
