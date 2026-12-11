import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction, useAsync } from '@/application/useAsync';
import { applyWindowOpen } from '@/domain/rules';
import type { PostView } from '@/domain/types';
import { Button, ButtonLink, Notice } from '@/ui/components/controls';
import { Conditions } from './Conditions';
import s from '../PostDetailPage.module.css';

/** Clase llena: entrar a la fila, ver el lugar y salir. Si alguien entrega su cupo, pasa el primero. */
export function WaitlistPanel({ post }: { post: PostView }) {
  const { account } = useSession();
  const { waitlist } = useRepositories();
  const mine = useAsync(() => (account ? waitlist.mine() : Promise.resolve([])), [waitlist, account?.id]);
  const join = useAction(waitlist.join);
  const leave = useAction(waitlist.leave);
  const entry = mine.data?.find((e) => e.postId === post.id);
  const apply = applyWindowOpen(post);
  const error = join.error ?? leave.error ?? mine.error?.message;

  return (
    <div className={s.panelBody}>
      <h2 className={s.panelTitle}>{entry?.status === 'PROMOTED' ? '¡Te dieron el cupo!' : 'Clase llena'}</h2>
      <Conditions post={post} />
      {!account ? (
        <>
          <p className={s.muted}>Ingresa para entrar a la lista de espera.</p>
          <ButtonLink to="/ingresar" state={{ from: `/publicaciones/${post.id}` }} tone="primary">Ingresar</ButtonLink>
        </>
      ) : entry?.status === 'PROMOTED' ? (
        <p className={s.muted}>Alguien entregó su lugar y ahora es tuyo. Mira la tutoría en <Link to="/mis-tutorias">Mis tutorías</Link>.</p>
      ) : entry ? (
        <>
          <Notice>Estás en la fila. Tu lugar: <strong>{entry.position}</strong>. Si alguien entrega su cupo, te avisamos en Mis tutorías.</Notice>
          <Button tone="ghost" disabled={leave.pending}
            onClick={async () => { if ((await leave.run(post.id)).ok) mine.reload(); }}>
            Salir de la fila
          </Button>
        </>
      ) : !apply.ok ? (
        <p className={s.muted}>{apply.reason}</p>
      ) : (
        <>
          <p className={s.muted}>
            Ya no quedan cupos. Entra a la fila: si alguien entrega el suyo, pasa el primero de la fila
            (siempre que no tenga otra tutoría a esa hora).
          </p>
          <Button tone="primary" disabled={join.pending || mine.loading}
            onClick={async () => { if ((await join.run(post.id)).ok) mine.reload(); }}>
            {join.pending ? 'Entrando…' : 'Entrar a la fila'}
          </Button>
        </>
      )}
      {error ? <Notice tone="error">{error}</Notice> : null}
    </div>
  );
}
