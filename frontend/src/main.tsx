import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import './ui/styles/global.css';
import { browserSessionStore, claimReloadOnce } from './ui/lib/chunkRecovery';

// Vite avisa cuando no logra cargar un chunk o una hoja de estilo (versión vieja tras un despliegue).
// Se recarga una sola vez por ruta; el límite de errores muestra el aviso si vuelve a fallar.
window.addEventListener('vite:preloadError', () => {
  if (claimReloadOnce(browserSessionStore(), window.location.pathname)) window.location.reload();
});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
