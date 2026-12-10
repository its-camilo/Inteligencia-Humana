import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError } from '../api/ApiError';
import { onSessionExpired } from '../api/client';
import { getMe, signInWithGoogle } from '../api/endpoints';
import { tokenStore } from '../api/tokenStore';
import type { Account } from '../api/types';
import { requestGoogleIdToken, signOutOfGoogle } from './googleSignIn';

export type AuthState =
  | { status: 'loading' }
  | { status: 'signed-out' }
  | { status: 'signed-in'; account: Account };

interface AuthValue {
  state: AuthState;
  /** Devuelve false si la persona cancela el selector de Google. Lanza ApiError si algo falla. */
  signIn(): Promise<boolean>;
  signOut(): Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' });

  // Al arrancar, si hay tokens guardados, se confirma la sesión pidiendo la cuenta propia.
  useEffect(() => {
    let active = true;
    (async () => {
      const { access } = await tokenStore.read();
      if (!access) {
        if (active) setState({ status: 'signed-out' });
        return;
      }
      try {
        const account = await getMe();
        if (active) setState({ status: 'signed-in', account });
      } catch {
        if (active) setState({ status: 'signed-out' });
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  // Si el refresh token venció en cualquier pantalla, la sesión termina aquí.
  useEffect(() => onSessionExpired(() => setState({ status: 'signed-out' })), []);

  const signIn = useCallback(async (): Promise<boolean> => {
    const credential = await requestGoogleIdToken();
    if (!credential) return false;
    const outcome = await signInWithGoogle(credential);
    if (outcome === 'sign-up-required') {
      throw new ApiError(
        'SIGN_UP_REQUIRED',
        'Esta cuenta todavía no tiene perfil en la app. Complétalo en la versión web y vuelve a entrar.',
      );
    }
    const account = await getMe();
    setState({ status: 'signed-in', account });
    return true;
  }, []);

  const signOut = useCallback(async (): Promise<void> => {
    await tokenStore.clear();
    await signOutOfGoogle();
    setState({ status: 'signed-out' });
  }, []);

  const value = useMemo(() => ({ state, signIn, signOut }), [state, signIn, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth debe usarse dentro de AuthProvider.');
  return value;
}
