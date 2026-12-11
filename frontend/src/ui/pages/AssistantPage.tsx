import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import type { ChatItem } from '@/domain/assistantChat';
import type { AssistantOption } from '@/domain/assistant';
import type { AssistantResult } from '@/domain/types';
import { MAX_MESSAGE } from '@/application/assistantController';
import { useAssistantChat } from '@/application/useAssistantChat';
import { Button, Notice } from '@/ui/components/controls';
import { formatCOP, formatDay, formatRange, reputationLine } from '@/ui/lib/format';
import s from './AssistantPage.module.css';

const EXAMPLES = [
  'Tutor de cálculo mañana en la tarde',
  'Cancela mi tutoría de física',
  'Publica una clase de cálculo mañana a las 3 de la tarde por 1 hora a 20000 pesos virtual',
  'Agrega a Ana a favoritos',
];

/** Asistente con acciones. Las búsquedas responden de inmediato; cada cambio pide confirmación en una tarjeta. */
export function AssistantPage() {
  const { state, controller } = useAssistantChat();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [state.items.length]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    setText('');
    setBusy(true);
    try {
      await controller.send(message);
    } finally {
      setBusy(false);
    }
  };

  /** Enter envía; Shift+Enter agrega una línea. Respeta la composición de IME (acentos en teclados de móvil). */
  const onComposerKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    e.currentTarget.form?.requestSubmit();
  };

  const pickExample = (example: string) => {
    setText(example);
    inputRef.current?.focus();
  };

  const clear = async () => {
    if (!window.confirm('¿Eliminar todo el historial de esta conversación? Las tarjetas pendientes también se cancelan.')) return;
    await controller.clear();
  };

  const hasHistory = state.items.length > 0;

  return (
    <div className="container">
      <section className={s.page} aria-labelledby="asistente-titulo">
        <header className={s.head}>
          <div className={s.identity}>
            <h1 id="asistente-titulo" className={s.title}>Asistente</h1>
            <p className={s.lead}>
              Escribe lo que necesitas. Busco tutores y clases al momento. Antes de cambiar algo, te muestro una tarjeta
              para que confirmes. Nada cambia sin tu confirmación.
            </p>
          </div>
          <Button tone="ghost" size="small" onClick={clear} disabled={!hasHistory} className={s.clear}>
            Eliminar historial
          </Button>
        </header>

        <div className={s.log} role="log" aria-live="polite" aria-label="Conversación" ref={logRef}>
          {hasHistory ? null : (
            <div className={s.empty}>
              <h2 className={s.emptyTitle}>¿En qué te ayudo?</h2>
              <p className={s.emptyText}>Busco tutores y clases. Lo que cambie, lo confirmas tú.</p>
              <ul className={s.examples} aria-label="Ejemplos de preguntas">
                {EXAMPLES.map((example) => (
                  <li key={example}>
                    <button type="button" className={s.example} onClick={() => pickExample(example)}>{example}</button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {state.items.map((item) => <Entry key={item.id} item={item} onPick={controller.pick} onConfirm={controller.confirm} onCancel={controller.cancel} />)}
          {busy ? <p className={s.typing} role="status">Pensando…</p> : null}
        </div>

        <form className={s.composer} onSubmit={submit} aria-label="Escribir al asistente">
          <label className="visually-hidden" htmlFor="asistente-mensaje">Mensaje para el asistente</label>
          <textarea
            id="asistente-mensaje"
            ref={inputRef}
            className={s.input}
            value={text}
            rows={1}
            maxLength={MAX_MESSAGE}
            autoComplete="off"
            placeholder="Ej.: tutor de cálculo mañana en la tarde"
            aria-describedby="asistente-enter"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onComposerKey}
          />
          <Button type="submit" tone="primary" className={s.send} disabled={busy || !text.trim()}>
            {busy ? 'Enviando…' : 'Enviar'}
          </Button>
          <p id="asistente-enter" className={s.hint}>Enter envía. Shift + Enter agrega una línea.</p>
        </form>
      </section>
    </div>
  );
}

type Handlers = {
  onPick(itemId: string, option: AssistantOption): Promise<void>;
  onConfirm(itemId: string): Promise<void>;
  onCancel(itemId: string): Promise<void>;
};

function Entry({ item, onPick, onConfirm, onCancel }: { item: ChatItem } & Handlers) {
  switch (item.kind) {
    case 'user':
      return (
        <div className={s.mine}>
          <p><span className="visually-hidden">Tú: </span>{item.text}</p>
        </div>
      );
    case 'bot':
      return (
        <div className={s.bot} data-tone={item.tone}>
          <p><span className="visually-hidden">Asistente: </span>{item.text}</p>
        </div>
      );
    case 'search':
      return <SearchResult result={item.result} />;
    case 'options':
      return (
        <div className={s.bot}>
          <p><span className="visually-hidden">Asistente: </span>{item.text}</p>
          <div className={s.options}>
            {item.options.map((option) => (
              <Button key={option.pick} tone="ghost" size="small" disabled={item.used}
                onClick={() => { void onPick(item.id, option); }}>
                {option.label}
              </Button>
            ))}
          </div>
        </div>
      );
    case 'card':
      return <CardView itemId={item.id} card={item.card} state={item.state} note={item.note} result={item.result}
        checkoutUrl={item.checkoutUrl} onConfirm={onConfirm} onCancel={onCancel} />;
  }
}

function CardView({ itemId, card, state, note, result, checkoutUrl, onConfirm, onCancel }: {
  itemId: string; card: Extract<ChatItem, { kind: 'card' }>['card']; state: string; note: string; result?: string;
  checkoutUrl?: string; onConfirm(itemId: string): Promise<void>; onCancel(itemId: string): Promise<void>;
}) {
  const titleId = `tarjeta-${itemId}`;
  return (
    <article className={s.card} aria-labelledby={titleId} data-state={state}>
      <h2 id={titleId} className={s.cardTitle}>{card.title}</h2>
      <dl className={s.details}>
        {card.details.map((d) => (
          <div key={d.label} className={s.detail}>
            <dt>{d.label}</dt>
            <dd>{d.value}</dd>
          </div>
        ))}
        {card.amount !== null ? (
          <div className={s.detail}>
            <dt>Monto</dt>
            <dd>{formatCOP(card.amount)}</dd>
          </div>
        ) : null}
      </dl>
      {card.consequences.length ? (
        <div className={s.consequences}>
          <p className={s.muted}>Qué pasa después</p>
          <ul>{card.consequences.map((c) => <li key={c}>{c}</li>)}</ul>
        </div>
      ) : null}

      {state === 'open' ? (
        <>
          {note ? <Notice tone="error">{note}</Notice> : null}
          <div className={s.actions}>
            <Button tone="primary" onClick={() => { void onConfirm(itemId); }}>{card.confirmLabel}</Button>
            <Button tone="ghost" onClick={() => { void onCancel(itemId); }}>Cancelar</Button>
          </div>
          <p className={s.muted}>Válida hasta las {new Date(card.expiresAt).toLocaleTimeString('es-CO', { hour: '2-digit', minute: '2-digit' })}</p>
        </>
      ) : null}
      {state === 'confirming' ? <p className={s.muted} role="status">Confirmando…</p> : null}
      {state === 'done' ? (
        <>
          <Notice tone="success">{result}</Notice>
          {checkoutUrl ? <p><a className={s.link} href={checkoutUrl}>Ir al pago seguro</a></p> : null}
        </>
      ) : null}
      {state === 'cancelled' ? <p className={s.muted}>{note || 'Cancelada. No se cambió nada.'}</p> : null}
    </article>
  );
}

function SearchResult({ result }: { result: AssistantResult }) {
  const empty = result.tutors.length === 0 && result.offers.length === 0;
  return (
    <div className={s.bot}>
      {result.understood.length ? <p className={s.muted}>Entendí: {result.understood.join(' · ')}</p> : null}
      {result.message ? <p><span className="visually-hidden">Asistente: </span>{result.message}</p> : null}
      {result.tutors.length ? (
        <ul className={s.results}>
          {result.tutors.map((t) => (
            <li key={t.id}>
              <Link to={`/tutores/${t.id}`}>{t.fullName}</Link>
              <span className={s.muted}> · {reputationLine(t)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {result.offers.length ? (
        <ul className={s.results}>
          {result.offers.map((p) => (
            <li key={p.id}>
              <Link to={`/publicaciones/${p.id}`}>{p.title}</Link>
              <span className={s.muted}> · {formatDay(p.startsAt)}, {formatRange(p.startsAt, p.endsAt)} · {formatCOP(p.price)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {empty ? null : <p className={s.muted}>Puedes pedirme que tome cupo, o escribirme para hacer otra búsqueda.</p>}
    </div>
  );
}
