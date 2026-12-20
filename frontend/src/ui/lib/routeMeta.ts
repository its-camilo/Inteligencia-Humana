/**
 * Título, descripción y robots de cada ruta. Sin DOM: lo aplica `documentMeta.ts`.
 * Las rutas privadas (requieren sesión) y la 404 se marcan `noindex`.
 */
export const SITE_NAME = 'Inteligencia Humana';

export interface RouteMeta {
  /** Nombre corto de la página. El título del documento agrega el nombre del sitio. */
  title: string;
  description: string;
  noindex?: boolean;
}

interface RouteRule { path: string; meta: RouteMeta }

const PRIVATE: RouteMeta = {
  title: 'Cuenta',
  description: 'Área privada de Inteligencia Humana. Ingresa con tu cuenta institucional.',
  noindex: true,
};

const RULES: RouteRule[] = [
  { path: '/', meta: {
    title: 'Tutorías entre estudiantes UNAL',
    description: 'Encuentra un tutor o ofrece una clase entre estudiantes de la Universidad Nacional de Colombia.',
  } },
  { path: '/cartelera', meta: {
    title: 'Cartelera',
    description: 'Solicitudes y clases abiertas para tutorías entre estudiantes de la UNAL.',
  } },
  { path: '/publicaciones/:id', meta: {
    title: 'Publicación',
    description: 'Detalle de una solicitud o de una clase publicada en la cartelera.',
  } },
  { path: '/tutores', meta: {
    title: 'Tutores',
    description: 'Busca tutores de la UNAL por materia, día disponible o palabra.',
  } },
  { path: '/tutores/:id', meta: {
    title: 'Perfil de tutor',
    description: 'Materias, disponibilidad y reseñas de un tutor de la UNAL.',
  } },
  { path: '/ayuda', meta: { title: 'Ayuda', description: 'Preguntas frecuentes sobre tutorías, pagos y cuentas.' } },
  { path: '/privacidad', meta: { title: 'Política de privacidad', description: 'Qué datos guardamos y para qué.' } },
  { path: '/terminos', meta: { title: 'Términos y condiciones', description: 'Condiciones de uso de la plataforma.' } },
  { path: '/ingresar', meta: {
    title: 'Ingresar',
    description: 'Ingresa con tu cuenta institucional @unal.edu.co.',
    noindex: true,
  } },
  { path: '/registro', meta: {
    title: 'Crear cuenta',
    description: 'Crea tu cuenta con correo institucional @unal.edu.co.',
    noindex: true,
  } },
  { path: '/publicar', meta: PRIVATE },
  { path: '/mis-tutorias', meta: PRIVATE },
  { path: '/avisos', meta: PRIVATE },
  { path: '/favoritos', meta: PRIVATE },
  { path: '/asistente', meta: PRIVATE },
  { path: '/pago/resultado', meta: PRIVATE },
  { path: '/perfil', meta: PRIVATE },
  { path: '/admin', meta: PRIVATE },
];

export const NOT_FOUND_META: RouteMeta = {
  title: 'Página no encontrada',
  description: 'Esta página no existe en Inteligencia Humana.',
  noindex: true,
};

/** Un patrón coincide si tiene las mismas partes que la ruta; las que empiezan con ':' aceptan cualquier valor. */
function matches(pattern: string, pathname: string): boolean {
  const want = pattern.split('/').filter(Boolean);
  const got = pathname.split('/').filter(Boolean);
  return want.length === got.length && want.every((part, i) => part.startsWith(':') || part === got[i]);
}

export function routeMetaFor(pathname: string): RouteMeta {
  return RULES.find((rule) => matches(rule.path, pathname))?.meta ?? NOT_FOUND_META;
}
