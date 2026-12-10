/**
 * Recuperación de chunks de JavaScript tras un despliegue.
 *
 * Al publicar una versión nueva, los nombres de los archivos cambian. Una pestaña abierta con la versión
 * anterior pide un chunk que ya no existe y falla al cambiar de página. Se recarga la página una sola vez
 * por ruta en esta pestaña: así una caída real del servidor no entra en un bucle de recargas.
 */

const CHUNK_ERROR_PATTERNS = [
  /Failed to fetch dynamically imported module/i, // Chrome y Edge
  /error loading dynamically imported module/i, // Safari
  /Importing a module script failed/i, // Firefox
  /Unable to preload CSS/i, // Vite: hoja de estilo de un chunk
  /Loading chunk [\w-]+ failed/i, // webpack, por si el adaptador cambia
  /ChunkLoadError/i,
];

/** ¿El error viene de no poder descargar un chunk (y no de la API ni de un bug de la página)? */
export function isChunkLoadError(error: unknown): boolean {
  if (error instanceof Error && error.name === 'ChunkLoadError') return true;
  const message = error instanceof Error ? error.message : typeof error === 'string' ? error : '';
  return CHUNK_ERROR_PATTERNS.some((pattern) => pattern.test(message));
}

export type ReloadStore = Pick<Storage, 'getItem' | 'setItem'>;

/**
 * Decide si toca recargar por un chunk que no cargó en `path`. Devuelve true una sola vez por ruta:
 * la marca queda en sessionStorage. Sin almacenamiento disponible no recarga, para no arriesgar un bucle.
 */
export function claimReloadOnce(store: ReloadStore | null | undefined, path: string): boolean {
  if (!store) return false;
  const key = `ih-chunk-reload:${path}`;
  try {
    if (store.getItem(key)) return false;
    store.setItem(key, String(Date.now()));
    return true;
  } catch {
    return false;
  }
}

/** sessionStorage del navegador, o null si el navegador lo bloquea. */
export function browserSessionStore(): ReloadStore | null {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage : null;
  } catch {
    return null;
  }
}
