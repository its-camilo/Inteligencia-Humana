import type { ReactNode } from 'react';
import { friendlyMessage } from '@/domain/rules';
import { Button } from './controls';
import s from './LoadError.module.css';

interface LoadErrorProps {
  /** Qué no cargó, dicho para una persona: "No pudimos cargar esta publicación." */
  title: string;
  error: unknown;
  onRetry(): void;
  /** true mientras se reintenta: el botón queda deshabilitado y lo dice. */
  retrying?: boolean;
  /** h1 si es lo único de la página; h2 o h3 dentro de una sección. */
  level?: 1 | 2 | 3;
  /** Acción extra, por ejemplo volver a un listado. */
  children?: ReactNode;
}

/**
 * La carga falló por la red o el servidor (no porque lo pedido no exista).
 * Explica qué pasó y deja reintentar sin recargar la página.
 */
export function LoadError({ title, error, onRetry, retrying = false, level = 2, children }: LoadErrorProps) {
  const Heading = `h${level}` as const;
  return (
    <div className={s.box} role="alert" data-level={level}>
      <Heading className={s.title}>{title}</Heading>
      <p className={s.text}>{friendlyMessage(error)}</p>
      <div className={s.actions}>
        <Button onClick={onRetry} disabled={retrying}>{retrying ? 'Reintentando…' : 'Reintentar'}</Button>
        {children}
      </div>
    </div>
  );
}
