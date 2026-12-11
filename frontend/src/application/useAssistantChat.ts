import { useSyncExternalStore, useMemo, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { chatStorageKey, type ChatState } from '@/domain/assistantChat';
import { useRepositories } from './RepositoriesContext';
import { useSession } from './SessionContext';
import { createAssistantController, type AssistantController, type ChatStorage } from './assistantController';

/**
 * localStorage del navegador, con la clave de la cuenta. Si no está disponible (modo privado estricto),
 * la conversación vive solo en memoria.
 */
function browserStorage(accountId: string): ChatStorage {
  const key = chatStorageKey(accountId);
  return {
    load: () => { try { return localStorage.getItem(key); } catch { return null; } },
    save: (raw) => { try { localStorage.setItem(key, raw); } catch { /* sin espacio o bloqueado */ } },
    remove: () => { try { localStorage.removeItem(key); } catch { /* noop */ } },
  };
}

/** Sin sesión no se guarda nada: la conversación de un visitante no sobrevive en el equipo. */
const memoryStorage: ChatStorage = { load: () => null, save: () => undefined, remove: () => undefined };

const newId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;

/** Conversación del asistente: estado reactivo y controlador (acciones) listos para la pantalla. */
export function useAssistantChat(): { state: ChatState; controller: AssistantController } {
  const { assistant } = useRepositories();
  const { account } = useSession();
  const navigate = useNavigate();
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;
  const accountId = account?.id ?? null;

  // Un controlador por cuenta: al cambiar de persona, la conversación que se muestra es la suya.
  const controller = useMemo(() => createAssistantController({
    repo: assistant,
    storage: accountId ? browserStorage(accountId) : memoryStorage,
    newId,
    // Enlaces internos (demo) con el router; enlaces externos (Wompi) con una navegación completa.
    redirect: (url) => {
      if (url.startsWith('/')) navigateRef.current(url);
      else window.location.assign(url);
    },
  }), [assistant, accountId]);

  const state = useSyncExternalStore(controller.subscribe, controller.getState, controller.getState);
  return { state, controller };
}
