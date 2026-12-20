import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useSession } from '@/application/SessionContext';
import { LoadError } from '@/ui/components/LoadError';

/**
 * Redirige a /ingresar y regresa a la página pedida después de ingresar.
 * Si el servidor no respondió al leer la sesión, no manda a ingresar de nuevo: avisa y deja reintentar.
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { account, loading, sessionError, retrySession } = useSession();
  const location = useLocation();
  if (sessionError && !account) {
    return (
      <div className="container">
        <LoadError level={1} title="No pudimos confirmar tu sesión." error={sessionError}
          onRetry={retrySession} retrying={loading} />
      </div>
    );
  }
  if (loading) return <div className="container" style={{ paddingBlock: 64 }}>Cargando…</div>;
  if (!account) return <Navigate to="/ingresar" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}
