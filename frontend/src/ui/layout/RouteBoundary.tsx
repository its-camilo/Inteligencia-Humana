import { Component, type ReactNode } from 'react';
import { browserSessionStore, claimReloadOnce, isChunkLoadError } from '@/ui/lib/chunkRecovery';
import { RouteErrorView } from './RouteErrorView';

interface Props {
  /** Cambia al cambiar de página: el error de una página no se arrastra a la siguiente. */
  resetKey: string;
  children: ReactNode;
}

interface State {
  error: unknown;
  failed: boolean;
}

/**
 * Límite de error alrededor del contenido de cada página. Si una página lanza un error al pintarse
 * (por ejemplo, una respuesta de la API con forma inesperada), solo esa página muestra el aviso.
 */
export class RouteBoundary extends Component<Props, State> {
  state: State = { error: undefined, failed: false };

  static getDerivedStateFromError(error: unknown): State {
    return { error, failed: true };
  }

  componentDidCatch(error: unknown) {
    if (isChunkLoadError(error) && claimReloadOnce(browserSessionStore(), window.location.pathname)) {
      window.location.reload();
    }
  }

  componentDidUpdate(prev: Props) {
    if (this.state.failed && prev.resetKey !== this.props.resetKey) {
      this.setState({ error: undefined, failed: false });
    }
  }

  render() {
    if (this.state.failed) {
      return <RouteErrorView error={this.state.error} onRetry={() => this.setState({ error: undefined, failed: false })} />;
    }
    return this.props.children;
  }
}
