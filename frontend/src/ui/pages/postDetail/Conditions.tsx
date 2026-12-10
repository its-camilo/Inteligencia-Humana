import type { PostView } from '@/domain/types';
import { formatCOP, formatDay, formatRange } from '@/ui/lib/format';
import s from '../PostDetailPage.module.css';

export function Conditions({ post }: { post: PostView }) {
  return (
    <dl className={s.conditions}>
      <div><dt>Fecha</dt><dd>{formatDay(post.startsAt)}</dd></div>
      <div><dt>Hora</dt><dd>{formatRange(post.startsAt, post.endsAt)}</dd></div>
      <div><dt>Lugar</dt><dd>{post.modality === 'IN_PERSON' ? post.place : 'Virtual, enlace por acordar'}</dd></div>
      <div><dt>{post.type === 'OFFER' ? 'Valor por persona' : 'Pago total'}</dt><dd>{formatCOP(post.price)}</dd></div>
    </dl>
  );
}
