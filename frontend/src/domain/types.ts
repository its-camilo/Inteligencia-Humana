/**
 * Entidades del dominio, con los mismos nombres que las tablas del modelo
 * relacional (account, tutor_profile, post, post_response, tutoring_session).
 */

export type ID = string;
/** Fecha-hora ISO 8601, p. ej. "2026-12-03T14:00:00-05:00" */
export type ISODateTime = string;
/** Dinero en COP como entero de pesos. Nunca float (regla del modelo). */
export type COP = number;

export type ActiveRole = 'LEARNER' | 'TUTOR';

export interface Category {
  id: ID;
  name: string; // Académico, Artístico, Deportivo
}

export interface Subject {
  id: ID;
  categoryId: ID;
  name: string;
}

/** Franja que se repite cada semana. `weekday`: 0 lunes ... 6 domingo, o null para todos los días. Horas "HH:MM" (hora de Bogotá). */
export interface AvailabilitySlot {
  id: ID;
  weekday: number | null;
  startTime: string;
  endTime: string;
}

/** Revisión de la administración. Los perfiles de ejemplo (sin el campo) cuentan como aprobados. */
export type TutorApproval = 'PENDING' | 'APPROVED' | 'REJECTED';

export interface TutorProfile {
  id: ID;
  accountId: ID;
  bio: string;
  active: boolean;
  approvalStatus?: TutorApproval;
  /** Motivo del rechazo. Solo lo trae el propio perfil, nunca el público. */
  reviewNote?: string;
  subjectIds: ID[];
  availability: AvailabilitySlot[];
}

export interface Account {
  id: ID;
  fullName: string;
  institutionalEmail: string;
  faculty?: string;
  /** Programa académico, p. ej. Ingeniería de Sistemas y Computación. Vacío si no lo indica. */
  program?: string;
  /** Semestre que cursa (1 a 20). null si no lo indica. */
  semester?: number | null;
  /** Teléfono privado: solo lo ve la propia persona (y la contraparte de una tutoría programada). */
  phone?: string;
  activeRole: ActiveRole;
  interestCategoryIds: ID[];
  tutorProfile?: TutorProfile;
  createdAt: ISODateTime;
  /** Puede administrar la plataforma (sección /admin). Solo lectura desde el front. */
  isAdmin: boolean;
  /** Tutorías realizadas como tutor (sesiones realizadas). Dato real. */
  completedTutorings: number;
  /** Promedio real de calificaciones visibles (null si aún no tiene reseñas) y cuántas son. */
  ratingAvg: number | null;
  ratingCount: number;
}

/** Estado de los datos sintéticos de prueba (cuentas demo.* y sus publicaciones). */
export interface SyntheticDataStatus {
  enabled: boolean;
  demoAccounts: number;
  demoPosts: number;
}

/** Vista pública reducida de una cuenta (lo que otros usuarios ven). Nunca incluye correo ni teléfono. */
export interface PublicAccount {
  id: ID;
  fullName: string;
  faculty?: string;
  hasTutorProfile: boolean;
}

/** Reputación real: tutorías realizadas como tutor y promedio de reseñas (null si no hay, nunca 0). */
export interface TutorReputation {
  completedTutorings: number;
  ratingAvg: number | null;
  ratingCount: number;
}

/** Perfil público completo de una cuenta (GET /accounts/<id>/). */
export interface PublicAccountDetail extends PublicAccount, TutorReputation {
  program?: string;
  semester?: number | null;
  tutorProfile?: TutorProfile;
}

/** REQUEST = un aprendiz pide ayuda. OFFER = un tutor ofrece una sesión (con cupo). */
export type PostType = 'REQUEST' | 'OFFER';
export type Modality = 'IN_PERSON' | 'VIRTUAL';
/** DECLINED: el tutor rechazó una solicitud directa. */
export type PostStatus = 'OPEN' | 'FULL' | 'CANCELLED' | 'EXPIRED' | 'DECLINED';

export interface Post {
  id: ID;
  authorId: ID;
  type: PostType;
  subjectId: ID;
  title: string;
  description: string;
  modality: Modality;
  /** Obligatorio si la modalidad es presencial (BR-04). */
  place?: string;
  /** Presupuesto TOTAL de la sesión en COP, no por hora (BR-05). */
  price: COP;
  /** 1 para REQUEST; >= 1 para OFFER (clases grupales). */
  capacity: number;
  startsAt: ISODateTime;
  endsAt: ISODateTime;
  status: PostStatus;
  publishedAt: ISODateTime;
  /** Solo en solicitudes directas: el tutor al que se le pidió (no aparecen en la cartelera). */
  targetTutorId?: ID | null;
}

/**
 * No se aparta cupo: o se paga y se confirma, o no se recibe nada.
 * RELEASED: la postulación quedó liberada (texto "Liberada").
 */
export type ResponseStatus = 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'WITHDRAWN' | 'RELEASED';

/** Postulación (tutor → REQUEST) o inscripción (aprendiz → OFFER). */
export interface PostResponse {
  id: ID;
  postId: ID;
  responderId: ID;
  message: string;
  status: ResponseStatus;
  createdAt: ISODateTime;
  respondedAt?: ISODateTime;
  /** Último cambio de estado (desde /responses/mine/). */
  statusChangedAt?: ISODateTime;
}

/** Lo que devuelve postularse a una solicitud o tomar un cupo gratis de una oferta. */
export interface ResponseResult {
  id: ID;
  postId: ID;
  status: ResponseStatus;
  price: COP;
}

export type SessionStatus = 'SCHEDULED' | 'COMPLETED' | 'CANCELLED';
export type ParticipantRole = 'TUTOR' | 'LEARNER';

export interface SessionParticipant {
  accountId: ID;
  role: ParticipantRole;
}

export interface TutoringSession {
  id: ID;
  postId: ID;
  participants: SessionParticipant[];
  placeOrLink?: string;
  status: SessionStatus;
  createdAt: ISODateTime;
}

/** Línea de tiempo de una tutoría en Historial (solo pasadas/canceladas en /sessions/mine/). */
export interface SessionTimelineEvent {
  at: ISODateTime;
  kind: string;
  text: string;
}

export interface SessionTimeline {
  scheduledLabel: string;
  subjectName: string;
  tutorLabel: string;
  events: SessionTimelineEvent[];
}

/** Publicación enriquecida para pintar en la UI. */
export interface PostView extends Post {
  author: PublicAccount;
  subject: Subject;
  category: Category;
  responseCount: number;
  acceptedCount: number;
  /**
   * Solo en la vista del autor: hay inscritos o pagos. Con ellos, el precio, el horario y el cupo quedan bloqueados
   * (issue #93, punto 6). Sin la marca se trata como sin inscritos, pero el servidor vuelve a revisar.
   */
  hasEnrollments?: boolean;
}

export interface PostResponseView extends PostResponse {
  responder: PublicAccount & TutorReputation;
}

/** Con quién es la tutoría. El correo se comparte solo entre participantes (Ley 1581). */
export interface SessionCounterpart extends PublicAccount {
  /** Vacío si no se puede invitar (p. ej. cuentas de ejemplo). */
  institutionalEmail: string;
  /** Solo en tutorías programadas y solo para quien participa en ellas. */
  phone?: string;
  /** HU-21: lo que yo respondí de su asistencia. null: todavía no respondí. */
  attended?: boolean | null;
}

export interface SessionView extends TutoringSession {
  post: PostView;
  counterparts: SessionCounterpart[];
  myRole: ParticipantRole;
  timeline?: SessionTimeline | null;
  /**
   * Aprendiz real con una tutoría de precio aún sin pagar: no hay calendario ni chat.
   * Lo calcula el backend (payments/guard.py). Sin la marca se trata como abierta.
   */
  paymentRequired?: boolean;
  /** Mi reseña de esta tutoría, si ya la escribí. */
  myReview?: MyReview | null;
  /** HU-21: lo que dijeron de mí. true si alguien dijo que asistí, false si solo dijeron que no, null si nadie respondió. */
  myAttendance?: boolean | null;
  /** HU-21: hasta cuándo se puede responder por la asistencia (se abre a la hora de inicio). */
  attendanceClosesAt?: ISODateTime;
  /** Marcas «no asistió» que me pusieron en esta tutoría, con su apelación (issue #93, punto 2). */
  myAbsenceAppeals?: AbsenceAppeal[];
}

/** Estado de una apelación: en revisión, mantenida por el administrador o retirada. */
export type AppealStatus = 'PENDING' | 'UPHELD' | 'REVOKED';

/** Una marca «no asistió» que me pusieron, y lo que puedo hacer con ella. */
export interface AbsenceAppeal {
  reportId: ID;
  /** null si todavía no la apelé. */
  appealStatus: AppealStatus | null;
  appealText: string;
  canAppeal: boolean;
  appealClosesAt: ISODateTime;
}

/** Apelación de una marca «no asistió», tal como la ve el administrador. */
export interface AdminAttendanceAppeal {
  id: ID;
  status: AppealStatus;
  text: string;
  createdAt: ISODateTime;
  sessionId: ID;
  postTitle: string;
  subject: string;
  startsAt: ISODateTime;
  reporterName: string;
  attendeeName: string;
  markedAt: ISODateTime;
  resolvedAt: ISODateTime | null;
  resolvedBy: string | null;
  resolutionNote: string;
}

/** RF-34: inasistencias recientes y hasta cuándo no se pueden agendar tutorías nuevas (null: se puede). */
export interface AttendanceStanding {
  absences: number;
  limit: number;
  periodDays: number;
  blockedUntil: ISODateTime | null;
}

export type ReviewStatus = 'VISIBLE' | 'HIDDEN';

/** La reseña tal como la ve quien la escribió. */
export interface MyReview {
  id: ID;
  rating: number;
  comment: string;
  status: ReviewStatus;
  createdAt: ISODateTime;
}

/** Reseña pública de un tutor: el nombre sale abreviado ("Laura G."). */
export interface PublicReview {
  id: ID;
  sessionId: ID;
  rating: number;
  comment: string;
  reviewerName: string;
  createdAt: ISODateTime;
}

export interface TutorReviews {
  average: number | null;
  count: number;
  results: PublicReview[];
}

/** Reseña vista por la administración, para moderar. */
export interface AdminReview {
  id: ID;
  sessionId: ID;
  postTitle: string;
  reviewer: string;
  tutor: string;
  tutorId: ID;
  rating: number;
  comment: string;
  status: ReviewStatus;
  moderationReason: string;
  moderatedBy?: string | null;
  moderatedAt?: ISODateTime | null;
  createdAt: ISODateTime;
}

export type NotificationKind =
  | 'REQUEST_RECEIVED' | 'APPLICATION_RECEIVED' | 'SEAT_TAKEN' | 'REQUEST_ACCEPTED' | 'REQUEST_DECLINED'
  | 'APPLICATION_ACCEPTED' | 'APPLICATION_NOT_CHOSEN' | 'WAITLIST_PROMOTED' | 'SESSION_CANCELLED' | 'LEARNER_LEFT'
  | 'SESSION_RESCHEDULED' | 'REMINDER_24H' | 'REMINDER_1H';

/** Aviso dentro de la app (centro de notificaciones). `link` es una ruta del front. */
export interface AppNotification {
  id: ID;
  kind: NotificationKind;
  title: string;
  body: string;
  link: string;
  read: boolean;
  createdAt: ISODateTime;
}

export interface NotificationList {
  unreadCount: number;
  results: AppNotification[];
}

/** Mensaje del chat de una tutoría. El servidor ya ocultó teléfonos, correos y números largos. */
export interface ChatMessage {
  id: ID;
  sessionId: ID;
  senderId: ID;
  senderName: string;
  mine: boolean;
  body: string;
  wasFiltered: boolean;
  createdAt: ISODateTime;
  /** Solo al enviar: aviso para quien escribió si se ocultó algo. */
  notice?: string;
}

/** WAITING: sigo en la fila. PROMOTED: me dieron el cupo. */
export interface WaitlistEntry {
  id: ID;
  postId: ID;
  status: 'WAITING' | 'PROMOTED';
  /** Lugar en la fila (1 = el siguiente). Solo mientras espera. */
  position: number | null;
  createdAt: ISODateTime;
  post: PostView;
}

export type PaymentState = 'NOT_PAID' | 'PENDING' | 'PAID' | 'DECLINED' | 'REFUND_PENDING' | 'REFUNDED';

export interface PaymentRecord {
  id: ID;
  sessionId: ID;
  payerId: ID;
  amount: COP;
  currency: string;
  /** Estado de Wompi: PENDING, APPROVED, DECLINED, VOIDED o ERROR. */
  status: string;
  refundStatus: string;
  createdAt: ISODateTime;
  paidAt?: ISODateTime | null;
}

/** Pago que hay que devolver (cancelación, entrega de cupo, cobro duplicado o tardío). Lo ve el administrador. */
export interface AdminRefund {
  id: ID;
  sessionId: ID | null;
  payerId: ID;
  payerName: string;
  /** Correo institucional de quien pagó. Solo llega a este panel de administración. */
  payerEmail: string;
  /** Teléfono de quien pagó; vacío si no lo registró. Solo llega a este panel de administración. */
  payerPhone: string;
  reference: string;
  amount: COP;
  currency: string;
  /** Estado de Wompi del cobro: APPROVED para los que llegan a este panel. */
  status: string;
  /** PENDING: esperando revisión del administrador. PROCESSING: Wompi lo está devolviendo. */
  refundStatus: 'PENDING' | 'PROCESSING' | string;
  /** Motivo registrado en un intento anterior que no devolvió, si lo hubo. */
  refundError: string;
  createdAt: ISODateTime;
  paidAt?: ISODateTime | null;
}

export interface SessionPayments {
  sessionId: ID;
  price: COP;
  currency: string;
  payments: PaymentRecord[];
  /** Solo para el aprendiz. */
  myStatus?: PaymentState;
}

/**
 * Estado de pago de una publicación con precio (oferta o solicitud), visto por quien debe pagar.
 * my_status: NOT_PAID (incluye un pago pendiente, porque no se aparta cupo) | PAID | DECLINED | REFUND_PENDING | REFUNDED.
 */
export interface PostPayment {
  postId: ID;
  price: COP;
  currency: string;
  myStatus: PaymentState;
  /** Tutoría ya agendada cuando el pago se confirma; null mientras no exista. */
  sessionId: ID | null;
}

export interface CheckoutLink {
  paymentId: ID;
  amount: COP;
  /** Página de pago de Wompi, ya firmada por el servidor. */
  checkoutUrl: string;
}

/** Perfil de tutor pendiente de revisión, tal como lo ve la administración. */
export interface TutorReview {
  /** Id de la cuenta. */
  id: ID;
  /** Solo en la respuesta de rechazar: tutorías futuras canceladas (issue #93, punto 3). */
  cancelledSessions?: number;
  fullName: string;
  institutionalEmail: string;
  faculty?: string;
  program?: string;
  bio: string;
  subjects: string[];
  approvalStatus: TutorApproval;
  reviewNote: string;
  reviewedAt?: ISODateTime | null;
  reviewedBy?: string | null;
}

/** Una cuenta en el panel de administración (listado y activación). */
export interface AdminAccount {
  id: ID;
  fullName: string;
  email: string;
  faculty: string;
  program: string;
  /** Rol activo: LEARNER o TUTOR. */
  role: string;
  isActive: boolean;
  /** Solo en la respuesta de desactivar: cuántas tutorías futuras se cancelaron (issue #93, punto 1). */
  cancelledSessions?: number;
  /** Cuentas de administración: no se pueden desactivar. */
  protected: boolean;
  tutorStatus: TutorApproval | null;
  dateJoined: string;
}

/** Materia del catálogo con cuántas publicaciones y tutores la usan (para decidir si se puede borrar). */
export interface AdminSubject {
  id: ID;
  categoryId: ID;
  categoryName: string;
  name: string;
  posts: number;
  tutors: number;
}

export interface SubjectDraft {
  name: string;
  categoryId: ID;
}

export interface AuditEntry {
  id: ID;
  actorLabel: string;
  action: string;
  actionLabel: string;
  targetLabel: string;
  detail: string;
  createdAt: ISODateTime;
}

/** Una página de una lista paginada del backend (`page` y `page_size` en la petición). */
export interface Page<T> {
  count: number;
  page: number;
  pageSize: number;
  results: T[];
}

export interface AuditPage {
  count: number;
  page: number;
  pageSize: number;
  results: AuditEntry[];
}

export interface SubjectMetric {
  subjectId: ID;
  subject: string;
  category: string;
  total: number;
  completed: number;
  cancelled: number;
  cancellationRate: number;
}

/** Tutor con sus tutorías del periodo y cuántas se cancelaron. */
export interface TutorMetric {
  tutorId: ID;
  tutor: string;
  total: number;
  completed: number;
  cancelled: number;
  cancellationRate: number;
}

export interface AdminMetrics {
  users: { total: number; newInPeriod: number | null; tutorsApproved: number; tutorsPending: number; tutorsRejected: number };
  sessions: {
    total: number; scheduled: number; completed: number; cancelled: number; cancellationRate: number;
    bySubject: SubjectMetric[]; byTutor: TutorMetric[];
  };
  /** Cobros de las tutorías del filtro. En pesos. */
  revenue: { collected: COP; paidSeats: number; averageTicket: COP; refunded: COP; refundPending: COP };
  cancellations: { sessionsCancelled: number; rate: number; postsWithdrawn: number; bySubject: SubjectMetric[] };
  filters: { subjectId: ID | null; tutorId: ID | null; status: SessionStatus | null };
  /** Opciones para los filtros: solo materias y tutores con tutorías en el periodo. */
  options: { subjects: { id: ID; name: string }[]; tutors: { id: ID; name: string }[] };
}

export type TimelineKind =
  | 'PUBLICACION' | 'POSTULACION' | 'PAGO' | 'TUTORIA' | 'CANCELACION' | 'REPROGRAMACION'
  | 'RESENA' | 'REEMBOLSO' | 'PAGO_TUTOR' | 'ADMIN';

export interface TimelineEvent {
  /** ISO 8601, o null si no hay fecha guardada (se muestra al final). */
  at: string | null;
  kind: TimelineKind;
  label: string;
  detail: string;
  actor: string;
}

export interface PostTimeline {
  post: { id: ID; title: string; type: PostType; status: PostStatus; author: string; subject: string; price: COP; capacity: number; startsAt: ISODateTime };
  sessions: { id: ID; status: SessionStatus }[];
  events: TimelineEvent[];
}

/** Publicación en la lista para elegir cuál revisar. */
export interface TimelinePostRow {
  id: ID;
  title: string;
  type: PostType;
  status: PostStatus;
  author: string;
  subject: string;
  startsAt: ISODateTime;
  publishedAt: ISODateTime;
}

/** Respuesta del asistente de búsqueda: lo que entendió y qué encontró de verdad. */
export interface AssistantResult {
  understood: string[];
  /** Condiciones que tuvo que soltar para encontrar algo (horario, presupuesto). */
  relaxed: string[];
  message: string;
  tutors: (TutorCard & { reasons: string[] })[];
  offers: PostView[];
}

/** Tutor tal como aparece en la búsqueda y en su perfil público. */
export interface TutorCard extends PublicAccountDetail {
  tutorProfile: TutorProfile;
}

export interface TutorFilters {
  subjectId?: ID;
  text?: string;
  /** "0" (lunes) a "6" (domingo): tutores con una franja ese día o con franja de todos los días. */
  weekday?: string;
}

export interface PostFilters {
  type?: PostType;
  categoryId?: ID;
  subjectId?: ID;
  modality?: Modality;
  text?: string;
  /** Publicaciones de una persona (incluye llenas y vencidas, no canceladas). */
  authorId?: ID;
}

/* ---------- Pago manual a tutores (backend/payments/payouts.py) ---------- */

export type PayoutStatus = 'PENDING_OPINIONS' | 'IN_REVIEW' | 'APPROVED' | 'REJECTED' | 'SENT';

export interface PayoutEvidence {
  id: ID;
  kind: 'PHOTO' | 'DOCUMENT';
  originalName: string;
  sizeBytes: number;
  contentType: string;
}

/** Solicitud de pago tal como la ve el tutor que la pidió. */
export interface PayoutRequestView {
  id: ID;
  status: PayoutStatus;
  statusLabel: string;
  /** Pesos COP cobrados a los aprendices de la tutoría. */
  amount: COP;
  /** Pesos COP que recibe el tutor: el 70 % de lo cobrado, redondeado hacia abajo. */
  tutorAmount: COP;
  currency: string;
  summary: string;
  /** Aprendices que pagaron y deben dejar su opinión, y cuántos ya la dejaron. */
  expectedCount: number;
  receivedCount: number;
  rejectionReason: string;
  sentOn: string | null;
  transferReference: string;
  createdAt: ISODateTime;
  evidences: PayoutEvidence[];
}

/** Lo que el tutor ve de una tutoría: si puede pedir el pago y, si ya lo pidió, la solicitud. */
export interface TutorPayoutView {
  sessionId: ID;
  price: COP;
  currency: string;
  /** Aprendices con un cobro vigente en esta tutoría. */
  payingLearners: number;
  canRequest: boolean;
  payout: PayoutRequestView | null;
}

/** Lo que el aprendiz ve de una tutoría: si pagó y si su opinión es necesaria para el pago del tutor. */
export interface LearnerPayoutView {
  sessionId: ID;
  paid: boolean;
  opinion: { required: boolean; done: boolean; reviewId: ID | null; rating: number | null };
}

/** Solicitud para el administrador: incluye quién la pide y el registro de sus decisiones. */
export interface AdminPayout extends PayoutRequestView {
  sessionId: ID;
  postTitle: string;
  tutorId: ID;
  tutorName: string;
  tutorEmail: string;
  reviewedBy: string | null;
  sentBy: string | null;
}
