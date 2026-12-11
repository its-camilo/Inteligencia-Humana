/**
 * Estado de la conversación con el asistente: mensajes, tarjetas y el borrador pendiente.
 *
 * Es lógica pura (sin React ni localStorage) para poder probarla. Se guarda completa en el navegador:
 * una sola conversación por persona en este equipo.
 */
import type { AssistantCard, AssistantOption, AssistantReply, ConfirmOutcome } from './assistant';
import type { AssistantResult } from './types';

/** Prefijo de la conversación guardada en el navegador. Cada cuenta tiene la suya: ver `chatStorageKey`. */
export const CHAT_STORAGE_KEY = 'ih-assistant-chat-v1';
export const MAX_ITEMS = 200;

/** Estado de una tarjeta en la conversación. Una tarjeta solo se confirma una vez. */
export type CardState = 'open' | 'confirming' | 'done' | 'cancelled';

export type ChatItem =
  | { id: string; kind: 'user'; text: string }
  | { id: string; kind: 'bot'; text: string; tone: 'info' | 'error' }
  | { id: string; kind: 'search'; result: AssistantResult }
  | { id: string; kind: 'options'; text: string; options: AssistantOption[]; used: boolean }
  | { id: string; kind: 'card'; card: AssistantCard; state: CardState; note: string; result?: string; checkoutUrl?: string };

export interface ChatState {
  items: ChatItem[];
  /** Borrador a medias (\"¿a qué hora?\"). Lo devuelve el servidor y se envía con la siguiente frase. */
  draftToken: string | null;
}

export const emptyChat = (): ChatState => ({ items: [], draftToken: null });

const append = (state: ChatState, item: ChatItem): ChatState => {
  const items = [...state.items, item];
  return { ...state, items: items.length > MAX_ITEMS ? items.slice(items.length - MAX_ITEMS) : items };
};

export function appendUser(state: ChatState, id: string, text: string): ChatState {
  return append(state, { id, kind: 'user', text });
}

export function appendError(state: ChatState, id: string, text: string): ChatState {
  return append({ ...state, draftToken: null }, { id, kind: 'bot', text, tone: 'error' });
}

/** Agrega la respuesta del servidor. Solo `clarify` y `options` dejan un borrador pendiente. */
export function applyReply(state: ChatState, reply: AssistantReply, id: string): ChatState {
  switch (reply.type) {
    case 'message':
      return append({ ...state, draftToken: null }, { id, kind: 'bot', text: reply.message, tone: reply.tone ?? 'info' });
    case 'search':
      return append({ ...state, draftToken: null }, { id, kind: 'search', result: reply });
    case 'clarify':
      return append({ ...state, draftToken: reply.draftToken }, { id, kind: 'bot', text: reply.message, tone: 'info' });
    case 'options':
      return append({ ...state, draftToken: reply.draftToken },
        { id, kind: 'options', text: reply.message, options: reply.options, used: false });
    case 'proposal':
      return append({ ...state, draftToken: null }, { id, kind: 'card', card: reply.card, state: 'open', note: '' });
  }
}

/** Marca las opciones de un mensaje como usadas (ya no se muestran los botones). */
export function markOptionsUsed(state: ChatState, itemId: string): ChatState {
  return {
    ...state,
    items: state.items.map((item) => (item.id === itemId && item.kind === 'options' ? { ...item, used: true } : item)),
  };
}

const updateCard = (state: ChatState, cardItemId: string, patch: (
  item: Extract<ChatItem, { kind: 'card' }>) => Partial<Extract<ChatItem, { kind: 'card' }>>): ChatState => ({
  ...state,
  items: state.items.map((item) => (item.id === cardItemId && item.kind === 'card' ? { ...item, ...patch(item) } : item)),
});

export function cardItem(state: ChatState, cardItemId: string): Extract<ChatItem, { kind: 'card' }> | undefined {
  const item = state.items.find((i) => i.id === cardItemId);
  return item?.kind === 'card' ? item : undefined;
}

export const startConfirming = (state: ChatState, cardItemId: string): ChatState =>
  updateCard(state, cardItemId, () => ({ state: 'confirming', note: '' }));

export const reopenCard = (state: ChatState, cardItemId: string, note: string): ChatState =>
  updateCard(state, cardItemId, () => ({ state: 'open', note }));

export const closeCard = (state: ChatState, cardItemId: string, note: string): ChatState =>
  updateCard(state, cardItemId, () => ({ state: 'cancelled', note }));

export const finishCard = (state: ChatState, cardItemId: string, outcome: ConfirmOutcome): ChatState =>
  updateCard(state, cardItemId, () => (outcome.type === 'checkout'
    ? { state: 'done', result: outcome.message, checkoutUrl: outcome.checkoutUrl, note: '' }
    : { state: 'done', result: outcome.message, note: '' }));

/** Cancelar la tarjeta: queda cerrada y no se puede confirmar después. */
export const cancelCardLocally = (state: ChatState, cardItemId: string): ChatState => {
  const item = cardItem(state, cardItemId);
  if (!item || item.state !== 'open') return state;
  return updateCard(state, cardItemId, () => ({ state: 'cancelled', note: 'Cancelada. No se cambió nada.' }));
};

export const clearChat = (): ChatState => emptyChat();

/** Clave de la conversación de una cuenta: en un equipo compartido, cada persona ve solo la suya. */
export const chatStorageKey = (accountId: string): string => `${CHAT_STORAGE_KEY}:${accountId}`;

/** Lo mínimo de localStorage que se necesita para borrar: se puede enumerar y borrar claves. */
export interface EnumerableStorage {
  readonly length: number;
  key(index: number): string | null;
  removeItem(key: string): void;
}

/**
 * Borra todas las conversaciones del asistente guardadas en este navegador (de cualquier cuenta y la
 * versión sin cuenta). Se llama al cerrar sesión. Devuelve cuántas borró.
 */
export function clearStoredChats(storage: EnumerableStorage): number {
  const doomed: string[] = [];
  for (let i = 0; i < storage.length; i++) {
    const key = storage.key(i);
    if (key && (key === CHAT_STORAGE_KEY || key.startsWith(`${CHAT_STORAGE_KEY}:`))) doomed.push(key);
  }
  for (const key of doomed) storage.removeItem(key);
  return doomed.length;
}

/** Forma guardable: sin validar nada más que lo necesario para no romper la pantalla. */
export function serializeChat(state: ChatState): string {
  return JSON.stringify({ version: 1, items: state.items, draftToken: state.draftToken });
}

export function parseChat(raw: string | null): ChatState {
  if (!raw) return emptyChat();
  try {
    const data = JSON.parse(raw) as Partial<ChatState> & { version?: number };
    if (data?.version !== 1 || !Array.isArray(data.items)) return emptyChat();
    const items = data.items.filter(isItem).slice(-MAX_ITEMS).map(settleInterruptedCards);
    return { items, draftToken: typeof data.draftToken === 'string' ? data.draftToken : null };
  } catch {
    return emptyChat();
  }
}

/** Una tarjeta que quedó \"confirmando\" al cerrar la pestaña vuelve a estar abierta para intentarlo otra vez. */
function settleInterruptedCards(item: ChatItem): ChatItem {
  return item.kind === 'card' && item.state === 'confirming' ? { ...item, state: 'open' } : item;
}

function isItem(value: unknown): value is ChatItem {
  if (!value || typeof value !== 'object') return false;
  const item = value as { id?: unknown; kind?: unknown };
  if (typeof item.id !== 'string') return false;
  return ['user', 'bot', 'search', 'options', 'card'].includes(String(item.kind));
}
