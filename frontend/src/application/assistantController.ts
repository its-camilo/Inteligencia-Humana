/**
 * Controlador del chat del asistente. Une el estado de `domain/assistantChat` con el repositorio.
 *
 * Reglas que cumple:
 * - Una tarjeta solo se confirma desde estado `open`; un segundo clic no llama al servidor otra vez.
 * - Cancelar cierra la tarjeta en el acto y avisa al servidor; nunca llama a `confirm`.
 * - Una tarjeta de pago no cobra aquí: si el servidor devuelve enlace de Wompi, se navega a él.
 * - Eliminar el historial borra el estado guardado y las propuestas pendientes en el servidor.
 */
import type { AssistantRepository } from '@/domain/ports';
import type { AssistantOption } from '@/domain/assistant';
import {
  applyReply, appendError, appendUser, cancelCardLocally, cardItem, clearChat, closeCard,
  finishCard, markOptionsUsed, parseChat, reopenCard, serializeChat, startConfirming, type ChatState,
} from '../domain/assistantChat.ts';

/** Errores que significan que la tarjeta ya no se puede hacer: se cierra en vez de reintentar. */
const CLOSING_CODES = new Set(['EXPIRED', 'CANCELLED', 'NOT_FOUND', 'STATE']);
export const MAX_MESSAGE = 300;

export interface ChatStorage {
  load(): string | null;
  save(raw: string): void;
  remove(): void;
}

export interface AssistantControllerDeps {
  repo: Pick<AssistantRepository, 'message' | 'confirm' | 'cancel' | 'clearHistory'>;
  storage: ChatStorage;
  /** Navega al checkout de Wompi. En el navegador es `window.location.assign`. */
  redirect: (url: string) => void;
  newId: () => string;
}

export interface AssistantController {
  getState(): ChatState;
  subscribe(listener: () => void): () => void;
  send(text: string): Promise<void>;
  pick(itemId: string, option: AssistantOption): Promise<void>;
  confirm(cardItemId: string): Promise<void>;
  cancel(cardItemId: string): Promise<void>;
  clear(): Promise<void>;
}

const errorText = (e: unknown): { code: string; text: string } => {
  const err = e as { code?: unknown; message?: unknown };
  return {
    code: typeof err?.code === 'string' ? err.code : '',
    text: typeof err?.message === 'string' && err.message ? err.message : 'No pudimos completar la acción. Intenta de nuevo.',
  };
};

export function createAssistantController(deps: AssistantControllerDeps): AssistantController {
  let state: ChatState = parseChat(deps.storage.load());
  const listeners = new Set<() => void>();

  const commit = (next: ChatState) => {
    state = next;
    deps.storage.save(serializeChat(state));
    listeners.forEach((l) => l());
  };

  /** Pide la respuesta al servidor y la agrega. Un error se muestra como mensaje del asistente. */
  const ask = async (text: string, pick?: string) => {
    try {
      const reply = await deps.repo.message({ text, draftToken: state.draftToken, pick: pick ?? null });
      commit(applyReply(state, reply, deps.newId()));
    } catch (e) {
      const { text: message } = errorText(e);
      commit(appendError(state, deps.newId(), message));
    }
  };

  const controller: AssistantController = {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },

    async send(raw) {
      const text = raw.trim().slice(0, MAX_MESSAGE);
      if (!text) return;
      commit(appendUser(state, deps.newId(), text));
      await ask(text);
    },

    async pick(itemId, option) {
      commit(appendUser(markOptionsUsed(state, itemId), deps.newId(), option.label));
      await ask(option.label, option.pick);
    },

    async confirm(cardItemId) {
      const item = cardItem(state, cardItemId);
      if (!item || item.state !== 'open') return;  // ya confirmada, cancelada o en curso: nada que hacer
      commit(startConfirming(state, cardItemId));
      try {
        const outcome = await deps.repo.confirm(item.card.id);
        commit(finishCard(state, cardItemId, outcome));
        if (outcome.type === 'checkout') deps.redirect(outcome.checkoutUrl);
      } catch (e) {
        const { code, text } = errorText(e);
        commit(CLOSING_CODES.has(code) ? closeCard(state, cardItemId, text) : reopenCard(state, cardItemId, text));
      }
    },

    async cancel(cardItemId) {
      const item = cardItem(state, cardItemId);
      if (!item || item.state !== 'open') return;
      commit(cancelCardLocally(state, cardItemId));
      // Avisar al servidor es best effort: la tarjeta ya quedó cerrada aquí y nunca se confirma.
      await deps.repo.cancel(item.card.id).catch(() => undefined);
    },

    async clear() {
      state = clearChat();
      deps.storage.remove();
      listeners.forEach((l) => l());
      await deps.repo.clearHistory().catch(() => undefined);
    },
  };
  return controller;
}
