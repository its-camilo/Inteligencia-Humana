/**
 * Datos de ejemplo. Las fechas se calculan relativas a "hoy" para que la
 * demo nunca muestre publicaciones vencidas. Personas y datos son ficticios.
 */
import type {
  Account, AppealStatus, Category, Post, PostResponse, PayoutStatus, Subject, TutoringSession,
} from '@/domain/types';

/** Cuenta tal como se guarda: el conteo de tutorías realizadas se calcula al leerla (ver MockRepositories). */
/** `deactivated`: la administración la desactivó (HU-18). Opcional: las bases viejas no lo traen. */
export type StoredAccount = Omit<Account, 'completedTutorings' | 'ratingAvg' | 'ratingCount'> & { deactivated?: boolean };

/** HU-21: "asistió / no asistió" guardado en la demo (lo que el servidor guarda en AttendanceReport). */
export interface StoredAttendance {
  sessionId: string;
  reporterId: string;
  attendeeId: string;
  attended: boolean;
  createdAt: string;
  /** Apelación de esta marca (issue #93, punto 2). Solo las marcas «no asistió» se apelan. */
  appeal?: StoredAppeal;
}

/** Apelación guardada en el adaptador en memoria (lo que el servidor guarda en AttendanceAppeal). */
export interface StoredAppeal {
  status: AppealStatus;
  text: string;
  createdAt: string;
  resolvedAt: string | null;
  resolvedById: string | null;
  resolutionNote: string;
}

/** Reseña guardada en el adaptador en memoria (lo que el servidor guarda en la tabla de reseñas). */
export interface StoredReview {
  id: string;
  sessionId: string;
  reviewerId: string;
  tutorId: string;
  rating: number;
  comment: string;
  status: 'VISIBLE' | 'HIDDEN';
  moderationReason: string;
  createdAt: string;
}

/** Solicitud de pago guardada en el adaptador en memoria (ver payouts.ts). */
export interface StoredPayout {
  id: string;
  sessionId: string;
  tutorId: string;
  summary: string;
  amount: number;
  status: PayoutStatus;
  /** Aprendices que pagaron y deben opinar. */
  expectedIds: string[];
  evidences: { id: string; kind: 'PHOTO' | 'DOCUMENT'; originalName: string; sizeBytes: number; contentType: string }[];
  rejectionReason: string;
  reviewedById: string | null;
  reviewedAt: string | null;
  sentOn: string | null;
  transferReference: string;
  sentById: string | null;
  createdAt: string;
}

export interface MockDb {
  categories: Category[];
  subjects: Subject[];
  accounts: StoredAccount[];
  posts: Post[];
  responses: PostResponse[];
  sessions: TutoringSession[];
  /** Opcional: las bases guardadas antes de las reseñas no lo traen. */
  reviews?: StoredReview[];
  /** Opcional: las bases guardadas antes del pago manual no lo traen. */
  payouts?: StoredPayout[];
  /** Opcional: pagos en curso de la demo (checkout sin aprobar todavía). Clave: postId. */
  pendingPayments?: PendingPayment[];
  /** Opcional: las bases guardadas antes de la asistencia (HU-21) no lo traen. */
  attendance?: StoredAttendance[];
  currentAccountId: string | null;
  seq: number;
}

/**
 * Pago en curso de la demo (no se cobra nada). Guarda qué publicación se paga y, si viene de una
 * postulación elegida (solicitud), a quién. No aparta cupo: el cupo se revisa al aprobar.
 */
export interface PendingPayment {
  postId: string;
  /** Solicitud: la postulación que se confirma al aprobar el pago. Oferta: null (la inscripción se crea al aprobar). */
  responseId: string | null;
  /** Quién paga (aprendiz que toma el cupo o autor de la solicitud). */
  payerId: string;
  /** PENDING hasta que la página de resultado lo apruebe; luego PAID, REFUND_PENDING o DECLINED. */
  status: 'PENDING' | 'PAID' | 'DECLINED' | 'REFUND_PENDING' | 'REFUNDED';
}

function at(daysFromNow: number, hour: number, minute = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + daysFromNow);
  d.setHours(hour, minute, 0, 0);
  return d.toISOString();
}

export const DEMO_EMAIL = 'vrojas@unal.edu.co';

export function buildSeed(): MockDb {
  const categories: Category[] = [
    { id: 'c-aca', name: 'Académico' },
    { id: 'c-art', name: 'Artístico' },
    { id: 'c-dep', name: 'Deportivo' },
  ];

  const subjects: Subject[] = [
    { id: 's-calc-dif', categoryId: 'c-aca', name: 'Cálculo diferencial' },
    { id: 's-calc-int', categoryId: 'c-aca', name: 'Cálculo integral' },
    { id: 's-alg-lin', categoryId: 'c-aca', name: 'Álgebra lineal' },
    { id: 's-fis-mec', categoryId: 'c-aca', name: 'Física mecánica' },
    { id: 's-prog', categoryId: 'c-aca', name: 'Programación' },
    { id: 's-estad', categoryId: 'c-aca', name: 'Probabilidad y estadística' },
    { id: 's-quim', categoryId: 'c-aca', name: 'Química básica' },
    { id: 's-ingles', categoryId: 'c-aca', name: 'Inglés' },
    { id: 's-lectura', categoryId: 'c-aca', name: 'Lectura y escritura académica' },
    { id: 's-guitarra', categoryId: 'c-art', name: 'Guitarra' },
    { id: 's-dibujo', categoryId: 'c-art', name: 'Dibujo' },
    { id: 's-impro', categoryId: 'c-art', name: 'Teatro e improvisación' },
    { id: 's-salsa', categoryId: 'c-dep', name: 'Salsa' },
    { id: 's-ajedrez', categoryId: 'c-dep', name: 'Ajedrez' },
    { id: 's-natacion', categoryId: 'c-dep', name: 'Natación' },
  ];

  const now = new Date().toISOString();
  const tutor = (id: string, bio: string, subjectIds: string[]) => ({
    id: `tp-${id}`, accountId: id, bio, active: true, subjectIds,
    availability: [
      { id: `av-${id}-1`, weekday: 0, startTime: '14:00', endTime: '18:00' },
      { id: `av-${id}-2`, weekday: 2, startTime: '08:00', endTime: '12:00' },
    ],
  });

  const accounts: StoredAccount[] = [
    {
      id: 'a-valeria', fullName: 'Valeria Rojas Peña', institutionalEmail: DEMO_EMAIL,
      faculty: 'Ingeniería', program: 'Ingeniería de Sistemas y Computación', semester: 6,
      activeRole: 'LEARNER', interestCategoryIds: ['c-aca', 'c-art'],
      tutorProfile: tutor('a-valeria', 'Monitora de Programación de Computadores. Explico con ejercicios cortos y mucho papel.', ['s-prog', 's-alg-lin']),
      createdAt: now, isAdmin: false,
    },
    {
      id: 'a-julian', fullName: 'Julián Castaño', institutionalEmail: 'jcastano@unal.edu.co',
      faculty: 'Ciencias', activeRole: 'TUTOR', interestCategoryIds: ['c-aca'],
      tutorProfile: tutor('a-julian', 'Estudiante de Matemáticas, noveno semestre. Tres semestres como monitor de Cálculo.', ['s-calc-dif', 's-calc-int', 's-alg-lin']),
      createdAt: now, isAdmin: false,
    },
    {
      id: 'a-mariana', fullName: 'Mariana Ospina', institutionalEmail: 'mospina@unal.edu.co',
      faculty: 'Artes', activeRole: 'TUTOR', interestCategoryIds: ['c-art'],
      tutorProfile: tutor('a-mariana', 'Música, énfasis en guitarra. Toco en la estudiantina de la facultad.', ['s-guitarra']),
      createdAt: now, isAdmin: false,
    },
    {
      id: 'a-andres', fullName: 'Andrés Quintero', institutionalEmail: 'aquintero@unal.edu.co',
      faculty: 'Ingeniería', activeRole: 'LEARNER', interestCategoryIds: ['c-aca', 'c-dep'], createdAt: now, isAdmin: false,
    },
    {
      id: 'a-laura', fullName: 'Laura Benítez', institutionalEmail: 'lbenitez@unal.edu.co',
      faculty: 'Ciencias Humanas', activeRole: 'LEARNER', interestCategoryIds: ['c-aca'], createdAt: now, isAdmin: false,
    },
    {
      id: 'a-sebastian', fullName: 'Sebastián Mora', institutionalEmail: 'smora@unal.edu.co',
      faculty: 'Ciencias', activeRole: 'TUTOR', interestCategoryIds: ['c-aca', 'c-dep'],
      tutorProfile: tutor('a-sebastian', 'Físico en formación. Me gusta resolver parciales viejos contigo.', ['s-fis-mec', 's-estad', 's-ajedrez']),
      createdAt: now, isAdmin: false,
    },
    {
      id: 'a-camila', fullName: 'Camila Herrera', institutionalEmail: 'cherrera@unal.edu.co',
      faculty: 'Ciencias Económicas', activeRole: 'LEARNER', interestCategoryIds: ['c-aca', 'c-art'], createdAt: now, isAdmin: false,
    },
  ];

  const post = (p: Omit<Post, 'status' | 'publishedAt'> & Partial<Pick<Post, 'status'>>): Post => ({
    status: 'OPEN', publishedAt: now, ...p,
  });

  const posts: Post[] = [
    post({ id: 'p-1', authorId: 'a-andres', type: 'REQUEST', subjectId: 's-calc-int',
      title: 'Integrales por partes y sustitución trigonométrica antes del segundo parcial',
      description: 'Tengo el parcial el lunes. Llevo los ejercicios del taller 4 resueltos a medias; necesito que alguien me ayude a ver en qué me equivoco.',
      modality: 'IN_PERSON', place: 'Biblioteca Central, sala de estudio grupal 2', price: 35000, capacity: 1,
      startsAt: at(2, 15), endsAt: at(2, 17) }),
    post({ id: 'p-2', authorId: 'a-julian', type: 'OFFER', subjectId: 's-calc-dif',
      title: 'Repaso grupal de límites y derivadas',
      description: 'Sesión de dos horas para el final de Cálculo Diferencial. Resolvemos el parcial del semestre pasado paso a paso.',
      modality: 'IN_PERSON', place: 'Edificio 404 (Yu Takeuchi), salón 205', price: 15000, capacity: 8,
      startsAt: at(3, 10), endsAt: at(3, 12) }),
    post({ id: 'p-3', authorId: 'a-laura', type: 'REQUEST', subjectId: 's-lectura',
      title: 'Revisión de un ensayo argumentativo de 5 páginas',
      description: 'Ya tengo el borrador. Busco a alguien que me ayude con la estructura y las citas en APA.',
      modality: 'VIRTUAL', price: 25000, capacity: 1, startsAt: at(1, 18), endsAt: at(1, 19, 30) }),
    post({ id: 'p-4', authorId: 'a-mariana', type: 'OFFER', subjectId: 's-guitarra',
      title: 'Guitarra desde cero: acordes abiertos y primer ritmo',
      description: 'Trae tu guitarra. Si no tienes, avísame en el mensaje y vemos cómo prestarte una.',
      modality: 'IN_PERSON', place: 'Facultad de Artes, plazoleta del Conservatorio', price: 16000, capacity: 5,
      startsAt: at(4, 16), endsAt: at(4, 17, 30) }),
    post({ id: 'p-5', authorId: 'a-camila', type: 'REQUEST', subjectId: 's-estad',
      title: 'Pruebas de hipótesis y valor p en R',
      description: 'Tengo un taller de econometría y no entiendo cuándo rechazar H0. Me sirve virtual.',
      modality: 'VIRTUAL', price: 40000, capacity: 1, startsAt: at(2, 19), endsAt: at(2, 21) }),
    post({ id: 'p-6', authorId: 'a-sebastian', type: 'OFFER', subjectId: 's-fis-mec',
      title: 'Dinámica: diagramas de cuerpo libre sin miedo',
      description: 'Taller práctico con problemas tipo parcial. Cupo pequeño para que todos pasen al tablero.',
      modality: 'IN_PERSON', place: 'Edificio 405 (Física), salón 112', price: 18000, capacity: 6,
      startsAt: at(5, 14), endsAt: at(5, 16) }),
    post({ id: 'p-7', authorId: 'a-andres', type: 'REQUEST', subjectId: 's-prog',
      title: 'Recursión en Python: no me sale el ejercicio de las torres de Hanói',
      description: 'Entiendo la idea pero me pierdo con el caso base. Una hora debería bastar.',
      modality: 'VIRTUAL', price: 20000, capacity: 1, startsAt: at(6, 17), endsAt: at(6, 18) }),
    post({ id: 'p-8', authorId: 'a-sebastian', type: 'OFFER', subjectId: 's-ajedrez',
      title: 'Aperturas para jugadores intermedios',
      description: 'Siciliana y Gambito de Dama. Llevo tableros. Ideal si ya sabes mover todas las piezas.',
      modality: 'IN_PERSON', place: 'Cafetería central, mesas del segundo piso', price: 0, capacity: 10,
      startsAt: at(7, 12), endsAt: at(7, 13, 30) }),
    post({ id: 'p-9', authorId: 'a-valeria', type: 'REQUEST', subjectId: 's-quim',
      title: 'Balanceo de ecuaciones redox por el método ion-electrón',
      description: 'Me confundo al pasar de medio ácido a básico. Traigo la guía del laboratorio 3.',
      modality: 'IN_PERSON', place: 'Edificio 451 (Química), hall del primer piso', price: 30000, capacity: 1,
      startsAt: at(4, 9), endsAt: at(4, 10, 30) }),
  ];

  const responses: PostResponse[] = [
    { id: 'r-1', postId: 'p-1', responderId: 'a-julian', status: 'PENDING', createdAt: now,
      message: 'Fui monitor de Integral el semestre pasado. Puedo llevarte el taller 4 corregido para comparar.' },
    { id: 'r-2', postId: 'p-1', responderId: 'a-valeria', status: 'PENDING', createdAt: now,
      message: 'Me queda bien la hora. Sustitución trigonométrica la explico con triángulos dibujados.' },
    { id: 'r-3', postId: 'p-2', responderId: 'a-laura', status: 'ACCEPTED', createdAt: now, respondedAt: now, message: '' },
    { id: 'r-4', postId: 'p-2', responderId: 'a-andres', status: 'ACCEPTED', createdAt: now, respondedAt: now, message: '' },
    { id: 'r-5', postId: 'p-6', responderId: 'a-valeria', status: 'ACCEPTED', createdAt: now, respondedAt: now, message: '' },
    { id: 'r-6', postId: 'p-5', responderId: 'a-sebastian', status: 'PENDING', createdAt: now,
      message: 'Uso R todos los días. Podemos ver tu taller directamente en RStudio.' },
    { id: 'r-7', postId: 'p-9', responderId: 'a-sebastian', status: 'PENDING', createdAt: now,
      message: 'Vi Química Básica con nota de 4.6. El paso de medio ácido a básico tiene un truco corto, te lo muestro.' },
    { id: 'r-8', postId: 'p-9', responderId: 'a-julian', status: 'PENDING', createdAt: now,
      message: 'Puedo a esa hora. Llevo ejercicios extra de la guía del semestre pasado.' },
  ];

  const sessions: TutoringSession[] = [
    { id: 'ts-2', postId: 'p-2', status: 'SCHEDULED', createdAt: now, placeOrLink: 'Edificio 404, salón 205',
      participants: [
        { accountId: 'a-julian', role: 'TUTOR' },
        { accountId: 'a-laura', role: 'LEARNER' },
        { accountId: 'a-andres', role: 'LEARNER' },
      ] },
    { id: 'ts-6', postId: 'p-6', status: 'SCHEDULED', createdAt: now, placeOrLink: 'Edificio 405, salón 112',
      participants: [
        { accountId: 'a-sebastian', role: 'TUTOR' },
        { accountId: 'a-valeria', role: 'LEARNER' },
      ] },
  ];

  return { categories, subjects, accounts, posts, responses, sessions, currentAccountId: null, seq: 100 };
}
