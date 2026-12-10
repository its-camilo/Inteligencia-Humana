import { env } from '../config/env';
import { ApiError } from './ApiError';
import { tokenStore } from './tokenStore';

/** El plan gratuito de Render puede tardar en despertar: se da margen antes de cortar. */
const TIMEOUT_MS = 60_000;
const FALLBACK_MESSAGE = 'No pudimos completar la acción. Intenta de nuevo.';

const toCamel = (s: string) => s.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase());
const toSnake = (s: string) => s.replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`);

/** Convierte las claves de objetos anidados. Django usa snake_case y la app usa camelCase. */
function mapKeys(value: unknown, fn: (key: string) => string): unknown {
  if (Array.isArray(value)) return value.map((item) => mapKeys(item, fn));
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [fn(k), mapKeys(v, fn)]));
  }
  return value;
}

type SessionListener = () => void;
const sessionListeners = new Set<SessionListener>();

/** Avisa cuando la sesión ya no se puede renovar (el usuario debe volver a entrar). */
export function onSessionExpired(listener: SessionListener): () => void {
  sessionListeners.add(listener);
  return () => {
    sessionListeners.delete(listener);
  };
}

// Varias peticiones pueden recibir 401 a la vez. Todas esperan el mismo refresh.
let pendingRefresh: Promise<boolean> | null = null;

async function renewAccessToken(): Promise<boolean> {
  const { refresh } = await tokenStore.read();
  const res = refresh
    ? await fetch(`${env.apiUrl}/auth/token/refresh/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh }),
      })
    : null;
  if (!res?.ok) {
    await tokenStore.clear();
    sessionListeners.forEach((listener) => listener());
    return false;
  }
  const data = (await res.json()) as { access: string };
  await tokenStore.save(data.access);
  return true;
}

function refreshOnce(): Promise<boolean> {
  pendingRefresh ??= renewAccessToken().finally(() => {
    pendingRefresh = null;
  });
  return pendingRefresh;
}

async function send(method: string, path: string, body: unknown, retry: boolean): Promise<Response> {
  const { access } = await tokenStore.read();
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (access) headers.Authorization = `Bearer ${access}`;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(`${env.apiUrl}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(mapKeys(body, toSnake)),
      signal: controller.signal,
    });
    if (res.status === 401 && retry && access && (await refreshOnce())) {
      return send(method, path, body, false);
    }
    return res;
  } catch {
    throw new ApiError('NETWORK', 'No pudimos conectar con el servidor. Revisa tu conexión e intenta de nuevo.');
  } finally {
    clearTimeout(timer);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await send(method, path, body, true);
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // Formato de error del backend: { code, detail }. `detail` ya es texto para mostrar.
    const err = data as { code?: string; detail?: string };
    throw new ApiError(err.code ?? `HTTP_${res.status}`, err.detail ?? FALLBACK_MESSAGE);
  }
  return mapKeys(data, toCamel) as T;
}

/**
 * Cliente de la API REST de Django. Las rutas empiezan con "/" y no incluyen "/api",
 * porque la URL base ya lo trae (EXPO_PUBLIC_API_URL).
 */
export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
};
