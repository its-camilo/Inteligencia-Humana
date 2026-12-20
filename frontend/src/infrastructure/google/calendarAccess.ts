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

  const decode = (raw: string): { link: string; startsAt?: string } => {
    if (raw.startsWith('{')) {
      try {
        const parsed = JSON.parse(raw) as { l?: string; s?: string };
        if (parsed.l) return { link: parsed.l, startsAt: parsed.s };
      } catch { /* formato antiguo */ }
    }
    return { link: raw };
  };

  return {
    /** Enlace del evento si esta cuenta ya lo sincronizó desde este navegador. */
    link(account: string, sessionId: string): string | null {
      const raw = readAll()[accountKey(account)]?.[sessionId];
      return raw ? decode(raw).link : null;
    },
    /** Tutorías sincronizadas por esta cuenta en este navegador. */
    sessionIds(account: string): string[] {
      return Object.keys(readAll()[accountKey(account)] ?? {});
    },
    /** Hora de inicio con la que se sincronizó por última vez (si se guardó). */
    startsAt(account: string, sessionId: string): string | null {
      const raw = readAll()[accountKey(account)]?.[sessionId];
      return raw ? decode(raw).startsAt ?? null : null;
    },
    save(account: string, sessionId: string, link: string, startsAt?: string): void {
      const all = readAll();
      const mine = accountKey(account);
      const value = startsAt ? JSON.stringify({ l: link, s: startsAt }) : link;
      all[mine] = { ...(all[mine] ?? {}), [sessionId]: value };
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

/** Clave de las cuentas cuyo permiso de Google Calendar rechazó la API (issue #93, punto 7). */
export const CREDENTIAL_ERROR_KEY = 'ih-calendar-credential-error-v1';

/**
 * Cuentas a las que Google rechazó el permiso (token revocado o vencido). Se guarda por cuenta en el navegador,
 * así Mis tutorías lo puede mostrar aunque la sincronización no corra en ese momento. Se quita al reconectar o
 * cuando una sincronización vuelve a funcionar.
 */
export function createCredentialStore(storage: KeyValueStorage, key = CREDENTIAL_ERROR_KEY) {
  const readAll = (): Record<string, string> => {
    try {
      const parsed = JSON.parse(storage.getItem(key) ?? '{}') as unknown;
      return parsed && typeof parsed === 'object' ? (parsed as Record<string, string>) : {};
    } catch {
      return {};
    }
  };
  const writeAll = (all: Record<string, string>) => {
    try { storage.setItem(key, JSON.stringify(all)); } catch { /* sin espacio: el aviso no se guarda */ }
  };
  return {
    /** ¿Google rechazó el permiso de esta cuenta y todavía no se reconectó? */
    isBroken(account: string): boolean {
      return accountKey(account) in readAll();
    },
    /** Marca la cuenta. `at` es la hora del rechazo (ISO), solo informativa. */
    markBroken(account: string, at: string): void {
      writeAll({ ...readAll(), [accountKey(account)]: at });
    },
    clear(account: string): void {
      const all = readAll();
      const mine = accountKey(account);
      if (!(mine in all)) return;
      delete all[mine];
      writeAll(all);
    },
  };
}

/**
 * Qué cambia en la credencial tras una llamada a Google Calendar. Un 401 o un 403 quiere decir que Google rechazó el
 * permiso (revocado o vencido): se marca la cuenta. Un éxito quita una marca anterior. Otros errores (red, 5xx,
 * 404) no dicen nada del permiso y no cambian nada. Devuelve si hubo cambio, para avisar a quien escucha.
 */
export function recordCalendarOutcome(
  store: ReturnType<typeof createCredentialStore>,
  account: string,
  outcome: { ok: true } | { ok: false; status: number },
  at: string,
): 'marked' | 'cleared' | 'unchanged' {
  if (!outcome.ok) {
    if ((outcome.status === 401 || outcome.status === 403) && !store.isBroken(account)) {
      store.markBroken(account, at);
      return 'marked';
    }
    return 'unchanged';
  }
  if (store.isBroken(account)) {
    store.clear(account);
    return 'cleared';
  }
  return 'unchanged';
}
