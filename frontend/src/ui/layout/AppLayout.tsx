import { Suspense, useRef, type MouseEvent } from 'react';
import { NavLink, Outlet, Link, useLocation, useNavigate } from 'react-router-dom';
import { useSession } from '@/application/SessionContext';
import { usePendingCount } from '@/application/usePendingCount';
import { useUnreadNotifications } from '@/application/useUnreadNotifications';
import { ButtonLink } from '@/ui/components/controls';
import { useRouteMeta } from '@/ui/lib/documentMeta';
import { firstName } from '@/ui/lib/format';
import { CalendarSyncBanner, CalendarSyncProvider } from './CalendarSyncBanner';
import { RouteBoundary } from './RouteBoundary';
import s from './AppLayout.module.css';

/** Una sola sincronización de Calendar para toda la app: el banner y Mis tutorías comparten su estado. */
export function AppLayout() {
  return (
    <CalendarSyncProvider>
      <Shell />
    </CalendarSyncProvider>
  );
}

function Shell() {
  const { account, logout } = useSession();
  const navigate = useNavigate();
  const pending = usePendingCount();
  const unread = useUnreadNotifications();
  const { pathname } = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  useRouteMeta(pathname);

  // El enlace solo desplaza la página. Además se mueve el foco al contenido, para que la siguiente tecla
  // (Tab, lector de pantalla) empiece ahí y no al principio de la cabecera.
  const skipToContent = (e: MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();
    mainRef.current?.focus();
  };

  return (
    <div className={s.shell}>
      <a className={s.skip} href="#contenido" onClick={skipToContent}>Saltar al contenido</a>
      <header className={s.header}>
        <div className={`container ${s.bar}`}>
          <Link to="/" className={s.brand} aria-label="Inteligencia Humana, inicio">
            <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
              <rect x="5" y="3" width="22" height="26" fill="#fff" stroke="currentColor" strokeWidth="2" />
              <circle cx="16" cy="6" r="2.6" fill="var(--highlight)" />
              <path d="M9 13h14M9 17h10" stroke="currentColor" strokeWidth="2" />
              <path d="M9 23v6M13 23v6M17 23v6M21 23v6" stroke="currentColor" strokeWidth="1.5" strokeDasharray="1.5 1.5" />
            </svg>
            <span>Inteligencia Humana</span>
          </Link>

          <nav className={s.nav} aria-label="Principal">
            <NavLink to="/cartelera">Cartelera</NavLink>
            <NavLink to="/tutores">Tutores</NavLink>
            {account ? (
              <NavLink to="/mis-tutorias">
                Mis tutorías
                {pending ? (
                  <span className={s.badge}>
                    {pending}<span className="visually-hidden"> {pending === 1 ? 'pendiente' : 'pendientes'}</span>
                  </span>
                ) : null}
              </NavLink>
            ) : null}
            {account ? (
              <NavLink to="/avisos">
                Avisos
                {unread ? (
                  <span className={s.badge}>
                    {unread}<span className="visually-hidden"> {unread === 1 ? 'aviso sin leer' : 'avisos sin leer'}</span>
                  </span>
                ) : null}
              </NavLink>
            ) : null}
            {account ? <NavLink to="/favoritos">Favoritos</NavLink> : null}
            {account ? <NavLink to="/asistente">Asistente</NavLink> : null}
            {account ? <NavLink to="/perfil">Perfil</NavLink> : null}
            {account?.isAdmin ? <NavLink to="/admin">Admin</NavLink> : null}
          </nav>

          <div className={s.actions}>
            {account ? (
              <>
                <ButtonLink to="/publicar" tone="primary" size="small">Publicar</ButtonLink>
                <button className={s.logout} type="button" onClick={() => { void logout().then(() => navigate('/')); }}>
                  Salir<span className="visually-hidden"> de la cuenta de {firstName(account.fullName)}</span>
                </button>
              </>
            ) : (
              <ButtonLink to="/ingresar" tone="primary" size="small">Ingresar</ButtonLink>
            )}
          </div>
        </div>
      </header>

      <main id="contenido" ref={mainRef} tabIndex={-1} className={s.main}>
        <div className="container">{account ? <CalendarSyncBanner /> : null}</div>
        <RouteBoundary resetKey={pathname}>
          <Suspense fallback={<p className={s.loading} role="status">Cargando…</p>}>
            {/* Cada cambio de ruta entra con una transición corta: el contenido no cambia de golpe. */}
            <div key={pathname} className={s.page}>
              <Outlet />
            </div>
          </Suspense>
        </RouteBoundary>
      </main>

      <footer className={s.footer}>
        <div className="container">
          <p>Inteligencia Humana. Proyecto de Ingeniería de Software II, Universidad Nacional de Colombia, 2026-II.</p>
          <p>Los pagos en línea los procesa Wompi. No guardamos los datos de tu tarjeta.</p>
          <nav aria-label="Ayuda y textos legales" className={s.legal}>
            <Link to="/ayuda">Ayuda</Link>
            <Link to="/terminos">Términos y condiciones</Link>
            <Link to="/privacidad">Política de privacidad</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
