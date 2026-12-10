/**
 * Adaptador en memoria de los puertos: permite usar el front sin backend
 * (por ejemplo en GitHub Pages). Imita las reglas de backend/tutoring/services.py
 * y guarda los datos en localStorage de quien lo abre.
 *
 * Cada puerto vive en su archivo (auth, posts, sessions, profiles, admin); mockContext.ts
 * guarda el estado y las consultas compartidas. Sin efectos al importar: así el bundle
 * con API descarta todo el adaptador.
 */
import type { DataRepositories } from '@/domain/ports';
import { createMockContext } from './mockContext';
import { createAuthMock } from './auth';
import { createPostsMock } from './posts';
import { createSessionsMock } from './sessions';
import { createProfilesMock } from './profiles';
import { createAdminMock } from './admin';
import { createPayoutsMock } from './payouts';
import { createNotificationsMock, createReviewsMock } from './reviews';
import {
  createChatMock, createFavoritesMock, createPaymentsMock, createReschedulesMock, createWaitlistMock,
} from './extras';
import { createAssistantMock } from './assistant';

export function createMockRepositories(): DataRepositories {
  const ctx = createMockContext();
  // El pago manual vive en payouts.ts: sus operaciones de administración se suman al panel de admin.
  const { tutorView, request, learnerView, ...payoutAdmin } = createPayoutsMock(ctx);
  // El asistente necesita el resto de repositorios para ejecutar sus acciones. Se resuelve al usarlo, no al crear.
  let repos: DataRepositories | undefined;
  repos = {
    admin: { ...createAdminMock(ctx), ...payoutAdmin },
    payouts: { tutorView, request, learnerView },
    auth: createAuthMock(ctx),
    catalog: {
      categories: async () => ctx.delay(ctx.db.categories),
      subjects: async () => ctx.delay(ctx.db.subjects),
    },
    posts: createPostsMock(ctx),
    sessions: createSessionsMock(ctx),
    profiles: createProfilesMock(ctx),
    chat: createChatMock(ctx),
    favorites: createFavoritesMock(ctx),
    waitlist: createWaitlistMock(ctx),
    reschedules: createReschedulesMock(),
    payments: createPaymentsMock(ctx),
    assistant: createAssistantMock(ctx, () => repos!),
    reviews: createReviewsMock(ctx),
    notifications: createNotificationsMock(ctx),
  };
  return repos;
}
