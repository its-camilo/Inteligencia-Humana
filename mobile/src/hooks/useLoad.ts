import { useCallback, useEffect, useState } from 'react';
import { messageOf } from '../api/ApiError';

/** Carga datos de la API al montar y expone `reload` para reintentar o refrescar. */
export function useLoad<T>(loader: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    setError(null);
    try {
      setData(await loader());
    } catch (err) {
      setError(messageOf(err));
    } finally {
      setLoading(false);
    }
  }, [loader]);

  useEffect(() => {
    reload();
  }, [reload]);

  return { data, error, loading, reload };
}
