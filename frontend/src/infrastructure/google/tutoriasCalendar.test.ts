/**
 * Pruebas del calendario "Tutorias" con un Google Calendar simulado en memoria. Corren con `npm test`
 * (Node 22.6 o superior ejecuta TypeScript directamente; no hay red ni navegador).
 */
import assert from 'node:assert/strict';
import { beforeEach, describe, it } from 'node:test';
import {
  CalendarApiError, TUTORIAS_NAME, deleteEvent, ensureTutoriasCalendar, findTutoriasCalendar, syncEvent,
  type CalendarIdStore, type Http,
} from './tutoriasCalendar.ts';

interface Cal { id: string; summary: string; accessRole: string; deleted?: boolean }
interface Ev { id: string; status: string; organizer: { self: boolean }; attendees?: unknown[]; summary?: string }
interface Call { method: string; url: string; body?: Record<string, unknown> }

/** Un Google Calendar mínimo: lista de calendarios, eventos por calendario y registro de llamadas. */
class FakeGoogle {
  calendars: Cal[] = [{ id: 'primary', summary: 'yo@unal.edu.co', accessRole: 'owner' }];
  events: Record<string, Record<string, Ev>> = { primary: {} };
  calls: Call[] = [];
  pageSize = 250;
  failNext: { match: RegExp; status: number } | null = null;
  private seq = 0;

  http: Http = async <T>(method: string, url: string, body?: unknown) => {
    this.calls.push({ method, url, body: body as Record<string, unknown> | undefined });
    if (this.failNext?.match.test(`${method} ${url}`)) {
      const { status } = this.failNext;
      this.failNext = null;
      return { status, data: null as T | null };
    }
    const u = new URL(url);
    const path = u.pathname.replace('/calendar/v3', '');
    const ok = (data: unknown, status = 200) => ({ status, data: data as T });
    const none = (status: number) => ({ status, data: null as T | null });

    let m = path.match(/^\/users\/me\/calendarList\/(.+)$/);
    if (m && method === 'GET') {
      const cal = this.calendars.find((c) => c.id === decodeURIComponent(m![1]));
      return cal ? ok(cal) : none(404);
    }
    if (path === '/users/me/calendarList' && method === 'GET') {
      const all = this.calendars.filter((c) => !c.deleted);
      const from = Number(u.searchParams.get('pageToken') ?? 0);
      const items = all.slice(from, from + this.pageSize);
      return ok({ items, nextPageToken: from + this.pageSize < all.length ? String(from + this.pageSize) : undefined });
    }
    if (path === '/calendars' && method === 'POST') {
      const cal = { id: `cal-${++this.seq}@group.calendar.google.com`, summary: String((body as Cal).summary), accessRole: 'owner' };
      this.calendars.push(cal);
      this.events[cal.id] = {};
      return ok({ id: cal.id });
    }
    m = path.match(/^\/calendars\/([^/]+)\/events\/([^/]+)\/move$/);
    if (m && method === 'POST') {
      const [from, id] = [decodeURIComponent(m[1]), decodeURIComponent(m[2])];
      const dest = u.searchParams.get('destination')!;
      const ev = this.events[from]?.[id];
      if (!ev) return none(404);
      delete this.events[from][id];
      this.events[dest][id] = ev;
      return ok(ev);
    }
    m = path.match(/^\/calendars\/([^/]+)\/events(?:\/([^/]+))?$/);
    if (m) {
      const cal = decodeURIComponent(m[1]);
      const id = m[2] ? decodeURIComponent(m[2]) : undefined;
      const bucket = this.events[cal];
      if (!bucket) return none(404);
      if (method === 'GET') return bucket[id!] ? ok(bucket[id!]) : none(404);
      if (method === 'POST') {
        const b = body as Ev;
        if (bucket[b.id]) return none(409);
        bucket[b.id] = { ...b, status: 'confirmed', organizer: { self: true } };
        return ok(bucket[b.id]);
      }
      if (method === 'PUT') {
        if (!bucket[id!]) return none(404);
        bucket[id!] = { ...(body as Ev), id: id!, status: 'confirmed', organizer: bucket[id!].organizer };
        return ok(bucket[id!]);
      }
      if (method === 'DELETE') {
        if (!bucket[id!]) return none(404);
        delete bucket[id!];
        return none(204);
      }
    }
    throw new Error(`Llamada no simulada: ${method} ${url}`);
  };

  tutorias() { return this.calendars.filter((c) => c.summary === TUTORIAS_NAME); }
  count(method: string, pattern: RegExp) { return this.calls.filter((c) => c.method === method && pattern.test(c.url)).length; }
}

function memoryStore(): CalendarIdStore & { data: Record<string, string> } {
  const data: Record<string, string> = {};
  return { data, get: (a) => data[a] ?? null, set: (a, id) => { data[a] = id; }, clear: (a) => { delete data[a]; } };
}

const ME = 'yo@unal.edu.co';
const body = (id = 'ihts31') => ({
  id, summary: 'Tutoría: Cálculo', attendees: [{ email: 'otra@unal.edu.co' }],
  reminders: { useDefault: false, overrides: [{ method: 'popup', minutes: 60 }, { method: 'popup', minutes: 1440 }] },
});

describe('calendario Tutorias: buscar o crear', () => {
  let g: FakeGoogle;
  let store: ReturnType<typeof memoryStore>;
  beforeEach(() => { g = new FakeGoogle(); store = memoryStore(); });

  it('crea el calendario si no existe y guarda su id por cuenta', async () => {
    const id = await ensureTutoriasCalendar(g.http, store, ME);
    assert.equal(g.tutorias().length, 1);
    assert.equal(g.tutorias()[0].id, id);
    assert.equal(store.data[ME], id);
    const create = g.calls.find((c) => c.method === 'POST' && c.url.endsWith('/calendars'));
    assert.equal(create?.body?.summary, 'Tutorias');
    assert.equal(create?.body?.timeZone, 'America/Bogota');
  });

  it('busca por nombre antes de crear: si ya existe, lo reutiliza y no crea otro', async () => {
    g.calendars.push({ id: 'ya-existe', summary: 'Tutorias', accessRole: 'owner' });
    const id = await ensureTutoriasCalendar(g.http, store, ME);
    assert.equal(id, 'ya-existe');
    assert.equal(g.count('POST', /\/calendars$/), 0);
    assert.equal(store.data[ME], 'ya-existe');
  });

  it('con el id guardado no vuelve a listar ni a crear', async () => {
    const first = await ensureTutoriasCalendar(g.http, store, ME);
    g.calls.length = 0;
    assert.equal(await ensureTutoriasCalendar(g.http, store, ME), first);
    assert.equal(g.count('GET', /calendarList\?/), 0);
    assert.equal(g.count('POST', /\/calendars$/), 0);
    assert.equal(g.tutorias().length, 1);
  });

  it('si el id guardado se perdió, lo encuentra por nombre sin crear otro', async () => {
    const first = await ensureTutoriasCalendar(g.http, store, ME);
    delete store.data[ME];
    assert.equal(await ensureTutoriasCalendar(g.http, store, ME), first);
    assert.equal(g.tutorias().length, 1);
  });

  it('si borraron el calendario, deja de usar el id viejo y crea uno nuevo', async () => {
    const first = await ensureTutoriasCalendar(g.http, store, ME);
    g.calendars = g.calendars.filter((c) => c.id !== first);
    const second = await ensureTutoriasCalendar(g.http, store, ME);
    assert.notEqual(second, first);
    assert.equal(store.data[ME], second);
  });

  it('dos peticiones a la vez comparten un solo intento: un solo calendario', async () => {
    const [a, b, c] = await Promise.all([ensureTutoriasCalendar(g.http, store, ME), ensureTutoriasCalendar(g.http, store, ME),
      ensureTutoriasCalendar(g.http, store, ME.toUpperCase())]);
    assert.equal(a, b);
    assert.equal(b, c);
    assert.equal(g.tutorias().length, 1);
  });

  it('recorre todas las páginas de la lista antes de decidir que no existe', async () => {
    g.pageSize = 2;
    for (let i = 0; i < 5; i++) g.calendars.push({ id: `otro-${i}`, summary: `Otro ${i}`, accessRole: 'owner' });
    g.calendars.push({ id: 'al-final', summary: 'Tutorias', accessRole: 'owner' });
    assert.equal(await ensureTutoriasCalendar(g.http, store, ME), 'al-final');
    assert.equal(g.count('POST', /\/calendars$/), 0);
  });

  it('ignora mayúsculas y espacios, calendarios de solo lectura y borrados', async () => {
    g.calendars.push({ id: 'solo-lectura', summary: 'Tutorias', accessRole: 'reader' }, { id: 'borrado', summary: 'Tutorias', accessRole: 'owner', deleted: true },
      { id: 'bueno', summary: '  tutorias ', accessRole: 'owner' });
    assert.equal(await findTutoriasCalendar(g.http, store, ME), 'bueno');
  });

  it('con varios llamados Tutorias elige siempre el mismo: el propio, y el de menor id', async () => {
    g.calendars.push({ id: 'zzz', summary: 'Tutorias', accessRole: 'owner' }, { id: 'aaa', summary: 'Tutorias', accessRole: 'writer' },
      { id: 'bbb', summary: 'Tutorias', accessRole: 'owner' });
    assert.equal(await findTutoriasCalendar(g.http, store, ME), 'bbb');
  });

  it('cada cuenta guarda su propio id', async () => {
    const mine = await ensureTutoriasCalendar(g.http, store, ME);
    g.calendars = [{ id: 'primary', summary: 'otra', accessRole: 'owner' }];
    const theirs = await ensureTutoriasCalendar(g.http, store, 'otra@unal.edu.co');
    assert.notEqual(mine, theirs);
    assert.deepEqual(Object.keys(store.data).sort(), ['otra@unal.edu.co', ME]);
  });

  it('findTutoriasCalendar no crea nada', async () => {
    assert.equal(await findTutoriasCalendar(g.http, store, ME), null);
    assert.equal(g.count('POST', /\/calendars$/), 0);
  });

  it('un error de Google (permiso) se propaga con su estado', async () => {
    g.failNext = { match: /GET .*calendarList\?/, status: 403 };
    await assert.rejects(ensureTutoriasCalendar(g.http, store, ME), (e: unknown) => e instanceof CalendarApiError && e.status === 403);
    g.failNext = { match: /POST .*\/calendars$/, status: 403 };
    await assert.rejects(ensureTutoriasCalendar(g.http, store, ME), (e: unknown) => e instanceof CalendarApiError && e.status === 403);
    assert.equal(g.tutorias().length, 0);
  });
});

describe('calendario Tutorias: eventos', () => {
  let g: FakeGoogle;
  let cal: string;
  beforeEach(async () => {
    g = new FakeGoogle();
    cal = await ensureTutoriasCalendar(g.http, memoryStore(), ME);
  });

  it('crea el evento en Tutorias y no en el calendario principal', async () => {
    const r = await syncEvent(g.http, cal, 'ihts31', body());
    assert.equal(r.status, 'created');
    assert.ok(g.events[cal]['ihts31']);
    assert.deepEqual(Object.keys(g.events.primary), []);
    const post = g.calls.find((c) => c.method === 'POST' && c.url.includes(`/calendars/${encodeURIComponent(cal)}/events`));
    assert.match(post!.url, /sendUpdates=all/);
  });

  it('conserva invitados y recordatorios popup de 24 h y 1 h', async () => {
    await syncEvent(g.http, cal, 'ihts31', body());
    const saved = g.events[cal]['ihts31'] as unknown as ReturnType<typeof body>;
    assert.deepEqual(saved.attendees, [{ email: 'otra@unal.edu.co' }]);
    assert.deepEqual(saved.reminders.overrides.map((o) => [o.method, o.minutes]), [['popup', 60], ['popup', 1440]]);
  });

  it('resincronizar no duplica: actualiza el mismo evento', async () => {
    await syncEvent(g.http, cal, 'ihts31', body());
    const again = await syncEvent(g.http, cal, 'ihts31', { ...body(), summary: 'Tutoría: Cálculo II' });
    assert.equal(again.status, 'updated');
    assert.equal(Object.keys(g.events[cal]).length, 1);
    assert.equal(g.events[cal]['ihts31'].summary, 'Tutoría: Cálculo II');
  });

  it('un evento borrado (cancelled) se revive al resincronizar', async () => {
    await syncEvent(g.http, cal, 'ihts31', body());
    g.events[cal]['ihts31'].status = 'cancelled';
    const r = await syncEvent(g.http, cal, 'ihts31', body());
    assert.equal(r.status, 'updated');
    assert.equal(g.events[cal]['ihts31'].status, 'confirmed');
  });

  it('un evento propio que dejó la versión anterior en el principal se MUEVE a Tutorias, sin duplicar ni reinvitar', async () => {
    g.events.primary['ihts31'] = { id: 'ihts31', status: 'confirmed', organizer: { self: true }, attendees: [{ email: 'otra@unal.edu.co' }] };
    const r = await syncEvent(g.http, cal, 'ihts31', body());
    assert.equal(r.status, 'updated');
    assert.deepEqual(Object.keys(g.events.primary), []);
    assert.ok(g.events[cal]['ihts31']);
    assert.equal(g.count('POST', /\/move\?/), 1);
    assert.match(g.calls.find((c) => /\/move\?/.test(c.url))!.url, /sendUpdates=none/);
    assert.equal(g.calls.filter((c) => c.method === 'POST' && /\/events\?/.test(c.url)).length, 0); // no se creó otro
  });

  it('si el evento principal ya estaba cancelado, se crea normalmente en Tutorias', async () => {
    g.events.primary['ihts31'] = { id: 'ihts31', status: 'cancelled', organizer: { self: true } };
    assert.equal((await syncEvent(g.http, cal, 'ihts31', body())).status, 'created');
    assert.equal(g.count('POST', /\/move\?/), 0);
  });

  it('una invitación de otra persona se deja en el principal y la copia propia va SIN invitados ni avisos', async () => {
    g.events.primary['ihts31'] = { id: 'ihts31', status: 'confirmed', organizer: { self: false } };
    const r = await syncEvent(g.http, cal, 'ihts31', body());
    assert.equal(r.status, 'created');
    assert.ok(g.events.primary['ihts31']); // no se toca
    assert.equal('attendees' in g.events[cal]['ihts31'], false);
    const post = g.calls.find((c) => c.method === 'POST' && c.url.includes('/events?'));
    assert.match(post!.url, /sendUpdates=none/);
    assert.equal(post!.body && 'attendees' in post!.body, false);
  });

  it('quitar borra solo de Tutorias; borrar algo que ya no está también cuenta como hecho', async () => {
    g.events.primary['otro'] = { id: 'otro', status: 'confirmed', organizer: { self: true } };
    await syncEvent(g.http, cal, 'ihts31', body());
    assert.equal(await deleteEvent(g.http, cal, 'ihts31'), true);
    assert.equal(await deleteEvent(g.http, cal, 'ihts31'), true);
    assert.deepEqual(Object.keys(g.events[cal]), []);
    assert.ok(g.events.primary['otro']);
  });

  it('un fallo al borrar no se da por hecho', async () => {
    g.failNext = { match: /DELETE /, status: 500 };
    assert.equal(await deleteEvent(g.http, cal, 'ihts31'), false);
  });

  it('errores de Google al crear el evento llegan con su estado y no dejan eventos a medias', async () => {
    g.failNext = { match: /POST .*\/events\?/, status: 500 };
    await assert.rejects(syncEvent(g.http, cal, 'ihts31', body()), (e: unknown) => e instanceof CalendarApiError && e.status === 500);
    assert.deepEqual(Object.keys(g.events[cal]), []);
  });

  it('un 403 al leer el principal se propaga (no se asume que no hay nada)', async () => {
    g.failNext = { match: /GET .*calendars\/primary\/events/, status: 403 };
    await assert.rejects(syncEvent(g.http, cal, 'ihts31', body()), (e: unknown) => e instanceof CalendarApiError && e.status === 403);
  });

  it('los ids con caracteres especiales se codifican en la URL', async () => {
    await syncEvent(g.http, 'cal/../x@group', 'ihts31', body()).catch(() => undefined);
    assert.ok(g.calls.every((c) => !c.url.includes('/../')));
  });
});
