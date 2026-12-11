/** Origen público de la app (para enlaces en calendario y Meet). */
export const appUrl = () => window.location.origin + import.meta.env.BASE_URL.replace(/\/$/, '');