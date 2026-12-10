/**
 * Controlador del asistente con repositorio falso: qué se llama al servidor y cuándo.
 * Corre con: npm test
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createAssistantController, type ChatStorage } from './assistantController.ts';
import type { AssistantReply, ConfirmOutcome } from '../domain/assistant.ts';
import { cardItem, CHAT_STORAGE_KEY } from '../domain/assistantChat.ts';

const card = {
  id: 'pr-7', action: 'cancel_session', title: 'Cancelar tutoría', details: [], amount: null, consequences: [],
  confirmLabel: 'Cancelar tutoría', checkout: false, expiresAt: '2026-12-10T15:00:00.000Z',
};

function memoryStorage(initial: string | null = null): ChatStorage & { raw: string | null } {
  const store = { raw: initial } as ChatStorage & { raw: string | null };
  store.load = () => store.raw;
  store.save = (raw) => { store.raw = raw; };
  store.remove = () => { store.raw = null; };
  return store;
}

function fakeRepo(overrides: Partial<{
  message: (i: unknown) => Promise<AssistantReply>;
  confirm: (id: string) => Promise<ConfirmOutcome>;
  cancel: (id: string) => Promise<void>;
  clearHistory: () => Promise<void>;
}> = {}) {
  const calls = { message: [] as unknown[], confirm: [] as string[], cancel: [] as string[], clear: 0 };
  const repo = {
    message: async (input: unknown) => { calls.message.push(input); return overrides.message ? overrides.message(input) : { type: 'message' as const, message: 'ok' }; },
    confirm: async (id: string) => { calls.confirm.push(id); return overrides.confirm ? overrides.confirm(id) : { type: 'done' as const, message: 'Hecho.' }; },
    cancel: async (id: string) => { calls.cancel.push(id); if (overrides.cancel) await overrides.cancel(id); },
    clearHistory: async () => { calls.clear += 1; if (overrides.clearHistory) await overrides.clearHistory(); },
  };
  return { repo, calls };
}

let seq = 0;
const newId = () => `id-${++seq}`;
const proposalReply: AssistantReply = { type: 'proposal', message: 'Revisa', card };

test('enviar un mensaje agrega lo escrito y la respuesta del servidor', async () => {
  const { repo, calls } = fakeRepo({ message: async () => proposalReply });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('  cancela mi tutoría  ');
  assert.equal(calls.message.length, 1);
  assert.deepEqual(calls.message[0], { text: 'cancela mi tutoría', draftToken: null, pick: null });
  const items = c.getState().items;
  assert.equal(items[0].kind, 'user');
  assert.equal(items[1].kind, 'card');
});

test('un mensaje vacío no llama al servidor', async () => {
  const { repo, calls } = fakeRepo();
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('   ');
  assert.equal(calls.message.length, 0);
});

test('el borrador pendiente se envía con la siguiente frase', async () => {
  const replies: AssistantReply[] = [
    { type: 'clarify', message: '¿Qué día?', draftToken: 'draft-1' },
    { type: 'message', message: 'ok' },
  ];
  const { repo, calls } = fakeRepo({ message: async () => replies.shift()! });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('publica una clase de cálculo');
  await c.send('mañana');
  assert.equal((calls.message[1] as { draftToken: string }).draftToken, 'draft-1');
});

test('elegir una opción envía su pick firmado, no un id inventado', async () => {
  const { repo, calls } = fakeRepo({
    message: async () => ({ type: 'options', message: '¿Cuál?', draftToken: 'd', options: [{ label: 'Física', pick: 'session:12' }] }),
  });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('cancela mi tutoría');
  const optionsItem = c.getState().items[1];
  assert.equal(optionsItem.kind, 'options');
  await c.pick(optionsItem.id, { label: 'Física', pick: 'session:12' });
  assert.deepEqual(calls.message[1], { text: 'Física', draftToken: 'd', pick: 'session:12' });
  const after = c.getState().items[1];
  assert.equal(after.kind === 'options' && after.used, true);
});

test('confirmar llama al servidor una sola vez aunque se haga clic dos veces', async () => {
  const { repo, calls } = fakeRepo({ message: async () => proposalReply });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('cancela mi tutoría');
  const itemId = c.getState().items[1].id;
  await Promise.all([c.confirm(itemId), c.confirm(itemId)]);
  await c.confirm(itemId);
  assert.deepEqual(calls.confirm, ['pr-7']);
  assert.equal(cardItem(c.getState(), itemId)?.state, 'done');
});

test('cancelar una tarjeta no llama a confirmar y avisa al servidor', async () => {
  const { repo, calls } = fakeRepo({ message: async () => proposalReply });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('cancela mi tutoría');
  const itemId = c.getState().items[1].id;
  await c.cancel(itemId);
  assert.equal(calls.confirm.length, 0);
  assert.deepEqual(calls.cancel, ['pr-7']);
  assert.equal(cardItem(c.getState(), itemId)?.state, 'cancelled');
  await c.confirm(itemId);  // ya cancelada: confirmar no hace nada
  assert.equal(calls.confirm.length, 0);
});

test('cancelar sigue funcionando aunque el servidor no responda', async () => {
  const { repo } = fakeRepo({
    message: async () => proposalReply,
    cancel: async () => { throw new Error('red caída'); },
  });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('cancela mi tutoría');
  const itemId = c.getState().items[1].id;
  await c.cancel(itemId);
  assert.equal(cardItem(c.getState(), itemId)?.state, 'cancelled');
});

test('un pago no cobra aquí: la tarjeta lleva a Wompi', async () => {
  const redirects: string[] = [];
  const { repo } = fakeRepo({
    message: async () => ({ type: 'proposal', message: 'Pagar', card: { ...card, id: 'pr-9', action: 'pay', checkout: true, confirmLabel: 'Ir a pagar en Wompi' } }),
    confirm: async () => ({ type: 'checkout', message: 'Vamos a Wompi', checkoutUrl: 'https://checkout.wompi.co/p/abc' }),
  });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: (u) => { redirects.push(u); }, newId });
  await c.send('pagar mi tutoría');
  await c.confirm(c.getState().items[1].id);
  assert.deepEqual(redirects, ['https://checkout.wompi.co/p/abc']);
});

test('si el servidor dice que la tarjeta venció, se cierra; si es un fallo recuperable, queda abierta', async () => {
  let code = 'EXPIRED';
  const { repo } = fakeRepo({
    message: async () => proposalReply,
    confirm: async () => { throw Object.assign(new Error('La propuesta venció.'), { code }); },
  });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('cancela mi tutoría');
  const itemId = c.getState().items[1].id;
  await c.confirm(itemId);
  assert.equal(cardItem(c.getState(), itemId)?.state, 'cancelled');

  code = 'SCHEDULE_CONFLICT';
  await c.send('cancela otra');
  const second = c.getState().items.at(-1)!;
  // la segunda tarjeta del mismo servidor tiene el mismo id: basta con revisar el estado de la tarjeta
  await c.confirm(second.id);
  assert.equal(cardItem(c.getState(), second.id)?.state, 'open');
  assert.equal(cardItem(c.getState(), second.id)?.note, 'La propuesta venció.');
});

test('un error al enviar se muestra como mensaje del asistente y no rompe la conversación', async () => {
  const { repo } = fakeRepo({ message: async () => { throw Object.assign(new Error('Opción no válida.'), { code: 'INVALID' }); } });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  await c.send('hola');
  const last = c.getState().items.at(-1)!;
  assert.equal(last.kind, 'bot');
  assert.equal(last.kind === 'bot' && last.tone, 'error');
});

test('eliminar el historial borra la conversación guardada y avisa al servidor', async () => {
  const storage = memoryStorage();
  const { repo, calls } = fakeRepo({ message: async () => proposalReply });
  const c = createAssistantController({ repo, storage, redirect: () => undefined, newId });
  await c.send('cancela mi tutoría');
  assert.notEqual(storage.raw, null);
  await c.clear();
  assert.equal(c.getState().items.length, 0);
  assert.equal(storage.raw, null);
  assert.equal(calls.clear, 1);
});

test('la conversación sobrevive a recargar la página, pero no las tarjetas que se estaban confirmando', async () => {
  const storage = memoryStorage();
  const { repo } = fakeRepo({
    message: async () => proposalReply,
    confirm: () => new Promise(() => undefined),  // nunca responde: simula cerrar la pestaña a mitad
  });
  const c1 = createAssistantController({ repo, storage, redirect: () => undefined, newId });
  await c1.send('cancela mi tutoría');
  const itemId = c1.getState().items[1].id;
  void c1.confirm(itemId);
  const c2 = createAssistantController({ repo, storage, redirect: () => undefined, newId });
  assert.equal(c2.getState().items.length, 2);
  assert.equal(cardItem(c2.getState(), itemId)?.state, 'open');
});

test('el estado se guarda en la clave del navegador definida para el asistente', async () => {
  const storage = memoryStorage();
  const { repo } = fakeRepo({ message: async () => proposalReply });
  const c = createAssistantController({ repo, storage, redirect: () => undefined, newId });
  await c.send('hola');
  assert.ok(storage.raw?.includes('"version":1'));
  assert.equal(CHAT_STORAGE_KEY, 'ih-assistant-chat-v1');
});

test('suscribirse avisa de cada cambio y dejar de suscribirse corta los avisos', async () => {
  const { repo } = fakeRepo({ message: async () => proposalReply });
  const c = createAssistantController({ repo, storage: memoryStorage(), redirect: () => undefined, newId });
  let count = 0;
  const off = c.subscribe(() => { count += 1; });
  await c.send('hola');
  assert.ok(count >= 2);
  off();
  const before = count;
  await c.send('otra');
  assert.equal(count, before);
});
