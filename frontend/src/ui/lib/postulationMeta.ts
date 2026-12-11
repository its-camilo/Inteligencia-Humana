import type { ISODateTime, ResponseStatus } from '../../domain/types.ts';
import { formatDay, formatTime } from './format.ts';

const LABEL: Record<ResponseStatus, string> = {
  PENDING: 'Esperando respuesta',
  ACCEPTED: 'Confirmada',
  REJECTED: 'No elegida',
  WITHDRAWN: 'Retirada',
  RELEASED: 'Liberada',
};

/** Estado de la postulación y cuándo cambió por última vez. */
export function postulationMetaLine(status: ResponseStatus, statusChangedAt: ISODateTime): string {
  return `${LABEL[status]} · ${formatDay(statusChangedAt)} a las ${formatTime(statusChangedAt)}`;
}