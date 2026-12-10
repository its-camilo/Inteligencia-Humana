import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction } from '@/application/useAsync';
import type { ChatMessage } from '@/domain/types';
import { Button, Notice } from './controls';
import { formatTime } from '@/ui/lib/format';
import s from './SessionChat.module.css';

const POLL_MS = 5_000;
const MAX = 500;

/**
 * Chat de una tutoría. Pregunta por mensajes nuevos cada 5 s mientras está abierto y la pestaña se ve
 * (no hay notificaciones push). El servidor oculta teléfonos, correos y números largos.
 */
export function SessionChat({ sessionId, canWrite }: { sessionId: string; canWrite: boolean }) {
  const { chat } = useRepositories();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string>();
  const [text, setText] = useState('');
  const [notice, setNotice] = useState('');
  const send = useAction(chat.send);
  const lastId = useRef<string>();
  const listRef = useRef<HTMLOListElement>(null);

  const merge = useCallback((incoming: ChatMessage[]) => {
    if (!incoming.length) return;
    setMessages((cur) => {
      const seen = new Set(cur.map((m) => m.id));
      return [...cur, ...incoming.filter((m) => !seen.has(m.id))];
    });
  }, []);

  useEffect(() => { lastId.current = messages[messages.length - 1]?.id; }, [messages]);

  useEffect(() => {
    let cancelled = false;
    const pull = async () => {
      try {
        const rows = await chat.list(sessionId, lastId.current);
        if (cancelled) return;
        merge(rows); setLoadError(undefined);
      } catch (e) {
        if (!cancelled) setLoadError((e as Error).message);
      } finally {
        if (!cancelled) setLoaded(true);
      }
    };
    void pull();
    const timer = setInterval(() => { if (!document.hidden) void pull(); }, POLL_MS);
    return () => { cancelled = true; clearInterval(timer); };
  }, [chat, sessionId, merge]);

  useEffect(() => { listRef.current?.scrollTo({ top: listRef.current.scrollHeight }); }, [messages.length]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body = text.trim();
    if (!body) return;
    const r = await send.run(sessionId, body);
    if (!r.ok) return;
    merge([r.value]);
    setNotice(r.value.notice ?? '');
    setText('');
  };

  return (
    <div className={s.chat}>
      <ol className={s.list} ref={listRef} role="log" aria-live="polite" aria-label="Mensajes de la tutoría">
        {!loaded ? <li className={s.empty}>Cargando mensajes…</li> : null}
        {loaded && messages.length === 0 ? (
          <li className={s.empty}>{canWrite ? 'Aún no hay mensajes. Escribe para coordinar la tutoría.' : 'No hubo mensajes en esta tutoría.'}</li>
        ) : null}
        {messages.map((m) => (
          <li key={m.id} className={s.msg} data-mine={m.mine}>
            <span className={s.who}>{m.mine ? 'Tú' : m.senderName} · {formatTime(m.createdAt)}</span>
            <span className={s.body}>{m.body}</span>
            {m.wasFiltered ? <span className={s.filtered}>Se ocultaron datos de contacto.</span> : null}
          </li>
        ))}
      </ol>
      {loadError ? <Notice tone="error">{loadError}</Notice> : null}
      {notice ? <Notice>{notice}</Notice> : null}
      {canWrite ? (
        <form className={s.form} onSubmit={submit}>
          <label className="visually-hidden" htmlFor={`chat-${sessionId}`}>Tu mensaje</label>
          <input id={`chat-${sessionId}`} className={s.input} value={text} maxLength={MAX} autoComplete="off"
            placeholder="Escribe un mensaje" onChange={(e) => setText(e.target.value)} />
          <Button type="submit" tone="primary" size="small" disabled={send.pending || !text.trim()}>
            {send.pending ? 'Enviando…' : 'Enviar'}
          </Button>
        </form>
      ) : (
        <p className={s.readonly}>El chat se cierra cuando la tutoría deja de estar programada.</p>
      )}
      {send.error ? <Notice tone="error">{send.error}</Notice> : null}
    </div>
  );
}
