/**
 * Puertos: lo que la interfaz necesita, sin decir cómo se obtiene.
 * Hay dos adaptadores (mock en memoria y HTTP contra Django) y el
 * contenedor (infrastructure/container.ts) elige uno.
 */
import type {
  AdminRefund,
  Account, AdminMetrics, AttendanceStanding, AdminReview, MyReview, NotificationList, ReviewStatus, TutorReviews, AssistantResult, AdminAccount, AdminSubject, AuditPage, Category, Page, SubjectDraft, ChatMessage, CheckoutLink, ID, PostFilters,
  PostResponseView, PostView, SessionPayments, SessionView, Subject, SyntheticDataStatus,
  TutorApproval, TutorCard, TutorFilters, TutorProfile, TutorReview, PublicAccountDetail, WaitlistEntry,
  AdminPayout, LearnerPayoutView, PayoutStatus, TutorPayoutView,
  PostPayment, ResponseResult, PostTimeline, SessionStatus, TimelinePostRow,
  AdminAttendanceAppeal, AppealStatus,
} from './types';
import type { AccountDetailsDraft, DirectRequestDraft, PostDraft } from './rules';
import type { CalendarEvent } from './calendar';
import type { AssistantMessageInput, AssistantReply, ConfirmOutcome } from './assistant';

/**
 * La Nacional autentica con Google Workspace (@unal.edu.co), así que no hay contraseñas propias.
 * El front recibe un ID token de Google ("credential") y el backend lo verifica.
 */
export type SignInResult =
  | { status: 'signed-in'; account: Account }
  /** Primera vez: falta el consentimiento (Ley 1581) y completar el perfil. */
  | { status: 'needs-sign-up'; signUpToken: string; fullName: string; institutionalEmail: string };

export interface SignUpInput {
  signUpToken: string;
  fullName: string;
  faculty?: string;
  interestCategoryIds: ID[];
  consent: boolean;
}

export interface AuthRepository {
  /** null si no hay sesión o ya no es válida. Lanza si el servidor no responde: eso no cierra la sesión. */
  currentAccount(): Promise<Account | null>;
  signInWithGoogle(credential: string): Promise<SignInResult>;
  completeSignUp(input: SignUpInput): Promise<Account>;
  /** Ingreso escribiendo el correo, sin Google. Solo en desarrollo. */
  emailSignIn?(email: string): Promise<SignInResult>;
  /** Ingreso de administración con usuario y contraseña (no usa Google). Solo con el servidor real. */
  adminSignIn?(username: string, password: string): Promise<SignInResult>;
  logout(): Promise<void>;
}

/** Botón oficial "Continuar con Google" (Google Identity Services). */
export interface IdentityProvider {
  readonly enabled: boolean;
  /** Dibuja el botón dentro de `el`. Devuelve una función para limpiarlo. */
  mountButton(el: HTMLElement, onCredential: (credential: string) => void, onError: (message: string) => void): Promise<() => void>;
}

export type CalendarSyncResult = { status: 'created' | 'updated' | 'already-there'; link?: string; meetLink?: string };

export interface CalendarSyncOptions {
  /** Sin ventana de Google: si no hay permiso vigente, falla con CALENDAR_NEEDS_CONSENT (o, al quitar, devuelve false). */
  silent?: boolean;
}

/**
 * Calendario del usuario (Google Calendar). Todo va con la cuenta (correo institucional): el permiso y las
 * marcas de lo sincronizado son de cada cuenta, no del navegador.
 */
export interface CalendarPort {
  readonly enabled: boolean;
  /** Hay permiso vigente para esta cuenta en este navegador. No abre ventana. */
  hasAccess(account: string): boolean;
  /**
   * Pide el permiso de Google para la cuenta. Debe llamarse directo desde un clic: puede abrir la ventana de Google.
   */
  connect(account: string): Promise<void>;
  /**
   * Crea o actualiza el evento e invita a los demás participantes.
   * Sin `silent`, puede abrir la ventana de permisos (llamar desde un clic).
   */
  addEvent(event: CalendarEvent, account: string, opts?: CalendarSyncOptions): Promise<CalendarSyncResult>;
  /** Borra el evento si esta cuenta lo había sincronizado desde este navegador. Devuelve si lo borró. */
  removeEvent(event: Pick<CalendarEvent, 'id' | 'sessionId'>, account: string, opts?: CalendarSyncOptions): Promise<boolean>;
  /** Enlace al evento si esta cuenta ya lo sincronizó desde este navegador. */
  syncedLink(sessionId: string, account: string): string | null;
  /** Inicio guardado al sincronizar (para detectar reprogramaciones). */
  syncedStartsAt(sessionId: string, account: string): string | null;
  /** Ids de las tutorías que esta cuenta tiene sincronizadas desde este navegador (para quitar las huérfanas). */
  syncedSessionIds(account: string): string[];
  /** Al cerrar sesión: olvida el permiso de Google de este navegador. */
  forgetAccess(): void;
  /**
   * Google rechazó el permiso de esta cuenta (token revocado o vencido) y todavía no se reconectó.
   * Lo que se sincronizó antes puede estar desactualizado en Google Calendar (issue #93, punto 7).
   */
  credentialBroken(account: string): boolean;
  /** Avisa cuando cambia el estado del calendario (p. ej. al reconectar). Devuelve la función para dejar de escuchar. */
  onChange(listener: () => void): () => void;
}

export interface CatalogRepository {
  categories(): Promise<Category[]>;
  subjects(): Promise<Subject[]>;
}

export interface PostRepository {
  list(filters?: PostFilters): Promise<PostView[]>;
  /** Una página de la cartelera con su total (`count`). Páginas desde 1. */
  listPage(filters: PostFilters, page: number, pageSize: number): Promise<Page<PostView>>;
  get(id: ID): Promise<PostView>;
  create(authorId: ID, draft: PostDraft): Promise<PostView>;
  cancel(actorId: ID, postId: ID): Promise<void>;
  responses(actorId: ID, postId: ID): Promise<PostResponseView[]>;
  /** Postula a una solicitud (queda PENDING) o toma un cupo gratis de una oferta (queda ACCEPTED). Una oferta con precio no toma cupo: se paga con checkoutOffer. */
  respond(actorId: ID, postId: ID, message: string): Promise<ResponseResult>;
  withdraw(actorId: ID, responseId: ID): Promise<void>;
  /** Elige una postulación y verifica cruces (BR-09, BR-10). Si la solicitud tiene precio, la elección se confirma pagando (checkoutRequest). */
  accept(actorId: ID, responseId: ID): Promise<void>;
  myResponses(actorId: ID): Promise<(PostResponseView & { post: PostView })[]>;
  /** Solicitud directa a un tutor, dentro de su disponibilidad (HU-08). */
  requestTutor(authorId: ID, tutorId: ID, draft: DirectRequestDraft): Promise<PostView>;
  /** Solicitudes directas que esperan mi respuesta como tutor (HU-09). */
  incoming(tutorId: ID): Promise<PostView[]>;
  /**
   * Edita una publicación (issue #93, punto 6). Título, descripción, lugar y materia siempre; precio, horario y cupo
   * solo sin inscritos ni pagos (si no, el servidor responde LOCKED). No cambia tipo ni modalidad.
   */
  update(actorId: ID, postId: ID, changes: PostEditChanges): Promise<PostView>;
  /** El tutor acepta (se agenda, BR-10) o rechaza una solicitud directa (HU-10). */
  answer(tutorId: ID, postId: ID, accept: boolean): Promise<void>;
}

export interface SessionRepository {
  mine(accountId: ID): Promise<SessionView[]>;
  cancel(accountId: ID, sessionId: ID): Promise<void>;
  /** HU-21: digo si la otra parte (`attendeeId`) asistió. Una sola vez, desde el inicio hasta 48 h después del fin. */
  reportAttendance(accountId: ID, sessionId: ID, attendeeId: ID, attended: boolean): Promise<void>;
  /** RF-34: mis inasistencias recientes y si puedo agendar tutorías nuevas. */
  attendanceStanding(accountId: ID): Promise<AttendanceStanding>;
  /** Issue #93, punto 2: apelo una marca «no asistió» que se hizo sobre mí. Una vez, dentro de 7 días, con un texto corto. */
  appealAbsence(accountId: ID, reportId: ID, text: string): Promise<void>;
}

export interface ProfileRepository {
  publicAccount(id: ID): Promise<PublicAccountDetail>;
  searchTutors(filters?: TutorFilters): Promise<TutorCard[]>;
  /** Una página de la búsqueda de tutores con su total (`count`). Páginas desde 1. */
  searchTutorsPage(filters: TutorFilters, page: number, pageSize: number): Promise<Page<TutorCard>>;
  saveTutorProfile(accountId: ID, profile: Pick<TutorProfile, 'bio' | 'subjectIds' | 'availability' | 'active'>): Promise<Account>;
  /** Programa, semestre y teléfono de la propia cuenta. El teléfono es privado (ver types.ts). */
  saveAccountDetails(accountId: ID, details: AccountDetailsDraft): Promise<Account>;
  setActiveRole(accountId: ID, role: Account['activeRole']): Promise<Account>;
  /**
   * Descarga mis datos (perfil, historial, reseñas y pagos) en JSON o CSV (issue #93, punto 5).
   * Va con la sesión de quien lo pide: no hay enlace público.
   */
  exportMyData(format: 'json' | 'csv'): Promise<Blob>;
}

/** Lo que el autor puede cambiar de una publicación ya creada (issue #93, punto 6). Solo se envían los campos cambiados. */
export interface PostEditChanges {
  subjectId?: ID;
  title?: string;
  description?: string;
  place?: string;
  price?: number;
  capacity?: number;
  startsAt?: string;
  endsAt?: string;
}

export interface MetricsFilters {
  from?: string;
  to?: string;
  includeDemo?: boolean;
  subjectId?: ID;
  tutorId?: ID;
  status?: SessionStatus;
}

export interface AdminRepository {
  /** Solo cuentas con isAdmin; el resto recibe 403. */
  syntheticData(): Promise<SyntheticDataStatus>;
  /** Activa (carga datos demo) o desactiva (borra las cuentas demo.*). Idempotente. */
  setSyntheticDataEnabled(enabled: boolean): Promise<SyntheticDataStatus>;
  /** Perfiles de tutor activados, por estado de revisión. */
  tutors(status: TutorApproval): Promise<TutorReview[]>;
  /** Aprueba o rechaza. Rechazar exige un motivo de al menos 5 caracteres, que verá el tutor. */
  reviewTutor(accountId: ID, decision: { approve: boolean; reason: string }): Promise<TutorReview>;
  audit(filters?: { action?: string; page?: number }): Promise<AuditPage>;
  /** Cuentas por nombre o correo (vacío: todas), de la más reciente. Páginas desde 1. */
  accounts(filters?: { q?: string; page?: number }): Promise<Page<AdminAccount>>;
  /** Activa o desactiva una cuenta. No se desactiva a un administrador ni a una misma. */
  setAccountActive(id: ID, active: boolean, reason?: string): Promise<AdminAccount>;
  /** Todas las materias del catálogo con su uso. */
  subjects(): Promise<AdminSubject[]>;
  createSubject(draft: SubjectDraft): Promise<AdminSubject>;
  updateSubject(id: ID, draft: SubjectDraft): Promise<AdminSubject>;
  /** Borra una materia sin uso. Con publicaciones o tutores, el servidor responde 409. */
  deleteSubject(id: ID): Promise<void>;
  /** Tablero de métricas. Materia, tutor y estado acotan tutorías, cobros y cancelaciones. */
  metrics(filters?: MetricsFilters): Promise<AdminMetrics>;
  /** Publicaciones recientes para elegir cuál revisar (texto opcional: título, autor o materia). */
  timelinePosts(text?: string): Promise<TimelinePostRow[]>;
  /** Todo lo que pasó con una publicación: postulaciones, pagos, cancelaciones, reseñas, reembolsos y pagos a tutor. */
  timeline(postId: ID): Promise<PostTimeline>;
  /** Reseñas para moderar, con filtro opcional por estado. */
  reviews(status?: ReviewStatus): Promise<AdminReview[]>;
  /** Oculta (motivo de al menos 5 caracteres) o restaura una reseña. Ocultas no cuentan en el promedio. */
  moderateReview(id: ID, decision: { hide: boolean; reason?: string }): Promise<AdminReview>;
  /** Apelaciones de marcas «no asistió», por estado (por defecto en revisión). Issue #93, punto 2. */
  attendanceAppeals(status?: AppealStatus): Promise<AdminAttendanceAppeal[]>;
  /** Mantiene (UPHOLD) o retira (REVOKE) la marca. El motivo tiene al menos 5 caracteres y lo ven ambas partes. */
  resolveAttendanceAppeal(id: ID, decision: { uphold: boolean; note: string }): Promise<AdminAttendanceAppeal>;
  /** Solicitudes de pago a tutores, por estado (las más nuevas primero). Sin filtro, todas. */
  payouts(status?: PayoutStatus): Promise<AdminPayout[]>;
  /** Aprueba una solicitud en revisión. Falla si el cobro cambió desde que el tutor la pidió. */
  approvePayout(id: ID): Promise<AdminPayout>;
  /** Rechaza una solicitud en revisión. El motivo (10 a 300 caracteres) lo verá el tutor. */
  rejectPayout(id: ID, reason: string): Promise<AdminPayout>;
  /** Marca una solicitud aprobada como transferida. `sentOn` es AAAA-MM-DD y no puede ser futura. */
  markPayoutSent(id: ID, sentOn: string, reference: string): Promise<AdminPayout>;
  /** Descarga una evidencia. Requiere sesión de administrador: no hay enlace público. */
  payoutEvidence(payoutId: ID, evidenceId: ID): Promise<Blob>;
  /** Pagos por devolver: pendientes de revisión o en curso. La plataforma no devuelve dinero por su cuenta. */
  refunds(): Promise<AdminRefund[]>;
  /** Marca como devuelto un pago que la administración devolvió por fuera (panel de Wompi o transferencia). Una sola vez. */
  markRefunded(paymentId: ID): Promise<AdminRefund>;
}

export interface ReviewsRepository {
  /** Promedio y reseñas visibles de un tutor (público). */
  forTutor(tutorId: ID): Promise<TutorReviews>;
  /** El aprendiz califica al tutor de una tutoría realizada (1 a 5). Una sola vez por tutoría. */
  create(sessionId: ID, rating: number, comment: string): Promise<MyReview>;
}

export interface NotificationsRepository {
  list(): Promise<NotificationList>;
  /** Solo el contador, para el menú. */
  unreadCount(): Promise<number>;
  markRead(id: ID): Promise<void>;
  markAllRead(): Promise<void>;
}

export interface ChatRepository {
  /** Los últimos mensajes, o solo los posteriores a `afterId`. */
  list(sessionId: ID, afterId?: ID): Promise<ChatMessage[]>;
  send(sessionId: ID, body: string): Promise<ChatMessage>;
}

export interface FavoritesRepository {
  /** Tutores que sigo (solo aprobados). */
  list(): Promise<TutorCard[]>;
  /** Clases abiertas de esos tutores. */
  offers(): Promise<PostView[]>;
  follow(tutorId: ID): Promise<void>;
  unfollow(tutorId: ID): Promise<void>;
}

export interface WaitlistRepository {
  /** Mis esperas. Las que ya me dieron cupo vienen como PROMOTED. */
  mine(): Promise<WaitlistEntry[]>;
  join(postId: ID): Promise<void>;
  leave(postId: ID): Promise<void>;
  /** Entrego mi cupo en una clase que no ha empezado; pasa al primero de la fila. */
  giveUpSeat(postId: ID): Promise<void>;
}

export interface PaymentsRepository {
  /** Pago de una tutoría ya agendada (caso legado). Falla con PAYMENTS_DISABLED si el comercio no configuró Wompi. */
  checkout(sessionId: ID): Promise<CheckoutLink>;
  forSession(sessionId: ID): Promise<SessionPayments>;
  /**
   * Al volver del checkout de una tutoría agendada: el servidor le pregunta a Wompi cómo quedó el pago
   * (no depende del webhook) y devuelve lo mismo que `forSession`. `transactionId` es el `id` que Wompi
   * agrega a la dirección de regreso.
   */
  confirm(sessionId: ID, transactionId?: string): Promise<SessionPayments>;
  /** Tomar un cupo de una oferta con precio: no aparta nada, lleva directo a Wompi. */
  checkoutOffer(postId: ID): Promise<CheckoutLink>;
  /** Pagar la postulación elegida (solicitud abierta) o la aceptada por el tutor (solicitud directa). */
  checkoutRequest(responseId: ID): Promise<CheckoutLink>;
  /** Estado de pago de una publicación con precio (oferta o solicitud). */
  postStatus(postId: ID): Promise<PostPayment>;
  /** Al volver de Wompi: consulta el pago de la publicación y, si se aprobó, confirma el cupo si hay capacidad. */
  confirmPost(postId: ID, transactionId?: string): Promise<PostPayment>;
}

/** Pago manual a tutores: lo que ve cada persona de su tutoría. La opinión del aprendiz es su reseña (ReviewsRepository). */
export interface PayoutsRepository {
  /** Solo el tutor de la tutoría. Si la tutoría ya se realizó y hay pagos, puede pedir su pago. */
  tutorView(sessionId: ID): Promise<TutorPayoutView>;
  /** Solicitud del tutor: descripción de la práctica (20 a 1000 caracteres) y 1 a 8 archivos, al menos una foto. */
  request(sessionId: ID, input: PayoutRequestInput): Promise<TutorPayoutView>;
  /** Solo el aprendiz de la tutoría. */
  learnerView(sessionId: ID): Promise<LearnerPayoutView>;
}

export interface PayoutRequestInput {
  summary: string;
  files: File[];
}

export interface AssistantRepository {
  /** Búsqueda en lenguaje natural sobre tutores y clases reales. Ya no cambia datos. */
  search(query: string): Promise<AssistantResult>;
  /**
   * Mensaje del chat: búsqueda, aclaración, opciones o tarjeta para confirmar. Nunca ejecuta una acción
   * que cambie datos: eso solo lo hace `confirm`, con la tarjeta que la persona vio.
   */
  message(input: AssistantMessageInput): Promise<AssistantReply>;
  /** Ejecuta la tarjeta. Repetir la llamada no vuelve a ejecutar la acción. Pagos: devuelve el enlace de Wompi. */
  confirm(proposalId: ID): Promise<ConfirmOutcome>;
  /** Descarta la tarjeta sin cambiar nada. */
  cancel(proposalId: ID): Promise<void>;
  /** Borra las propuestas guardadas de la persona en el servidor. */
  clearHistory(): Promise<void>;
}

export interface Repositories {
  auth: AuthRepository;
  catalog: CatalogRepository;
  posts: PostRepository;
  sessions: SessionRepository;
  profiles: ProfileRepository;
  admin: AdminRepository;
  chat: ChatRepository;
  favorites: FavoritesRepository;
  waitlist: WaitlistRepository;
  payments: PaymentsRepository;
  payouts: PayoutsRepository;
  assistant: AssistantRepository;
  reviews: ReviewsRepository;
  notifications: NotificationsRepository;
  /** Servicios externos: viven aquí para inyectarlos igual que los repositorios. */
  identity: IdentityProvider;
  calendar: CalendarPort;
}

/** Lo que implementan el mock y el cliente HTTP (los datos propios de la plataforma). */
export type DataRepositories = Omit<Repositories, 'identity' | 'calendar'>;
