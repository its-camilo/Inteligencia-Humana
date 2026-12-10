/**
 * Puertos: lo que la interfaz necesita, sin decir cómo se obtiene.
 * Hay dos adaptadores (mock en memoria y HTTP contra Django) y el
 * contenedor (infrastructure/container.ts) elige uno.
 */
import type {
  Account, Category, ID, PostFilters, PostResponseView, PostView,
  SessionView, Subject, SyntheticDataStatus, TutorCard, TutorFilters, TutorProfile, PublicAccountDetail,
} from './types';
import type { AccountDetailsDraft, DirectRequestDraft, PostDraft } from './rules';
import type { CalendarEvent } from './calendar';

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

/** Calendario del usuario (Google Calendar). */
export interface CalendarPort {
  readonly enabled: boolean;
  /** Hay permiso vigente en este navegador. No abre ventana. */
  hasAccess(): boolean;
  /**
   * Pide el permiso de Google. Debe llamarse directo desde un clic: puede abrir la ventana de Google.
   */
  connect(loginHint?: string): Promise<void>;
  /**
   * Crea o actualiza el evento e invita a los demás participantes.
   * Sin `silent`, puede abrir la ventana de permisos (llamar desde un clic).
   */
  addEvent(event: CalendarEvent, loginHint?: string, opts?: CalendarSyncOptions): Promise<CalendarSyncResult>;
  /** Borra el evento si este navegador lo había sincronizado. Devuelve si lo borró. */
  removeEvent(event: Pick<CalendarEvent, 'id' | 'sessionId'>, loginHint?: string, opts?: CalendarSyncOptions): Promise<boolean>;
  /** Enlace al evento si este navegador ya lo sincronizó. */
  syncedLink(sessionId: string): string | null;
}

export interface CatalogRepository {
  categories(): Promise<Category[]>;
  subjects(): Promise<Subject[]>;
}

export interface PostRepository {
  list(filters?: PostFilters): Promise<PostView[]>;
  get(id: ID): Promise<PostView>;
  create(authorId: ID, draft: PostDraft): Promise<PostView>;
  cancel(actorId: ID, postId: ID): Promise<void>;
  responses(actorId: ID, postId: ID): Promise<PostResponseView[]>;
  respond(actorId: ID, postId: ID, message: string): Promise<void>;
  withdraw(actorId: ID, responseId: ID): Promise<void>;
  /** Acepta una postulación: crea/actualiza la tutoría y verifica cruces (BR-09, BR-10). */
  accept(actorId: ID, responseId: ID): Promise<void>;
  myResponses(actorId: ID): Promise<(PostResponseView & { post: PostView })[]>;
  /** Solicitud directa a un tutor, dentro de su disponibilidad (HU-08). */
  requestTutor(authorId: ID, tutorId: ID, draft: DirectRequestDraft): Promise<PostView>;
  /** Solicitudes directas que esperan mi respuesta como tutor (HU-09). */
  incoming(tutorId: ID): Promise<PostView[]>;
  /** El tutor acepta (se agenda, BR-10) o rechaza una solicitud directa (HU-10). */
  answer(tutorId: ID, postId: ID, accept: boolean): Promise<void>;
}

export interface SessionRepository {
  mine(accountId: ID): Promise<SessionView[]>;
  cancel(accountId: ID, sessionId: ID): Promise<void>;
}

export interface ProfileRepository {
  publicAccount(id: ID): Promise<PublicAccountDetail>;
  searchTutors(filters?: TutorFilters): Promise<TutorCard[]>;
  saveTutorProfile(accountId: ID, profile: Pick<TutorProfile, 'bio' | 'subjectIds' | 'availability' | 'active'>): Promise<Account>;
  /** Programa, semestre y teléfono de la propia cuenta. El teléfono es privado (ver types.ts). */
  saveAccountDetails(accountId: ID, details: AccountDetailsDraft): Promise<Account>;
  setActiveRole(accountId: ID, role: Account['activeRole']): Promise<Account>;
}

export interface AdminRepository {
  /** Solo cuentas con isAdmin; el resto recibe 403. */
  syntheticData(): Promise<SyntheticDataStatus>;
  /** Activa (carga datos demo) o desactiva (borra las cuentas demo.*). Idempotente. */
  setSyntheticDataEnabled(enabled: boolean): Promise<SyntheticDataStatus>;
}

export interface Repositories {
  auth: AuthRepository;
  catalog: CatalogRepository;
  posts: PostRepository;
  sessions: SessionRepository;
  profiles: ProfileRepository;
  admin: AdminRepository;
  /** Servicios externos: viven aquí para inyectarlos igual que los repositorios. */
  identity: IdentityProvider;
  calendar: CalendarPort;
}

/** Lo que implementan el mock y el cliente HTTP (los datos propios de la plataforma). */
export type DataRepositories = Omit<Repositories, 'identity' | 'calendar'>;
