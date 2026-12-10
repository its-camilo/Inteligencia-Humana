import type { Modality, PostStatus, PostType, SessionStatus } from '../api/types';

const cop = new Intl.NumberFormat('es-CO', { maximumFractionDigits: 0 });

/** Pesos colombianos, con el separador de miles de Colombia. */
export const formatCop = (amount: number): string => `$${cop.format(amount)} COP`;

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('es-CO', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatRating(avg: number | null, count: number): string {
  if (avg === null) return 'Sin reseñas';
  return `${avg.toFixed(1).replace('.', ',')} (${count})`;
}

export const postTypeLabel: Record<PostType, string> = {
  REQUEST: 'Solicitud',
  OFFER: 'Oferta',
};

export const modalityLabel: Record<Modality, string> = {
  IN_PERSON: 'Presencial',
  VIRTUAL: 'Virtual',
};

export const postStatusLabel: Record<PostStatus, string> = {
  OPEN: 'Abierta',
  FULL: 'Llena',
  CANCELLED: 'Cancelada',
  EXPIRED: 'Vencida',
  DECLINED: 'Rechazada',
};

export const sessionStatusLabel: Record<SessionStatus, string> = {
  SCHEDULED: 'Programada',
  COMPLETED: 'Realizada',
  CANCELLED: 'Cancelada',
};
