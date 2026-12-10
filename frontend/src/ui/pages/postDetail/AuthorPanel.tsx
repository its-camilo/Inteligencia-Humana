import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import type { PostResponseView, PostView } from '@/domain/types';
import { Avatar, Button, Notice } from '@/ui/components/controls';
import { firstName, tutoringsDone } from '@/ui/lib/format';
import s from '../PostDetailPage.module.css';

export function AuthorPanel({ post, responses, onChange }: { post: PostView; responses: PostResponseView[]; onChange(): void }) {
  const { account } = useSession();
  const { posts } = useRepositories();
  const navigate = useNavigate();
  const accept = useAction(posts.accept);
  const cancel = useAction(posts.cancel);
  const [confirming, setConfirming] = useState<string | null>(null);
  const isOffer = post.type === 'OFFER';
  const accepted = responses.find((r) => r.status === 'ACCEPTED');

  if (!account) return null;

  return (
    <div className={s.panelBody}>
      <h2 className={s.panelTitle}>
        {isOffer ? `Inscritos (${post.acceptedCount} de ${post.capacity})` :
          accepted ? `Elegiste a ${firstName(accepted.responder.fullName)}` : `Postulaciones (${responses.length})`}
      </h2>

      {responses.length === 0 ? (
        <p className={s.muted}>
          {isOffer ? 'Aún nadie toma un cupo. Comparte el enlace con tus compañeros.' :
            'Aún no hay postulaciones. Los tutores de esta materia ya pueden verla en la cartelera.'}
        </p>
      ) : (
        <ul className={s.responses}>
          {responses.map((r) => (
            <li key={r.id} className={s.response} data-status={r.status}>
              <div className={s.who}>
                <Avatar name={r.responder.fullName} />
                <div>
                  <p className={s.name}>{r.responder.fullName}</p>
                  {r.responder.faculty ? <p className={s.muted}>{r.responder.faculty}</p> : null}
                  <p className={s.muted}>{tutoringsDone(r.responder.completedTutorings)}</p>
                </div>
              </div>
              {r.message ? <p className={s.message}>{r.message}</p> : null}
              {!isOffer && r.status === 'PENDING' && post.status === 'OPEN' ? (
                confirming === r.id ? (
                  <div className={s.confirm}>
                    <p>Se agenda la tutoría con {firstName(r.responder.fullName)} y se descartan las demás postulaciones.</p>
                    <div className={s.row}>
                      <Button tone="primary" size="small" disabled={accept.pending}
                        onClick={async () => {
                          if ((await accept.run(account.id, r.id)).ok) { setConfirming(null); onChange(); }
                        }}>
                        {accept.pending ? 'Agendando…' : 'Confirmar y agendar'}
                      </Button>
                      <Button tone="ghost" size="small" onClick={() => setConfirming(null)}>Volver</Button>
                    </div>
                  </div>
                ) : (
                  <Button size="small" onClick={() => { accept.clearError(); setConfirming(r.id); }}>
                    Elegir a {firstName(r.responder.fullName)}
                  </Button>
                )
              ) : r.status === 'REJECTED' ? <p className={s.muted}>No elegida</p> : null}
            </li>
          ))}
        </ul>
      )}

      {accept.error ? <Notice tone="error">{accept.error}</Notice> : null}
      {accepted && !isOffer ? (
        <Notice tone="success">Tutoría agendada. En <Link to="/mis-tutorias">Mis tutorías</Link> puedes llevarla a tu Google Calendar e invitar a quien elegiste.</Notice>
      ) : null}

      {post.status === 'OPEN' ? (
        <Button tone="danger" size="small" disabled={cancel.pending}
          onClick={async () => { if ((await cancel.run(account.id, post.id)).ok) navigate('/mis-tutorias'); }}>
          Retirar publicación
        </Button>
      ) : null}
    </div>
  );
}
