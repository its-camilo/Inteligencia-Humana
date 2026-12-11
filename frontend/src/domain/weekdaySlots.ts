/**
 * Disponibilidad semanal: una franja por día de la semana (lunes = 0 ... domingo = 6), o todos los días (null).
 *
 * En el formulario el tutor marca días con casillas y pone una hora de inicio y de fin. Al agregar, cada día
 * marcado queda como una franja. Al guardar, las franjas con la misma hora se mandan juntas (`weekdays`) y el
 * servidor crea una por día (ver backend/accounts/views.py, expand_slots). Pura: sin React ni red.
 */
import type { AvailabilitySlot } from './types';

export const WEEKDAY_NAMES = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'] as const;

export interface SlotDraft {
  /** Días marcados, de 0 (lunes) a 6 (domingo). */
  days: number[];
  from: string; // HH:mm
  to: string; // HH:mm
}

export interface SlotDraftErrors {
  days?: string;
  time?: string;
}

/** Al menos un día marcado y una hora de fin posterior a la de inicio. */
export function validateSlotDraft(d: SlotDraft): SlotDraftErrors {
  const errors: SlotDraftErrors = {};
  if (d.days.length === 0) errors.days = 'Marca al menos un día de la semana.';
  if (!d.from || !d.to || d.to <= d.from) errors.time = 'La hora de fin debe ser posterior a la de inicio.';
  return errors;
}

/** Una franja por cada día marcado, en orden de la semana, sin repetir días. */
export function slotsForDays(days: number[], startTime: string, endTime: string): Omit<AvailabilitySlot, 'id'>[] {
  return [...new Set(days)]
    .filter((d) => Number.isInteger(d) && d >= 0 && d <= 6)
    .sort((a, b) => a - b)
    .map((weekday) => ({ weekday, startTime, endTime }));
}

/** Clave estable para una franja concreta. Sirve de id en la lista y evita duplicados al agregar. */
export const slotKey = (x: Pick<AvailabilitySlot, 'weekday' | 'startTime' | 'endTime'>) =>
  `${x.weekday ?? 'all'}-${x.startTime}-${x.endTime}`;

/** Franja que todavía no está en la lista (no repite un día con la misma hora). */
export function mergeSlots(current: AvailabilitySlot[], added: Omit<AvailabilitySlot, 'id'>[]): AvailabilitySlot[] {
  const keys = new Set(current.map(slotKey));
  const fresh = added
    .map((x) => ({ ...x, id: `new-${slotKey(x)}` }))
    .filter((x) => !keys.has(slotKey(x)));
  return [...current, ...fresh].sort((a, b) =>
    (a.weekday ?? -1) - (b.weekday ?? -1) || a.startTime.localeCompare(b.startTime));
}

export interface SlotPayload {
  weekday?: number | null;
  weekdays?: number[];
  startTime: string;
  endTime: string;
}

/**
 * Lo que se envía al guardar. Las franjas de un mismo horario van en una sola entrada con `weekdays`;
 * las de "todos los días" van con `weekday: null`.
 */
export function slotsToPayload(slots: Pick<AvailabilitySlot, 'weekday' | 'startTime' | 'endTime'>[]): SlotPayload[] {
  const allDays: SlotPayload[] = [];
  const byHour = new Map<string, { weekdays: number[]; startTime: string; endTime: string }>();
  for (const x of slots) {
    if (x.weekday === null) {
      allDays.push({ weekday: null, startTime: x.startTime, endTime: x.endTime });
      continue;
    }
    const key = `${x.startTime}|${x.endTime}`;
    const group = byHour.get(key) ?? { weekdays: [], startTime: x.startTime, endTime: x.endTime };
    group.weekdays.push(x.weekday);
    byHour.set(key, group);
  }
  const grouped = [...byHour.values()].map((g) => ({
    weekdays: [...new Set(g.weekdays)].sort((a, b) => a - b), startTime: g.startTime, endTime: g.endTime,
  }));
  return [...allDays, ...grouped];
}
