/** Ayudas del pago manual a tutores: fechas sin desfase y descarga de archivos. */

/** `2026-12-09` como fecha legible. Se arma con partes para no pasar por UTC (que corre el día un día). */
export function formatIsoDay(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('es-CO', { day: 'numeric', month: 'long', year: 'numeric' });
}

/** Guarda un archivo que vino del servidor con sesión (no hay enlace público que abrir). */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
