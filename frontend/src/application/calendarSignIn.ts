/**
 * Recuerda si la cuenta que está en este navegador entró con Google. La sincronización con Google Calendar
 * solo corre en esas cuentas: el ingreso por correo (desarrollo) y el de administración no la activan.
 *
 * Se guarda el id de la cuenta, así una marca de otra persona no activa la sincronización. Al cerrar sesión se borra.
 */

/** Lo mínimo de localStorage que usa este módulo. */
export interface SignInStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export const GOOGLE_SIGN_IN_KEY = 'ih-signin-google-v1';
/** Preferencia de la versión anterior, con interruptor. Ya no existe: se borra al cerrar sesión. */
const LEGACY_AUTO_SYNC_PREFIX = 'ih-calendar-auto-v1:';

const browserStorage = (): SignInStorage | null => (typeof localStorage === 'undefined' ? null : localStorage);

/** Marca la cuenta que acaba de entrar. `null` quita la marca (ingreso por otro medio). */
export function markGoogleSignIn(accountId: string | null, storage: SignInStorage | null = browserStorage()): void {
  if (!storage) return;
  try {
    if (accountId) storage.setItem(GOOGLE_SIGN_IN_KEY, accountId);
    else storage.removeItem(GOOGLE_SIGN_IN_KEY);
  } catch { /* sin almacenamiento: la sincronización queda apagada en esta pestaña */ }
}

/** ¿Esta cuenta entró con Google en este navegador? */
export function isGoogleSignIn(accountId: string, storage: SignInStorage | null = browserStorage()): boolean {
  if (!storage || !accountId) return false;
  try { return storage.getItem(GOOGLE_SIGN_IN_KEY) === accountId; } catch { return false; }
}

/** Al cerrar sesión: quita la marca y la preferencia antigua de la cuenta que sale. */
export function forgetGoogleSignIn(accountId?: string, storage: SignInStorage | null = browserStorage()): void {
  if (!storage) return;
  try {
    storage.removeItem(GOOGLE_SIGN_IN_KEY);
    if (accountId) storage.removeItem(LEGACY_AUTO_SYNC_PREFIX + accountId);
  } catch { /* sin almacenamiento no hay nada que borrar */ }
}
