import { useState, type FormEvent } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction } from '@/application/useAsync';
import { canRespond, isApprovedTutor } from '@/domain/rules';
import type { PostView } from '@/domain/types';
import { Button, ButtonLink, Notice, TextArea } from '@/ui/components/controls';
import { usePostCheckout } from '@/ui/hooks/usePostCheckout';
import { firstName, formatCOP } from '@/ui/lib/format';
import { Conditions } from './Conditions';
import s from '../PostDetailPage.module.css';

export function RespondPanel({ post, onResponded }: { post: PostView; onResponded(): void }) {
  const { account } = useSession();
  const { posts } = useRepositories();
  const [message, setMessage] = useState('');
  const [agree, setAgree] = useState(false);
  const respond = useAction(posts.respond);
  const payment = usePostCheckout();
  const check = canRespond(account, post);
  const isOffer = post.type === 'OFFER';
  const paidOffer = isOffer && post.price > 0;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!account) return;
    // Oferta con precio: no se toma el cupo antes de pagar; va directo a Wompi. El cupo se confirma al aprobar.
    if (paidOffer) { await payment.payOffer(post.id); return; }
    const result = await respond.run(account.id, post.id, message);
    if (!result.ok) return;
    onResponded();
  };

  if (!check.ok) {
    const needsTutor = account && post.type === 'REQUEST' && !isApprovedTutor(account);
    return (
      <div className={s.panelBody}>
        <h2 className={s.panelTitle}>{isOffer ? 'Tomar un cupo' : 'Postularme'}</h2>
        <p className={s.muted}>{check.reason}</p>
        {!account ? <ButtonLink to="/ingresar" state={{ from: `/publicaciones/${post.id}` }} tone="primary">Ingresar</ButtonLink> : null}
        {needsTutor ? (
          <ButtonLink to="/perfil#tutor" tone="primary">
            {account.tutorProfile?.active ? 'Ver el estado de mi perfil' : 'Activar perfil de tutor'}
          </ButtonLink>
        ) : null}
      </div>
    );
  }

  return (
    <form className={s.panelBody} onSubmit={submit}>
      <h2 className={s.panelTitle}>{isOffer ? 'Tomar un cupo' : 'Postularme'}</h2>
      <p className={s.muted}>
        {isOffer
          ? paidOffer
            ? `Pagas ${formatCOP(post.price)} en Wompi. El cupo se confirma cuando el pago se aprueba, si todavía hay lugar.`
            : 'Tu cupo queda confirmado al instante si no tienes otra tutoría a esa hora.'
          : `${firstName(post.author.fullName)} verá tu mensaje junto al de los demás tutores y elegirá a uno.`}
      </p>
      <Conditions post={post} />
      {!paidOffer ? (
        <TextArea
          label={isOffer ? 'Mensaje para el tutor (opcional)' : '¿Por qué puedes ayudar?'}
          hint={isOffer ? undefined : 'Cuenta tu experiencia con el tema. Dos o tres frases bastan.'}
          value={message} onChange={(e) => setMessage(e.target.value)}
          required={!isOffer} minLength={isOffer ? undefined : 20} maxLength={255}
        />
      ) : null}
      <label className={s.check}>
        <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} required />
        <span>Acepto la fecha, el lugar y el valor tal como están publicados.</span>
      </label>
      {respond.error ? <Notice tone="error">{respond.error}</Notice> : null}
      {payment.error ? <Notice tone="error">{payment.error}</Notice> : null}
      <Button type="submit" tone="primary" block disabled={respond.pending || payment.pending || !agree}>
        {respond.pending ? 'Enviando…' : payment.pending ? 'Abriendo el pago…' : isOffer ? (paidOffer ? 'Tomar el cupo y pagar' : 'Tomar el cupo') : 'Enviar postulación'}
      </Button>
    </form>
  );
}
