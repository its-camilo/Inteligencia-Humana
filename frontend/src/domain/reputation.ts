/**
 * Promedio y conteo de un tutor. Solo cuentan las reseñas visibles: una reseña oculta por la administración
 * no entra al promedio ni al conteo, y vuelve a contar al restaurarla. Espejo de backend/reviews/stats.py.
 */
export interface RatingRow {
  rating: number;
  status: 'VISIBLE' | 'HIDDEN';
}

export interface TutorRating {
  ratingAvg: number | null;
  ratingCount: number;
}

export function summarizeRatings(rows: readonly RatingRow[]): TutorRating {
  const shown = rows.filter((r) => r.status === 'VISIBLE');
  if (shown.length === 0) return { ratingAvg: null, ratingCount: 0 };
  const avg = shown.reduce((sum, r) => sum + r.rating, 0) / shown.length;
  return { ratingAvg: Math.round(avg * 10) / 10, ratingCount: shown.length };
}
