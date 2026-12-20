/**
 * Cliente HTTP mínimo para la API REST de Django (DRF + SimpleJWT).
 * - Convierte snake_case (Django) <-> camelCase (TS) en un solo lugar.
 * - Adjunta el access token y lo renueva una vez si expira (401).
 */
import { DomainError } from '@/domain/rules';

const ACCESS = 'ih-access';
const REFRESH = 'ih-refresh';

const NETWORK_MESSAGE = 'No pudimos conectarnos con el servidor. Revisa tu conexión e intenta de nuevo.';
const SERVER_MESSAGE = 'El servidor tuvo un problema. Intenta de nuevo en un momento.';

const camel = (s: string) => s.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase());
export const snake = (s: string) => s.replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`);

function mapKeys(value: unknown, fn: (k: string) => string): unknown {
  if (Array.isArray(value)) return value.map((v) => mapKeys(v, fn));
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [fn(k), mapKeys(v, fn)]));
  }
  return value;
}

export const tokens = {
  get access() { try { return localStorage.getItem(ACCESS); } catch { return null; } },
  get refresh() { try { return localStorage.getItem(REFRESH); } catch { return null; } },
  set(access: string, refresh?: string) {
    try {
      localStorage.setItem(ACCESS, access);
      if (refresh) localStorage.setItem(REFRESH, refresh);
    } catch { /* noop */ }
  },
  clear() { try { localStorage.removeItem(ACCESS); localStorage.removeItem(REFRESH); } catch { /* noop */ } },
};

export function createHttpClient(baseUrl: string) {
  async function refreshAccess(): Promise<boolean> {
    if (!tokens.refresh) return false;
    const res = await fetch(`${baseUrl}/auth/token/refresh/`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh: tokens.refresh }),
    });
    if (!res.ok) { tokens.clear(); return false; }
    const data = (await res.json()) as { access: string };
    tokens.set(data.access);
    return true;
  }

  /**
   * Una petición con el token. Si el access expiró (401), lo renueva una vez y repite.
   * Un cuerpo `FormData` (subida de archivos) va tal cual: el navegador pone su Content-Type con el límite.
   */
  async function send(method: string, path: string, body?: unknown, retry = true): Promise<Response> {
    const isForm = body instanceof FormData;
    const headers: Record<string, string> = isForm ? {} : { 'Content-Type': 'application/json' };
    if (tokens.access) headers.Authorization = `Bearer ${tokens.access}`;
    const payload = body === undefined ? undefined : isForm ? body : JSON.stringify(mapKeys(body, snake));
    let res: Response;
    try {
      res = await fetch(`${baseUrl}${path}`, { method, headers, body: payload });
    } catch {
      // Sin red, servidor caído o bloqueo del navegador: fetch no da una respuesta que leer.
      throw new DomainError('NETWORK', NETWORK_MESSAGE);
    }
    if (res.status === 401 && retry && (await refreshAccess().catch(() => false))) return send(method, path, body, false);
    return res;
  }

  /** Error del backend ({ code, detail }, ver backend/config/errors.py) con un texto claro si no trae detalle. */
  async function failure(res: Response, fallback: string): Promise<DomainError> {
    const err = (await res.json().catch(() => ({}))) as { code?: string; detail?: string };
    const detail = err.detail ?? (res.status >= 500 ? SERVER_MESSAGE : fallback);
    // Un 404 sin código propio es "no existe" (backends anteriores respondían code "ERROR"):
    // las páginas lo tratan distinto de un fallo de red o del servidor.
    const generic = !err.code || err.code === 'ERROR';
    const code = res.status === 404 && generic ? 'NOT_FOUND' : err.code ?? `HTTP_${res.status}`;
    return new DomainError(code, detail);
  }

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const res = await send(method, path, body);
    if (res.status === 204) return undefined as T;
    if (!res.ok) throw await failure(res, 'No pudimos completar la acción. Intenta de nuevo.');
    const data = await res.json().catch(() => ({}));
    return mapKeys(data, camel) as T;
  }

  /** Archivo binario (por ejemplo, una evidencia de pago). Va con el token: no es un enlace público. */
  async function blob(path: string): Promise<Blob> {
    const res = await send('GET', path);
    if (!res.ok) throw await failure(res, 'No pudimos descargar el archivo.');
    return res.blob();
  }

  return {
    get: <T,>(p: string) => request<T>('GET', p),
    post: <T,>(p: string, b?: unknown) => request<T>('POST', p, b),
    patch: <T,>(p: string, b?: unknown) => request<T>('PATCH', p, b),
    put: <T,>(p: string, b?: unknown) => request<T>('PUT', p, b),
    delete: <T,>(p: string) => request<T>('DELETE', p),
    /** Envía un formulario multipart (archivos). */
    upload: <T,>(p: string, form: FormData) => request<T>('POST', p, form),
    blob,
  };
}
