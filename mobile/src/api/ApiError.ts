/** Error de la API con el mensaje listo para mostrar (formato { code, detail } del backend). */
export class ApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
  }
}

/** Texto para mostrar al usuario a partir de cualquier error. */
export function messageOf(err: unknown): string {
  return err instanceof ApiError ? err.message : 'Algo salió mal. Intenta de nuevo.';
}
