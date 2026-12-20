import type { CSSProperties } from 'react';
import { Link } from 'react-router-dom';
import type { PostView } from '@/domain/types';
import {
  formatCOP, formatRange, modalityLabel, postTypeLabel, relativeDay, tiltFor,
} from '@/ui/lib/format';
import { TearTabs, tabsFor } from './TearTabs';
import styles from './Flyer.module.css';

type FlyerPost = Pick<PostView,
  'id' | 'type' | 'title' | 'startsAt' | 'endsAt' | 'modality' | 'place' | 'price' | 'capacity'
  | 'responseCount' | 'acceptedCount'> & Partial<Pick<PostView, 'status' | 'targetTutorId'>> & {
  subject: { name: string };
  author: { fullName: string; faculty?: string };
};

interface FlyerProps {
  post: FlyerPost;
  /** board: en la cartelera (enlace). detail: ficha completa. preview: mientras se publica. */
  variant?: 'board' | 'detail' | 'preview';
  /** Índice de la tira que se está arrancando (animación al postularse). */
  tearing?: number | null;
  tilt?: boolean;
  /** Nivel del título: la ficha de detalle usa h1 (es el título de la página). */
  titleAs?: 'h1' | 'h2';
  className?: string;
}

export function Flyer({ post, variant = 'board', tearing = null, tilt = true, titleAs = 'h2', className }: FlyerProps) {
  const Title = titleAs;
  const tabs = tabsFor(post);
  const style = { '--tilt': tilt ? `${tiltFor(post.id)}deg` : '0deg' } as CSSProperties;
  const titleId = `flyer-${post.id}-title`;

  const body = (
    <>
      <span className={styles.pin} aria-hidden="true" />
      <p className={styles.kind}>
        <span>{post.targetTutorId ? 'Solicitud directa' : postTypeLabel[post.type]}</span>
        <span className={styles.subject}>{post.subject.name}</span>
      </p>
      <Title id={titleId} className={styles.title}>{post.title || 'Título de tu publicación'}</Title>
      <dl className={styles.facts}>
        <div>
          <dt>Cuándo</dt>
          <dd>{relativeDay(post.startsAt)}, {formatRange(post.startsAt, post.endsAt)}</dd>
        </div>
        <div>
          <dt>Dónde</dt>
          <dd>{post.modality === 'IN_PERSON' ? post.place || 'Presencial' : modalityLabel.VIRTUAL}</dd>
        </div>
        <div>
          <dt>{post.type === 'OFFER' ? 'Por persona' : 'Pago total'}</dt>
          <dd className={styles.price}>{formatCOP(post.price)}</dd>
        </div>
      </dl>
      <p className={styles.author}>
        {post.author.fullName}
        {post.author.faculty ? <span>, {post.author.faculty}</span> : null}
      </p>
      <TearTabs label={formatCOP(post.price)} total={tabs.total} torn={tabs.torn} tearing={tearing} />
      <p className={styles.caption}>{tabs.caption}</p>
    </>
  );

  const cls = [styles.flyer, styles[post.type === 'REQUEST' ? 'request' : 'offer'], styles[variant], className]
    .filter(Boolean).join(' ');

  if (variant === 'board') {
    // Sin aria-labelledby: el nombre del enlace es todo lo visible (tipo, materia, cuándo, precio),
    // no solo el título. Así se cumple WCAG 2.5.3 (el nombre contiene el texto visible).
    return (
      <Link to={`/publicaciones/${post.id}`} className={cls} style={style}>
        {body}
      </Link>
    );
  }
  return <article className={cls} style={style} aria-labelledby={titleId}>{body}</article>;
}
