import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { Account } from '@/domain/types';
import type { SignInResult, SignUpInput } from '@/domain/ports';
import { clearStoredChats } from '@/domain/assistantChat';
import { useRepositories } from './RepositoriesContext';

/** Datos de Google de alguien que entra por primera vez y aún no acepta el tratamiento de datos. */
export type PendingSignUp = Extract<SignInResult, { status: 'needs-sign-up' }>;

interface SessionState {
  account: Account | null;
  loading: boolean;
  pendingSignUp: PendingSignUp | null;
  signInWithGoogle(credential: string): Promise<SignInResult>;
  /** Solo si el adaptador lo ofrece (desarrollo). */
  emailSignIn: ((email: string) => Promise<SignInResult>) | null;
  completeSignUp(input: Omit<SignUpInput, 'signUpToken'>): Promise<Account>;
  /** Solo con el servidor real: ingreso de administración con usuario y contraseña. */
  adminSignIn: ((username: string, password: string) => Promise<SignInResult>) | null;
  logout(): Promise<void>;
  /** Reemplaza la cuenta en memoria tras editar perfil o rol. */
  setAccount(a: Account): void;
}

const Ctx = createContext<SessionState | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const { auth, calendar } = useRepositories();
  const [account, setAccount] = useState<Account | null>(null);
  const [pendingSignUp, setPending] = useState<PendingSignUp | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    // Si la sesión no se puede leer, se entra como visitante: la página no se queda en "Cargando…".
    auth.currentAccount()
      .catch(() => null)
      .then((a) => { if (alive) { setAccount(a); setLoading(false); } });
    return () => { alive = false; };
  }, [auth]);

  const applySignIn = useCallback((r: SignInResult) => {
    if (r.status === 'signed-in') { setAccount(r.account); setPending(null); } else setPending(r);
    return r;
  }, []);

  const signInWithGoogle = useCallback(
    async (credential: string) => applySignIn(await auth.signInWithGoogle(credential)), [auth, applySignIn]);

  const emailSignIn = useMemo(() => {
    const fn = auth.emailSignIn?.bind(auth);
    return fn ? async (email: string) => applySignIn(await fn(email)) : null;
  }, [auth, applySignIn]);

  const completeSignUp = useCallback(async (input: Omit<SignUpInput, 'signUpToken'>) => {
    if (!pendingSignUp) throw new Error('Vuelve a ingresar para crear tu cuenta.');
    const a = await auth.completeSignUp({ ...input, signUpToken: pendingSignUp.signUpToken });
    setAccount(a); setPending(null);
    return a;
  }, [auth, pendingSignUp]);

  const adminSignIn = useMemo(() => {
    const fn = auth.adminSignIn?.bind(auth);
    return fn ? async (username: string, password: string) => applySignIn(await fn(username, password)) : null;
  }, [auth, applySignIn]);

  /**
   * Cerrar sesión deja el equipo limpio: quita el permiso de Google Calendar de este navegador y borra las
   * conversaciones del asistente guardadas aquí. Las marcas de calendario quedan por cuenta, sin mezclarse.
   */
  const logout = useCallback(async () => {
    await auth.logout();
    calendar.forgetAccess();
    try { clearStoredChats(window.localStorage); } catch { /* sin almacenamiento no hay nada que borrar */ }
    setAccount(null);
    setPending(null);
  }, [auth, calendar]);

  const value = useMemo(() => ({
    account, loading, pendingSignUp, signInWithGoogle, emailSignIn, completeSignUp, adminSignIn, logout, setAccount,
  }), [account, loading, pendingSignUp, signInWithGoogle, emailSignIn, completeSignUp, adminSignIn, logout]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): SessionState {
  const s = useContext(Ctx);
  if (!s) throw new Error('useSession debe usarse dentro de <SessionProvider>.');
  return s;
}
