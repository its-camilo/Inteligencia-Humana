import { useState } from 'react';
import { useCalendarCredential } from '@/application/useCalendarCredential';
import { Button, Notice } from './controls';
import s from './CalendarActions.module.css';

/**
 * Issue #93, punto 7: Google rechazó el permiso de Calendar de esta cuenta. Se dice claro qué no llega al calendario
 * y se ofrece reconectar (pide el permiso de nuevo con los mismos alcances). No aparece si no hay problema.
 */
export function CalendarCredentialNotice({ email }: { email: string }) {
  const cal = useCalendarCredential(email);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!cal.broken) return null;

  const reconnect = async () => {
    setBusy(true);
    setError(await cal.reconnect());
    setBusy(false);
  };

  return (
    <Notice tone="error">
      <span className={s.actions}>
        Google Calendar dejó de aceptar el permiso de tu cuenta (puede que lo hayas revocado o que haya vencido).
        Las tutorías nuevas, los cambios y las cancelaciones no llegan a tu calendario hasta que lo reconectes.
        <Button size="small" tone="primary" disabled={busy} onClick={() => void reconnect()}>
          {busy ? 'Conectando…' : 'Reconectar Google Calendar'}
        </Button>
      </span>
      {error ? <p className={s.hint}>{error}</p> : null}
    </Notice>
  );
}
