import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import type { PostResponseView, PostView } from '@/domain/types';
import { Button, Notice } from '@/ui/components/controls';
import { firstName } from '@/ui/lib/format';
import { Conditions } from './Conditions';
import s from '../PostDetailPage.module.css';

export function MyResponsePanel({ post, response, onChange }: { post: PostView; response: PostResponseView; onChange(): void }) {
  const { account } = useSession();
  const { posts } = useRepositories();
  const withdraw = useAction(posts.withdraw);
  const label = {
    PENDING: 'Postulación enviada',
    ACCEPTED: post.type === 'OFFER' ? 'Tienes un cupo' : '¡Te eligieron!',
    REJECTED: 'Eligieron a otra persona',
    WITHDRAWN: 'Retiraste tu postulación',
  }[response.status];

  return (
    <div className={s.panelBody}>
      <h2 className={s.panelTitle}>{label}</h2>
      {response.status === 'PENDING' ? (
        <p className={s.muted}>{firstName(post.author.fullName)} aún no elige. Te avisaremos en Mis tutorías.</p>
      ) : null}
      {response.status === 'ACCEPTED' ? (
        <p className={s.muted}>La tutoría quedó agendada. En <Link to="/mis-tutorias">Mis tutorías</Link> puedes llevarla a tu Google Calendar.</p>
      ) : null}
      <Conditions post={post} />
      {response.message ? <blockquote className={s.quote}>{response.message}</blockquote> : null}
      {withdraw.error ? <Notice tone="error">{withdraw.error}</Notice> : null}
      {response.status === 'PENDING' && account ? (
        <Button tone="danger" disabled={withdraw.pending}
          onClick={async () => { if ((await withdraw.run(account.id, response.id)).ok) onChange(); }}>
          Retirar postulación
        </Button>
      ) : null}
    </div>
  );
}
