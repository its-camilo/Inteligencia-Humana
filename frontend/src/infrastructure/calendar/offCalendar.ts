/**
 * Calendario apagado: datos de ejemplo o sin Google Calendar configurado.
 * La interfaz muestra que el calendario no está configurado en este entorno.
 */
import type { CalendarPort } from '@/domain/ports';
import { DomainError } from '@/domain/rules';

export function createOffCalendar(): CalendarPort {
  const off = () => new DomainError('CALENDAR_OFF', 'Google Calendar no está configurado.');
  return {
    enabled: false,
    hasAccess: () => false,
    connect: async () => { throw off(); },
    addEvent: async () => { throw off(); },
    removeEvent: async () => false,
    syncedLink: () => null,
    syncedStartsAt: () => null,
    syncedSessionIds: () => [],
    forgetAccess: () => undefined,
    credentialBroken: () => false,
    onChange: () => () => undefined,
  };
}
