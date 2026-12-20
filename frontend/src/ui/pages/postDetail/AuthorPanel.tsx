import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import { editBlock } from '@/domain/postEdit';
import { applyWindowOpen, cancelWindowOpen } from '@/domain/rules';
import type { PostResponseView, PostView } from '@/domain/types';
import { Avatar, Button, Notice } from '@/ui/components/controls';
import { usePostCheckout } from '@/ui/hooks/usePostCheckout';
import { EditPostForm } from './EditPostForm';
import { firstName, formatCOP, reputationLine } from '@/ui/lib/format';
import s from '../PostDetailPage.module.css';

export function AuthorPanel({ post, responses, onChange }: { post: PostView; responses: PostResponseView[]; onChange(): void }) {
  const { account } = useSession();
  const { posts } = useRepositories();
  const navigate = useNavigate();
  const accept = useAction(posts.accept);
  const cancel = useAction(posts.cancel);
  const payment = usePostCheckout();
  const [confirming, setConfirming] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const isOffer = post.type === 'OFFER';
  const paid = post.price > 0;
  const accepted = responses.find((r) => r.status === 'ACCEPTED');
  const apply = applyWindowOpen(post);
  const cancelWindow = cancelWindowOpen(post);

  if (!account) return null;

  // Elegir a un tutor: con precio se hace pagando (checkoutRequest); gratis se agenda al instante (accept).
  const choose = async (responseId: string) => {
    if (paid) { await payment.payRequest(post.id, responseId); return; }
    if ((await accept.run(account.id, responseId)).ok) { setConfirming(null); onChange(); }
  };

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
                  <p className={s.muted}>{reputationLine(r.responder)}</p>
                </div>
              </div>
              {r.message ? <p className={s.message}>{r.message}</p> : null}
              {!isOffer && r.status === 'PENDING' && post.status === 'OPEN' && !accepted && apply.ok ? (
                confirming === r.id ? (
                  <div className={s.confirm}>
                    <p>
                      {paid
                        ? `Pagas ${formatCOP(post.price)} en Wompi y, al aprobarse, se agenda la tutoría con ${firstName(r.responder.fullName)} y se descartan las demás.`
                        : `Se agenda la tutoría con ${firstName(r.responder.fullName)} y se descartan las demás postulaciones.`}
                    </p>
                    <div className={s.row}>
                      <Button tone="primary" size="small" disabled={accept.pending || payment.pending}
                        onClick={() => choose(r.id)}>
                        {accept.pending ? 'Agendando…' : payment.pending ? 'Abriendo el pago…'
                          : paid ? `Elegir y pagar ${formatCOP(post.price)}` : 'Confirmar y agendar'}
                      </Button>
                      <Button tone="ghost" size="small" onClick={() => setConfirming(null)}>Volver</Button>
                    </div>
                  </div>
                ) : (
                  <Button size="small" onClick={() => { accept.clearError(); payment.clearError(); setConfirming(r.id); }}>
                    Elegir a {firstName(r.responder.fullName)}
                  </Button>
                )
              ) : r.status === 'REJECTED' ? <p className={s.muted}>No elegida</p>
              : !isOffer && r.status === 'PENDING' && post.status === 'OPEN' && !accepted && !apply.ok ? (
                <p className={s.muted}>{apply.reason}</p>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      {accept.error ? <Notice tone="error">{accept.error}</Notice> : null}
      {payment.error ? <Notice tone="error">{payment.error}</Notice> : null}
      {accepted && !isOffer ? (
        <Notice tone="success">Tutoría agendada. En <Link to="/mis-tutorias">Mis tutorías</Link> aparece y se sincroniza sola con tu Google Calendar cuando tienes el permiso conectado.</Notice>
      ) : null}

      {/* Issue #93, punto 6: editar. Lo que tiene inscritos o pagos queda bloqueado y el formulario lo dice. */}
      {editing ? (
        <EditPostForm post={post} onSaved={() => { setEditing(false); onChange(); }} onCancel={() => setEditing(false)} />
      ) : (post.status === 'OPEN' || post.status === 'FULL') ? (
        <Button size="small" disabled={!!editBlock(post)} onClick={() => setEditing(true)}>
          Editar publicación
        </Button>
      ) : null}
      {!editing && (post.status === 'OPEN' || post.status === 'FULL') && editBlock(post) ? (
        <p className={s.muted}>{editBlock(post)}</p>
      ) : null}

      {post.status === 'OPEN' ? (
        cancelWindow.ok ? (
          <Button tone="danger" size="small" disabled={cancel.pending}
            onClick={async () => { if ((await cancel.run(account.id, post.id)).ok) navigate('/mis-tutorias'); }}>
            Retirar publicación
          </Button>
        ) : (
          <p className={s.muted}>{cancelWindow.reason}</p>
        )
      ) : null}
    </div>
  );
}
