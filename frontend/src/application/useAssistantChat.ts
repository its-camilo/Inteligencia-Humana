import { useSyncExternalStore, useMemo, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { CHAT_STORAGE_KEY, type ChatState } from '@/domain/assistantChat';
import { useRepositories } from './RepositoriesContext';
import { createAssistantController, type AssistantController, type ChatStorage } from './assistantController';

/** localStorage del navegador. Si no está disponible (modo privado estricto), la conversación vive solo en memoria. */
const browserStorage: ChatStorage = {
  load: () => { try { return localStorage.getItem(CHAT_STORAGE_KEY); } catch { return null; } },
  save: (raw) => { try { localStorage.setItem(CHAT_STORAGE_KEY, raw); } catch { /* sin espacio o bloqueado */ } },
  remove: () => { try { localStorage.removeItem(CHAT_STORAGE_KEY); } catch { /* noop */ } },
};

const newId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;

/** Conversación del asistente: estado reactivo y controlador (acciones) listos para la pantalla. */
export function useAssistantChat(): { state: ChatState; controller: AssistantController } {
  const { assistant } = useRepositories();
  const navigate = useNavigate();
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;

  const controller = useMemo(() => createAssistantController({
    repo: assistant,
    storage: browserStorage,
    newId,
    // Enlaces internos (demo) con el router; enlaces externos (Wompi) con una navegación completa.
    redirect: (url) => {
      if (url.startsWith('/')) navigateRef.current(url);
      else window.location.assign(url);
    },
  }), [assistant]);

  const state = useSyncExternalStore(controller.subscribe, controller.getState, controller.getState);
  return { state, controller };
}
