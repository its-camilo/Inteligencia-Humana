/* Contratos de la API (espejo de frontend/src/domain/types.ts, solo los campos que usa la app móvil). */

export type ID = number;
export type ISODateTime = string;
/** Dinero en COP como pesos enteros. */
export type COP = number;

export interface Subject {
  id: ID;
  categoryId: ID;
  name: string;
}

export interface Category {
  id: ID;
  name: string;
}

export interface TutorProfile {
  id: ID;
  bio: string;
  active: boolean;
  approvalStatus?: 'PENDING' | 'APPROVED' | 'REJECTED';
}

export interface PublicAccount {
  id: ID;
  fullName: string;
  faculty?: string;
  hasTutorProfile: boolean;
}

export interface TutorReputation {
  completedTutorings: number;
  /** null si todavía no hay reseñas (no es 0). */
  ratingAvg: number | null;
  ratingCount: number;
}

export interface Account extends PublicAccount, TutorReputation {
  institutionalEmail: string;
  program?: string;
  semester?: number | null;
  activeRole: 'LEARNER' | 'TUTOR';
  tutorProfile?: TutorProfile;
  isAdmin: boolean;
}

export interface TutorCard extends PublicAccount, TutorReputation {
  program?: string;
  tutorProfile?: TutorProfile;
}

export type PostType = 'REQUEST' | 'OFFER';
export type Modality = 'IN_PERSON' | 'VIRTUAL';
export type PostStatus = 'OPEN' | 'FULL' | 'CANCELLED' | 'EXPIRED' | 'DECLINED';

export interface PostView {
  id: ID;
  type: PostType;
  title: string;
  description: string;
  modality: Modality;
  place?: string;
  /** Presupuesto total de la sesión en COP. */
  price: COP;
  capacity: number;
  startsAt: ISODateTime;
  endsAt: ISODateTime;
  status: PostStatus;
  author: PublicAccount;
  subject: Subject;
}

export type SessionStatus = 'SCHEDULED' | 'COMPLETED' | 'CANCELLED';

export interface SessionView {
  id: ID;
  status: SessionStatus;
  myRole: 'TUTOR' | 'LEARNER';
  post: PostView;
  counterparts: PublicAccount[];
}
