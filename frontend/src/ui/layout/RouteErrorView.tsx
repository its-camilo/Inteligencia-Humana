import { useEffect } from 'react';
import { useRouteError } from 'react-router-dom';
import { browserSessionStore, claimReloadOnce, isChunkLoadError } from '@/ui/lib/chunkRecovery';
import { Button, ButtonLink, Notice } from '@/ui/components/controls';

/**
 * Lo que se muestra cuando una página no puede mostrarse. El menú sigue arriba (AppLayout) y el resto del sitio
 * sigue funcionando: solo falla esta página. Un chunk viejo tras un despliegue se resuelve recargando;
 * cualquier otro error ofrece reintentar, sin tumbar la aplicación.
 */
export function RouteErrorView({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const chunk = isChunkLoadError(error);
  return (
    <div className="container" style={{ paddingBlock: 48 }}>
      <Notice tone="error">
        {chunk
          ? 'Esta página cambió con una actualización reciente de la aplicación. Recárgala para verla.'
          : 'No pudimos mostrar esta página. Revisa tu conexión e intenta de nuevo.'}
      </Notice>
      <div style={{ display: 'flex', gap: 12, marginTop: 16, flexWrap: 'wrap' }}>
        {chunk || !onRetry ? (
          <Button tone="primary" onClick={() => window.location.reload()}>Recargar página</Button>
        ) : (
          <Button tone="primary" onClick={onRetry}>Reintentar</Button>
        )}
        <ButtonLink to="/" tone="ghost">Ir al inicio</ButtonLink>
      </div>
    </div>
  );
}

/** errorElement del router: un error fuera del diseño de la página (p. ej. al cargar el propio layout). */
export function RouterErrorPage() {
  const error = useRouteError();
  useEffect(() => {
    if (isChunkLoadError(error) && claimReloadOnce(browserSessionStore(), window.location.pathname)) {
      window.location.reload();
    }
  }, [error]);
  return <RouteErrorView error={error} />;
}
