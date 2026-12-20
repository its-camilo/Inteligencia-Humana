import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAsync } from '@/application/useAsync';
import { isNotFound } from '@/domain/rules';
import type { PostResponseView } from '@/domain/types';
import { Flyer } from '@/ui/components/Flyer';
import { LoadError } from '@/ui/components/LoadError';
import { tabsFor } from '@/ui/components/TearTabs';
import { ButtonLink } from '@/ui/components/controls';
import { AuthorPanel } from './postDetail/AuthorPanel';
import { DirectRequestPanel } from './postDetail/DirectRequestPanel';
import { MyResponsePanel } from './postDetail/MyResponsePanel';
import { RespondPanel } from './postDetail/RespondPanel';
import { WaitlistPanel } from './postDetail/WaitlistPanel';
import s from './PostDetailPage.module.css';

const TEAR_MS = 720;

export function PostDetailPage() {
  const { id = '' } = useParams();
  const { posts } = useRepositories();
  const { account } = useSession();
  const post = useAsync(() => posts.get(id), [posts, id]);
  const responses = useAsync(
    () => (account ? posts.responses(account.id, id) : Promise.resolve<PostResponseView[]>([])),
    [posts, id, account?.id],
  );
  const [tearing, setTearing] = useState<number | null>(null);

  const refresh = () => { post.reload(); responses.reload(); };

  if (post.error && isNotFound(post.error)) {
    return (
      <div className={`container ${s.missing}`}>
        <h1>Esta publicación ya no está en la cartelera.</h1>
        <p>Puede que la hayan retirado o que la sesión ya haya pasado.</p>
        <ButtonLink to="/cartelera">Volver a la cartelera</ButtonLink>
      </div>
    );
  }
  if (post.error) {
    return (
      <div className="container">
        <LoadError level={1} title="No pudimos cargar esta publicación." error={post.error}
          onRetry={refresh} retrying={post.loading}>
          <ButtonLink to="/cartelera" tone="ghost">Volver a la cartelera</ButtonLink>
        </LoadError>
      </div>
    );
  }
  if (!post.data) return <div className="container"><p className={s.loading}>Cargando publicación…</p></div>;

  const p = post.data;
  const isAuthor = account?.id === p.authorId;
  // Una postulación liberada (RELEASED) no cuenta como mía: la persona puede volver a tomar el cupo.
  const mine = responses.data?.find((r) => r.responderId === account?.id && r.status !== 'RELEASED');

  /** Tras responder: arranca la siguiente tira y luego recarga los datos reales. */
  const onResponded = () => {
    setTearing(tabsFor(p).torn);
    setTimeout(() => { setTearing(null); refresh(); }, TEAR_MS);
  };

  return (
    <div className={`container ${s.page}`}>
      <p className={s.back}>
        {p.targetTutorId ? <Link to="/mis-tutorias">Mis tutorías</Link> : <Link to="/cartelera">Cartelera</Link>}
      </p>
      <div className={s.grid}>
        <div className={s.flyerCol}>
          <Flyer post={p} variant="detail" titleAs="h1" tearing={tearing} />
          {p.description ? (
            <section className={s.description} aria-label="Descripción">
              <p>{p.description}</p>
            </section>
          ) : null}
        </div>

        <aside className={s.panel} aria-label="Acciones">
          {p.targetTutorId ? (
            <DirectRequestPanel post={p} onChange={refresh} />
          ) : isAuthor ? (
            <AuthorPanel post={p} responses={responses.data ?? []} onChange={refresh} />
          ) : mine ? (
            <MyResponsePanel post={p} response={mine} onChange={refresh} />
          ) : p.type === 'OFFER' && p.status === 'FULL' ? (
            <WaitlistPanel post={p} />
          ) : (
            <RespondPanel post={p} onResponded={onResponded} />
          )}
        </aside>
      </div>
    </div>
  );
}
