import { useEffect, useReducer } from 'react';
import { useRepositories } from './RepositoriesContext';
import { DomainError } from '@/domain/rules';

/**
 * Estado de la conexión con Google Calendar de una cuenta, para mostrarlo en Mis tutorías (issue #93, punto 7).
 * Se vuelve a leer cuando el calendario avisa un cambio (rechazo o reconexión).
 */
export function useCalendarCredential(email: string) {
  const { calendar } = useRepositories();
  const [, bump] = useReducer((n: number) => n + 1, 0);
  useEffect(() => calendar.onChange(bump), [calendar]);
  return {
    enabled: calendar.enabled,
    broken: calendar.enabled && calendar.credentialBroken(email),
    connected: calendar.enabled && calendar.hasAccess(email),
    /** Pide de nuevo el permiso de Google. Debe llamarse desde un clic (abre la ventana de Google). */
    reconnect: async (): Promise<string | null> => {
      try {
        await calendar.connect(email);
        return null;
      } catch (e) {
        return e instanceof DomainError ? e.message : 'No pudimos reconectar Google Calendar. Intenta de nuevo.';
      }
    },
  };
}
