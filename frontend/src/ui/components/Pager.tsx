import { Button } from './controls';
import s from './Pager.module.css';

/** Anterior y siguiente para las listas paginadas. No aparece si todo cabe en una página. */
export function Pager({ page, pages, label, onPage }: { page: number; pages: number; label: string; onPage(page: number): void }) {
  if (pages <= 1) return null;
  return (
    <nav className={s.nav} aria-label={label}>
      <Button tone="ghost" size="small" disabled={page <= 1} onClick={() => onPage(page - 1)}>Anterior</Button>
      <span className={s.status}>Página {page} de {pages}</span>
      <Button tone="ghost" size="small" disabled={page >= pages} onClick={() => onPage(page + 1)}>Siguiente</Button>
    </nav>
  );
}
