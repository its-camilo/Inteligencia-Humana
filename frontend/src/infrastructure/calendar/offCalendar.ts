/**
 * Calendario apagado: datos de ejemplo o sin Google Calendar configurado.
 * La interfaz oculta la sincronización y deja las opciones de enlace y .ics.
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
    forgetAccess: () => undefined,
  };
}
