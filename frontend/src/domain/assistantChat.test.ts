/**
 * Conversación del asistente: estado, tarjetas, borrador y persistencia en el navegador.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  chatStorageKey, clearStoredChats, CHAT_STORAGE_KEY, applyReply, appendUser, cancelCardLocally, cardItem, clearChat, emptyChat, finishCard, markOptionsUsed,
  parseChat, reopenCard, serializeChat, startConfirming, MAX_ITEMS, type ChatState,
} from './assistantChat.ts';
import type { AssistantReply } from './assistant.ts';

const card = (id = 'pr-1') => ({
  id, action: 'cancel_session', title: 'Cancelar tutoría', details: [{ label: 'Materia', value: 'Cálculo' }],
  amount: 20000, consequences: ['El horario queda libre.'], confirmLabel: 'Cancelar tutoría', checkout: false,
  expiresAt: '2026-12-10T15:00:00.000Z',
});
const proposal = (id = 'pr-1'): AssistantReply => ({ type: 'proposal', message: 'Revisa', card: card(id) });

test('una propuesta llega como tarjeta abierta y no deja borrador pendiente', () => {
  let s: ChatState = applyReply({ items: [], draftToken: 'old' }, proposal(), 'i1');
  assert.equal(s.draftToken, null);
  const item = cardItem(s, 'i1');
  assert.equal(item?.state, 'open');
  assert.equal(item?.card.id, 'pr-1');
});

test('preguntar un dato deja el borrador para la siguiente frase; un mensaje normal lo limpia', () => {
  let s = applyReply(emptyChat(), { type: 'clarify', message: '¿Qué día?', draftToken: 'tok' }, 'i1');
  assert.equal(s.draftToken, 'tok');
  s = applyReply(s, { type: 'message', message: 'Listo' }, 'i2');
  assert.equal(s.draftToken, null);
});

test('las opciones guardan su borrador y se pueden marcar como usadas', () => {
  let s = applyReply(emptyChat(), {
    type: 'options', message: '¿Cuál?', draftToken: 'tok', options: [{ label: 'A', pick: 'session:1' }],
  }, 'o1');
  assert.equal(s.draftToken, 'tok');
  s = markOptionsUsed(s, 'o1');
  const item = s.items[0];
  assert.equal(item.kind === 'options' && item.used, true);
});

test('confirmar pasa por confirmando y termina en hecho con el resultado', () => {
  let s = applyReply(emptyChat(), proposal(), 'i1');
  s = startConfirming(s, 'i1');
  assert.equal(cardItem(s, 'i1')?.state, 'confirming');
  s = finishCard(s, 'i1', { type: 'done', message: 'Tutoría cancelada.' });
  const item = cardItem(s, 'i1');
  assert.equal(item?.state, 'done');
  assert.equal(item?.result, 'Tutoría cancelada.');
});

test('un pago termina con enlace a Wompi guardado, no con un cobro', () => {
  let s = applyReply(emptyChat(), proposal(), 'i1');
  s = finishCard(s, 'i1', { type: 'checkout', message: 'Vamos a Wompi', checkoutUrl: 'https://checkout.wompi.co/p/x' });
  assert.equal(cardItem(s, 'i1')?.checkoutUrl, 'https://checkout.wompi.co/p/x');
});

test('cancelar una tarjeta abierta la cierra y no se puede volver a confirmar desde el estado', () => {
  let s = applyReply(emptyChat(), proposal(), 'i1');
  s = cancelCardLocally(s, 'i1');
  const item = cardItem(s, 'i1');
  assert.equal(item?.state, 'cancelled');
  assert.match(item?.note ?? '', /No se cambió nada/);
  // una tarjeta cancelada no vuelve a estado abierto por la misma vía de confirmación
  assert.equal(cardItem(cancelCardLocally(s, 'i1'), 'i1')?.state, 'cancelled');
});

test('no se puede cancelar una tarjeta que ya se está confirmando o ya se hizo', () => {
  let s = startConfirming(applyReply(emptyChat(), proposal(), 'i1'), 'i1');
  assert.equal(cardItem(cancelCardLocally(s, 'i1'), 'i1')?.state, 'confirming');
  s = finishCard(s, 'i1', { type: 'done', message: 'ok' });
  assert.equal(cardItem(cancelCardLocally(s, 'i1'), 'i1')?.state, 'done');
});

test('un error recuperable deja la tarjeta abierta con el motivo; reintentar es posible', () => {
  let s = startConfirming(applyReply(emptyChat(), proposal(), 'i1'), 'i1');
  s = reopenCard(s, 'i1', 'Hay un cruce de horario.');
  assert.equal(cardItem(s, 'i1')?.state, 'open');
  assert.equal(cardItem(s, 'i1')?.note, 'Hay un cruce de horario.');
});

test('el historial se guarda y se lee igual', () => {
  let s = appendUser(emptyChat(), 'u1', 'hola');
  s = applyReply(s, proposal(), 'i1');
  const restored = parseChat(serializeChat(s));
  assert.deepEqual(restored, s);
});

test('una tarjeta que quedó confirmando al cerrar la pestaña vuelve a estar abierta', () => {
  const s = startConfirming(applyReply(emptyChat(), proposal(), 'i1'), 'i1');
  const restored = parseChat(serializeChat(s));
  assert.equal(cardItem(restored, 'i1')?.state, 'open');
});

test('datos guardados corruptos o de otra versión se ignoran sin romper la pantalla', () => {
  assert.deepEqual(parseChat(null), emptyChat());
  assert.deepEqual(parseChat('{no json'), emptyChat());
  assert.deepEqual(parseChat(JSON.stringify({ version: 99, items: [] })), emptyChat());
  const mixed = parseChat(JSON.stringify({ version: 1, items: [{ id: 'a', kind: 'user', text: 'ok' }, { nope: true }] }));
  assert.equal(mixed.items.length, 1);
});

test('la conversación tiene un tope de mensajes: se conservan los más recientes', () => {
  let s = emptyChat();
  for (let i = 0; i < MAX_ITEMS + 5; i++) s = appendUser(s, `u${i}`, `m${i}`);
  assert.equal(s.items.length, MAX_ITEMS);
  assert.equal(s.items[s.items.length - 1].id, `u${MAX_ITEMS + 4}`);
});

test('eliminar el historial deja la conversación vacía', () => {
  const s = clearChat();
  assert.deepEqual(s, emptyChat());
  assert.equal(parseChat(serializeChat(s)).items.length, 0);
});

/** localStorage con enumeración, como el del navegador, para probar la limpieza. */
function enumerable(initial: Record<string, string>) {
  const data = new Map(Object.entries(initial));
  return {
    data,
    get length() { return data.size; },
    key: (i: number) => [...data.keys()][i] ?? null,
    removeItem: (k: string) => { data.delete(k); },
  };
}

test('cada cuenta tiene su propia clave de conversación', () => {
  assert.notEqual(chatStorageKey('ana-1'), chatStorageKey('beto-2'));
  assert.ok(chatStorageKey('ana-1').startsWith(CHAT_STORAGE_KEY));
});

test('al cerrar sesión se borran las conversaciones de todas las cuentas y la versión global vieja', () => {
  const storage = enumerable({
    [chatStorageKey('ana-1')]: '{}',
    [chatStorageKey('beto-2')]: '{}',
    [CHAT_STORAGE_KEY]: '{}',
    'ih-calendar-synced-v3': '{}',
    'ih-theme': 'dark',
  });
  assert.equal(clearStoredChats(storage), 3);
  assert.deepEqual([...storage.data.keys()].sort(), ['ih-calendar-synced-v3', 'ih-theme']);
});

test('limpiar sin conversaciones guardadas no toca nada', () => {
  const storage = enumerable({ 'ih-theme': 'dark' });
  assert.equal(clearStoredChats(storage), 0);
  assert.deepEqual([...storage.data.keys()], ['ih-theme']);
});

test('una clave que solo empieza igual, pero no es del asistente, no se borra', () => {
  const storage = enumerable({ [`${CHAT_STORAGE_KEY}-otra`]: 'x' });
  clearStoredChats(storage);
  assert.equal(storage.data.size, 1);
});
