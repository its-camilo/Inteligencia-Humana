/**
 * Permiso de Google Calendar y marcas de sincronización, ligados a cada cuenta.
 *
 * - El token de acceso pertenece a UNA cuenta: nunca se usa para otra. Al cerrar sesión se olvida.
 * - Las marcas (qué tutoría ya está en el calendario) se guardan por cuenta: en un navegador compartido,
 *   lo que sincronizó una cuenta no hace creer a otra que ya tiene su evento.
 *
 * Sin imports ni acceso a `window`: el almacenamiento se inyecta, así se prueba con `npm test`.
 */

/** Lo mínimo de localStorage que usa este módulo. */
export interface KeyValueStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/** Clave de la cuenta: el correo institucional, sin mayúsculas ni espacios. */
export function accountKey(account: string): string {
  return (account ?? '').trim().toLowerCase();
}

/** Versión 3: marcas por cuenta. Las de versiones anteriores eran globales y no se sabe de quién eran. */
export const SYNCED_MARKS_KEY = 'ih-calendar-synced-v3';

/** Marcas de tutorías sincronizadas, separadas por cuenta: { cuenta: { tutoriaId: enlace } }. */
export function createSyncedMarks(storage: KeyValueStorage, key = SYNCED_MARKS_KEY) {
  const readAll = (): Record<string, Record<string, string>> => {
    try {
      const parsed = JSON.parse(storage.getItem(key) ?? '{}') as unknown;
      return parsed && typeof parsed === 'object' ? (parsed as Record<string, Record<string, string>>) : {};
    } catch {
      return {};
    }
  };
  const writeAll = (all: Record<string, Record<string, string>>) => {
    try { storage.setItem(key, JSON.stringify(all)); } catch { /* sin espacio: la marca se pierde y se vuelve a intentar */ }
  };

  return {
    /** Enlace del evento si esta cuenta ya lo sincronizó desde este navegador. */
    link(account: string, sessionId: string): string | null {
      return readAll()[accountKey(account)]?.[sessionId] ?? null;
    },
    save(account: string, sessionId: string, link: string): void {
      const all = readAll();
      const mine = accountKey(account);
      all[mine] = { ...(all[mine] ?? {}), [sessionId]: link };
      writeAll(all);
    },
    drop(account: string, sessionId: string): void {
      const all = readAll();
      const mine = accountKey(account);
      if (!all[mine] || !(sessionId in all[mine])) return;
      delete all[mine][sessionId];
      if (!Object.keys(all[mine]).length) delete all[mine];
      writeAll(all);
    },
  };
}

export interface AccessToken {
  value: string;
  expiresAt: number;
}

/**
 * Token de Google Calendar de UNA cuenta, solo en memoria de la pestaña.
 * Pedir el token de otra cuenta no reutiliza el anterior.
 */
export function createTokenVault() {
  let current: { account: string; token: AccessToken } | null = null;
  return {
    /** Token vigente (con 30 s de margen) de esta cuenta, o null. */
    get(account: string, now: number): string | null {
      const mine = accountKey(account);
      if (!current || current.account !== mine) return null;
      return current.token.expiresAt > now + 30_000 ? current.token.value : null;
    },
    set(account: string, token: AccessToken): void {
      current = { account: accountKey(account), token };
    },
    /** Quita el token de la cuenta indicada, o cualquiera si no se indica. */
    clear(account?: string): void {
      if (account === undefined || current?.account === accountKey(account)) current = null;
    },
  };
}
