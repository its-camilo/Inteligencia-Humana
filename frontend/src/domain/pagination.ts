/**
 * Paginación de las listas públicas (cartelera y tutores). Las mismas reglas que el backend
 * (backend/config/pagination.py): páginas desde 1, tamaño máximo 50.
 */
import type { Page } from './types';

/** Tarjetas por página en la cartelera y en la búsqueda de tutores. */
export const PAGE_SIZE = 12;
export const MAX_PAGE_SIZE = 50;

/** Página de un parámetro de la URL (`?pagina=3`). Lo que no sea un número entero positivo vale 1. */
export function parsePage(raw: string | null | undefined): number {
  return raw && /^\d+$/.test(raw) && Number(raw) >= 1 ? Number(raw) : 1;
}

/** Cuántas páginas hay para `count` filas. Siempre hay al menos una, aunque esté vacía. */
export function pageCount(count: number, pageSize: number): number {
  return Math.max(1, Math.ceil(count / pageSize));
}

/** Recorta una lista ya completa, con el mismo formato que responde el backend. */
export function pageOf<T>(rows: readonly T[], page: number, pageSize: number): Page<T> {
  const size = Math.min(Math.max(1, Math.floor(pageSize)), MAX_PAGE_SIZE);
  const current = Math.max(1, Math.floor(page));
  const start = (current - 1) * size;
  return { count: rows.length, page: current, pageSize: size, results: rows.slice(start, start + size) };
}
