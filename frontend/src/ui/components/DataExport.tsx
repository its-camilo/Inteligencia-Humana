import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { DomainError } from '@/domain/rules';
import { Button, Notice } from './controls';
import s from './DataExport.module.css';

/**
 * Issue #93, punto 5: descarga de mis datos (perfil, historial, reseñas y pagos) en JSON o CSV.
 * El archivo va con la sesión de quien lo pide, así que se baja con el repositorio y no con un enlace.
 */
export function DataExport() {
  const { profiles } = useRepositories();
  const [busy, setBusy] = useState<'json' | 'csv' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const download = async (format: 'json' | 'csv') => {
    setBusy(format);
    setError(null);
    try {
      const blob = await profiles.exportMyData(format);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `inteligencia-humana-mis-datos.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e instanceof DomainError ? e.message : 'No pudimos preparar tus datos. Intenta de nuevo.');
    } finally {
      setBusy(null);
    }
  };

  return (
    <section aria-labelledby="mis-datos-title" className={s.box}>
      <h2 id="mis-datos-title" className={s.title}>Descargar mis datos</h2>
      <p className={s.text}>
        Un archivo con tu perfil, tus tutorías, tus pagos, tus solicitudes de pago y tus reseñas. Si pierdes el correo
        @unal.edu.co, pierdes el acceso: descárgalo antes. Más en <Link to="/ayuda">Ayuda</Link>.
      </p>
      <div className={s.actions}>
        <Button tone="ghost" size="small" disabled={busy !== null} onClick={() => { void download('json'); }}>
          {busy === 'json' ? 'Preparando…' : 'Descargar en JSON'}
        </Button>
        <Button tone="ghost" size="small" disabled={busy !== null} onClick={() => { void download('csv'); }}>
          {busy === 'csv' ? 'Preparando…' : 'Descargar en CSV'}
        </Button>
      </div>
      {error ? <Notice tone="error">{error}</Notice> : null}
    </section>
  );
}
