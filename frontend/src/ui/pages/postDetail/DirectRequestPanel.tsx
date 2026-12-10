import { Link, useNavigate } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { PostView } from '@/domain/types';
import { Button, Notice } from '@/ui/components/controls';
import { firstName } from '@/ui/lib/format';
import { Conditions } from './Conditions';
import s from '../PostDetailPage.module.css';

/** Solicitud directa (HU-08, HU-10): quien pide espera; el tutor acepta o rechaza. */
export function DirectRequestPanel({ post, onChange }: { post: PostView; onChange(): void }) {
  const { account } = useSession();
  const { posts, profiles } = useRepositories();
  const tutor = useAsync(() => profiles.publicAccount(post.targetTutorId!), [profiles, post.targetTutorId]);
  const answer = useAction(posts.answer);
  const cancel = useAction(posts.cancel);
  const navigate = useNavigate();
  if (!account) return null;

  const isTutor = account.id === post.targetTutorId;
  const tutorName = tutor.data ? firstName(tutor.data.fullName) : 'El tutor';
  const learner = firstName(post.author.fullName);
  const title = post.status === 'FULL' ? 'Tutoría agendada'
    : post.status === 'DECLINED' ? (isTutor ? 'Rechazaste esta solicitud' : `${tutorName} no puede esta vez`)
    : post.status === 'OPEN' ? (isTutor ? `${learner} te pide una tutoría` : `Esperando a ${tutorName}`)
    : 'Esta solicitud ya no está activa';

  return (
    <div className={s.panelBody}>
      <h2 className={s.panelTitle}>{title}</h2>
      {post.status === 'OPEN' && !isTutor ? (
        <p className={s.muted}>{tutorName} verá tu solicitud en Mis tutorías y podrá aceptarla o rechazarla.</p>
      ) : null}
      {post.status === 'DECLINED' && !isTutor ? (
        <p className={s.muted}>Puedes buscar <Link to="/tutores">otro tutor</Link> o publicar la solicitud en la cartelera.</p>
      ) : null}
      {post.status === 'FULL' ? (
        <p className={s.muted}>En <Link to="/mis-tutorias">Mis tutorías</Link> puedes llevarla a tu Google Calendar.</p>
      ) : null}
      <Conditions post={post} />
      {answer.error ? <Notice tone="error">{answer.error}</Notice> : null}
      {post.status === 'OPEN' && isTutor ? (
        <div className={s.row}>
          <Button tone="primary" disabled={answer.pending}
            onClick={async () => { if ((await answer.run(account.id, post.id, true)).ok) onChange(); }}>
            Aceptar y agendar
          </Button>
          <Button tone="ghost" disabled={answer.pending}
            onClick={async () => { if ((await answer.run(account.id, post.id, false)).ok) onChange(); }}>
            Rechazar
          </Button>
        </div>
      ) : null}
      {post.status === 'OPEN' && !isTutor ? (
        <Button tone="danger" size="small" disabled={cancel.pending}
          onClick={async () => { if ((await cancel.run(account.id, post.id)).ok) navigate('/mis-tutorias'); }}>
          Retirar solicitud
        </Button>
      ) : null}
    </div>
  );
}
