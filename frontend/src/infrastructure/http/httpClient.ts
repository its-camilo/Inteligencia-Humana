/**
 * Cliente HTTP mínimo para la API REST de Django (DRF + SimpleJWT).
 * - Convierte snake_case (Django) <-> camelCase (TS) en un solo lugar.
 * - Adjunta el access token y lo renueva una vez si expira (401).
 */
import { DomainError } from '@/domain/rules';

const ACCESS = 'ih-access';
const REFRESH = 'ih-refresh';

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

  async function request<T>(method: string, path: string, body?: unknown, retry = true): Promise<T> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (tokens.access) headers.Authorization = `Bearer ${tokens.access}`;
    const res = await fetch(`${baseUrl}${path}`, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(mapKeys(body, snake)),
    });
    if (res.status === 401 && retry && (await refreshAccess())) return request<T>(method, path, body, false);
    if (res.status === 204) return undefined as T;
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      // Formato de error del backend (backend/config/errors.py): { code, detail }
      const err = data as { code?: string; detail?: string };
      throw new DomainError(err.code ?? `HTTP_${res.status}`, err.detail ?? 'No pudimos completar la acción. Intenta de nuevo.');
    }
    return mapKeys(data, camel) as T;
  }

  return {
    get: <T,>(p: string) => request<T>('GET', p),
    post: <T,>(p: string, b?: unknown) => request<T>('POST', p, b),
    patch: <T,>(p: string, b?: unknown) => request<T>('PATCH', p, b),
    put: <T,>(p: string, b?: unknown) => request<T>('PUT', p, b),
    delete: <T,>(p: string) => request<T>('DELETE', p),
  };
}

export type HttpClient = ReturnType<typeof createHttpClient>;
