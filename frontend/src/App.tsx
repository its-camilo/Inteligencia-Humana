import { lazy } from 'react';
import { createBrowserRouter, RouterProvider } from 'react-router-dom';
import { RepositoriesProvider } from '@/application/RepositoriesContext';
import { SessionProvider } from '@/application/SessionContext';
import { repositories } from '@/infrastructure/container';
import { AppLayout } from '@/ui/layout/AppLayout';
import { RequireAuth } from '@/ui/layout/RequireAuth';
import { RouterErrorPage } from '@/ui/layout/RouteErrorView';
// La portada se carga con la app: es la primera pantalla, y en diferido añadiría un viaje de red.
import { LandingPage } from '@/ui/pages/LandingPage';

// Cada página es un fragmento aparte de JavaScript: se descarga al entrar a la ruta.
const BoardPage = lazy(() => import('@/ui/pages/BoardPage').then((m) => ({ default: m.BoardPage })));
const PostDetailPage = lazy(() => import('@/ui/pages/PostDetailPage').then((m) => ({ default: m.PostDetailPage })));
const PublishPage = lazy(() => import('@/ui/pages/PublishPage').then((m) => ({ default: m.PublishPage })));
const MySessionsPage = lazy(() => import('@/ui/pages/MySessionsPage').then((m) => ({ default: m.MySessionsPage })));
const ProfilePage = lazy(() => import('@/ui/pages/ProfilePage').then((m) => ({ default: m.ProfilePage })));
const AdminPage = lazy(() => import('@/ui/pages/AdminPage').then((m) => ({ default: m.AdminPage })));
const LoginPage = lazy(() => import('@/ui/pages/AuthPages').then((m) => ({ default: m.LoginPage })));
const RegisterPage = lazy(() => import('@/ui/pages/AuthPages').then((m) => ({ default: m.RegisterPage })));
const NotFoundPage = lazy(() => import('@/ui/pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage })));
const FavoritesPage = lazy(() => import('@/ui/pages/FavoritesPage').then((m) => ({ default: m.FavoritesPage })));
const PaymentResultPage = lazy(() => import('@/ui/pages/PaymentResultPage').then((m) => ({ default: m.PaymentResultPage })));
const HelpPage = lazy(() => import('@/ui/pages/LegalPages').then((m) => ({ default: m.HelpPage })));
const PrivacyPage = lazy(() => import('@/ui/pages/LegalPages').then((m) => ({ default: m.PrivacyPage })));
const TermsPage = lazy(() => import('@/ui/pages/LegalPages').then((m) => ({ default: m.TermsPage })));
const NotificationsPage = lazy(() => import('@/ui/pages/NotificationsPage').then((m) => ({ default: m.NotificationsPage })));
const TutorsPage = lazy(() => import('@/ui/pages/TutorsPage').then((m) => ({ default: m.TutorsPage })));
const TutorProfilePage = lazy(() => import('@/ui/pages/TutorProfilePage').then((m) => ({ default: m.TutorProfilePage })));
const AssistantPage = lazy(() => import('@/ui/pages/AssistantPage').then((m) => ({ default: m.AssistantPage })));

const router = createBrowserRouter([
  {
    element: <AppLayout />,
    errorElement: <RouterErrorPage />,
    children: [
      { path: '/', element: <LandingPage /> },
      { path: '/cartelera', element: <BoardPage /> },
      { path: '/publicaciones/:id', element: <PostDetailPage /> },
      { path: '/tutores', element: <TutorsPage /> },
      { path: '/tutores/:id', element: <TutorProfilePage /> },
      { path: '/publicar', element: <RequireAuth><PublishPage /></RequireAuth> },
      { path: '/mis-tutorias', element: <RequireAuth><MySessionsPage /></RequireAuth> },
      { path: '/avisos', element: <RequireAuth><NotificationsPage /></RequireAuth> },
      { path: '/favoritos', element: <RequireAuth><FavoritesPage /></RequireAuth> },
      { path: '/asistente', element: <RequireAuth><AssistantPage /></RequireAuth> },
      { path: '/pago/resultado', element: <RequireAuth><PaymentResultPage /></RequireAuth> },
      { path: '/ayuda', element: <HelpPage /> },
      { path: '/privacidad', element: <PrivacyPage /> },
      { path: '/terminos', element: <TermsPage /> },
      { path: '/perfil', element: <RequireAuth><ProfilePage /></RequireAuth> },
      { path: '/admin', element: <RequireAuth><AdminPage /></RequireAuth> },
      { path: '/ingresar', element: <LoginPage /> },
      { path: '/registro', element: <RegisterPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
], {
  // Permite servir la app bajo una subruta (GitHub Pages: /Inteligencia-Humana/).
  basename: import.meta.env.BASE_URL.replace(/\/$/, '') || '/',
});

export function App() {
  return (
    <RepositoriesProvider value={repositories}>
      <SessionProvider>
        <RouterProvider router={router} />
      </SessionProvider>
    </RepositoriesProvider>
  );
}
