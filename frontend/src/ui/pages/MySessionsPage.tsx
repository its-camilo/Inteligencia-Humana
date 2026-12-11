import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { PostStatus, ResponseStatus, SessionView } from '@/domain/types';
import { isDemoAccount, sessionToEvent } from '@/domain/calendar';
import { calendarSyncable, canCancelSession, sessionAccess } from '@/domain/sessionAccess';
import { useCalendarAutoSync } from '@/application/useCalendarAutoSync';
import { CalendarActions, appUrl } from '@/ui/components/CalendarActions';
import { CalendarAutoSync } from '@/ui/components/CalendarAutoSync';
import { markPromotionSeen, unseenPromotions } from '@/application/promotions';
import { ReviewBox } from '@/ui/components/Rating';
import { PaymentBox } from '@/ui/components/PaymentBox';
import { TutorPayoutBox } from '@/ui/components/TutorPayoutBox';
import { LearnerPayoutNote } from '@/ui/components/LearnerPayoutNote';
import { ReschedulePanel, canReschedule } from '@/ui/components/ReschedulePanel';
import { SessionChat } from '@/ui/components/SessionChat';
import { Button, ButtonLink, Notice } from '@/ui/components/controls';
import { firstName, formatCOP, formatDay, formatRange, modalityLabel, postTypeLabel } from '@/ui/lib/format';
import s from './MySessionsPage.module.css';

const POST_STATUS: Record<PostStatus, string> = {
  OPEN: 'Abierta', FULL: 'Agendada', CANCELLED: 'Retirada', EXPIRED: 'Vencida', DECLINED: 'Rechazada por el tutor',
};
const RESPONSE_STATUS: Record<ResponseStatus, string> = {
  PENDING: 'Esperando respuesta', ACCEPTED: 'Confirmada', REJECTED: 'No elegida',
  WITHDRAWN: 'Retirada', RELEASED: 'Liberada',
};

export function MySessionsPage() {
  const { account } = useSession();
  const { sessions, posts, calendar, waitlist } = useRepositories();
  const id = account!.id;
  const turns = useAsync(() => waitlist.mine(), [waitlist]);
  const [dismissed, setDismissed] = useState<string[]>([]);
  const gotSeat = unseenPromotions(turns.data ?? []).filter((e) => !dismissed.includes(e.id));
  const dismissSeat = (entryId: string) => { markPromotionSeen(entryId); setDismissed((d) => [...d, entryId]); };
  const agenda = useAsync(() => sessions.mine(id), [sessions, id]);
  // Memoizado: el hook sincroniza cuando cambia la referencia. Sin memo, cada render crea un arreglo nuevo,
  // se dispara otra sincronización, y esa actualización de estado vuelve a renderizar: un bucle que bloquea la navegación.
  const syncable = useMemo(() => (agenda.data ? calendarSyncable(agenda.data) : undefined), [agenda.data]);
  const autoSync = useCalendarAutoSync(account!, syncable, appUrl());
  const autoPendingIds = new Set(autoSync.plan.create.map((x) => x.id));
  const myPosts = useAsync(() => posts.list({ authorId: id }), [posts, id]);
  const myResponses = useAsync(() => posts.myResponses(id), [posts, id]);
  const incoming = useAsync(() => posts.incoming(id), [posts, id]);
  const answer = useAction(posts.answer);

  const respond = async (postId: string, accept: boolean) => {
    if ((await answer.run(id, postId, accept)).ok) { incoming.reload(); agenda.reload(); }
  };

  const upcoming = agenda.data?.filter((x) => x.status === 'SCHEDULED') ?? [];
  const past = agenda.data?.filter((x) => x.status !== 'SCHEDULED') ?? [];
  const pendingChoices = myPosts.data?.filter((p) =>
    p.type === 'REQUEST' && !p.targetTutorId && p.status === 'OPEN' && p.responseCount > 0) ?? [];

  return (
    <div className={`container ${s.page}`}>
      <h1 className={s.title}>Mis tutorías</h1>

      {gotSeat.map((e) => (
        <Notice key={e.id} tone="success">
          <strong>¡Te dieron un cupo!</strong> Alguien entregó su lugar en <Link to={`/publicaciones/${e.postId}`}>{e.post.title}</Link> y
          pasaste de la lista de espera a la clase ({formatDay(e.post.startsAt)}, {formatRange(e.post.startsAt, e.post.endsAt)}).{' '}
          <button type="button" className={s.linkButton} onClick={() => dismissSeat(e.id)}>Entendido</button>
        </Notice>
      ))}

      {turns.data?.some((e) => e.status === 'WAITING') ? (
        <Notice>
          Estás en la lista de espera de:{' '}
          {turns.data.filter((e) => e.status === 'WAITING').map((e, n) => (
            <span key={e.id}>{n ? ', ' : ''}<Link to={`/publicaciones/${e.postId}`}>{e.post.title}</Link> (lugar {e.position})</span>
          ))}. Te avisamos aquí si se libera un cupo.
        </Notice>
      ) : null}

      {pendingChoices.length ? (
        <Notice>
          {pendingChoices.length === 1
            ? <>Tienes postulaciones esperando en <Link to={`/publicaciones/${pendingChoices[0]!.id}`}>{pendingChoices[0]!.title}</Link>. Elige a un tutor para agendar.</>
            : <>Tienes postulaciones esperando en {pendingChoices.length} solicitudes. Elige un tutor en cada una para agendar.</>}
        </Notice>
      ) : null}

      {incoming.data?.length ? (
        <section className={s.section} aria-labelledby="recibidas">
          <h2 id="recibidas" className={s.h2}>Solicitudes para ti</h2>
          {answer.error ? <Notice tone="error">{answer.error}</Notice> : null}
          <ul className={s.incoming}>
            {incoming.data.map((p) => (
              <li key={p.id} className={s.request}>
                <div>
                  <p className={s.itemTitle}><Link to={`/publicaciones/${p.id}`}>{p.title}</Link></p>
                  <p className={s.meta}>
                    {[p.author.fullName, p.subject.name, `${formatDay(p.startsAt)}, ${formatRange(p.startsAt, p.endsAt)}`,
                      p.modality === 'IN_PERSON' ? p.place : modalityLabel.VIRTUAL, formatCOP(p.price)].join(' · ')}
                  </p>
                </div>
                <div className={s.row}>
                  <Button tone="primary" size="small" disabled={answer.pending} onClick={() => respond(p.id, true)}>Aceptar</Button>
                  <Button tone="ghost" size="small" disabled={answer.pending} onClick={() => respond(p.id, false)}>Rechazar</Button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className={s.section} aria-labelledby="agenda">
        <h2 id="agenda" className={s.h2}>Agenda</h2>
        <div className={s.syncPanel}>
          <CalendarAutoSync state={autoSync} calendarEnabled={calendar.enabled} accountIsDemo={isDemoAccount(account!)} />
        </div>
        {agenda.loading && !agenda.data ? <p className={s.muted}>Cargando…</p> : upcoming.length === 0 ? (
          <div className={s.empty}>
            <p>No tienes tutorías agendadas.</p>
            <div className={s.row}>
              <ButtonLink to="/cartelera" tone="ghost" size="small">Ver la cartelera</ButtonLink>
              <ButtonLink to="/publicar" tone="primary" size="small">Pedir una tutoría</ButtonLink>
            </div>
          </div>
        ) : (
          <ol className={s.agenda}>
            {upcoming.map((x) => (
              <AgendaItem key={x.id} session={x} onChange={agenda.reload} autoPending={autoSync.enabled && autoPendingIds.has(x.id)} />
            ))}
          </ol>
        )}
      </section>

      <div className={s.cols}>
        <section className={s.section} aria-labelledby="publicaciones">
          <h2 id="publicaciones" className={s.h2}>Mis publicaciones</h2>
          {myPosts.data?.length === 0 ? <p className={s.muted}>Aún no has publicado nada.</p> : (
            <ul className={s.list}>
              {myPosts.data?.map((p) => (
                <li key={p.id}>
                  <Link to={`/publicaciones/${p.id}`} className={s.item}>
                    <span className={s.itemTitle}>{p.title}</span>
                    <span className={s.meta}>
                      {p.targetTutorId ? 'Solicitud directa' : postTypeLabel[p.type]}, {p.subject.name}. {POST_STATUS[p.status]}
                      {p.status === 'OPEN' && !p.targetTutorId
                        ? `, ${p.type === 'OFFER' ? `${p.acceptedCount}/${p.capacity} inscritos` : `${p.responseCount} postulaciones`}`
                        : ''}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={s.section} aria-labelledby="postulaciones">
          <h2 id="postulaciones" className={s.h2}>Mis postulaciones</h2>
          {myResponses.data?.length === 0 ? <p className={s.muted}>No te has postulado a ninguna solicitud.</p> : (
            <ul className={s.list}>
              {myResponses.data?.map((r) => (
                <li key={r.id}>
                  <Link to={`/publicaciones/${r.post.id}`} className={s.item}>
                    <span className={s.itemTitle}>{r.post.title}</span>
                    <span className={s.meta} data-status={r.status}>
                      {firstName(r.post.author.fullName)}, {r.post.subject.name}. {RESPONSE_STATUS[r.status]}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {past.length ? (
        <section className={s.section} aria-labelledby="historial">
          <h2 id="historial" className={s.h2}>Historial</h2>
          <ul className={s.list}>
            {past.map((x) => <PastItem key={x.id} session={x} onChange={agenda.reload} />)}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function PastItem({ session: x, onChange }: { session: SessionView; onChange(): void }) {
  const { calendar } = useRepositories();
  const { account } = useSession();
  const [open, setOpen] = useState(false);
  return (
    <li className={s.item}>
      <span className={s.itemTitle}>{x.post.title}</span>
      <span className={s.meta}>
        {x.status === 'CANCELLED' ? 'Cancelada' : 'Finalizada'}
        {x.status === 'CANCELLED' && calendar.syncedLink(x.id, account!.institutionalEmail) ? ' · Sigue en tu Google Calendar; se quitará al reconectar' : ''}
      </span>
      {x.post.price > 0 && x.myRole === 'TUTOR' ? <TutorPayoutBox session={x} /> : null}
      {x.post.price > 0 && x.myRole === 'LEARNER' ? <LearnerPayoutNote session={x} /> : null}
      <ReviewBox session={x} onDone={onChange} />
      <button type="button" className={s.linkButton} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? 'Ocultar mensajes' : 'Ver mensajes'}
      </button>
      {open ? <SessionChat sessionId={x.id} canWrite={false} /> : null}
    </li>
  );
}

function AgendaItem({ session, onChange, autoPending }: { session: SessionView; onChange(): void; autoPending: boolean }) {
  const { account } = useSession();
  const { sessions, calendar } = useRepositories();
  const cancel = useAction(sessions.cancel);
  const inCalendar = !!calendar.syncedLink(session.id, account!.institutionalEmail);
  const [asking, setAsking] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const p = session.post;
  const d = new Date(p.startsAt);
  const teaching = session.myRole === 'TUTOR';
  const others = session.counterparts.map((c) => firstName(c.fullName));
  const access = sessionAccess(session);
  const cancelable = canCancelSession(session, account!.id, Date.now());

  return (
    <li className={s.slot}>
      <div className={s.date} aria-hidden="true">
        <span className={s.dow}>{d.toLocaleDateString('es-CO', { weekday: 'short' }).replace('.', '')}</span>
        <span className={s.dayNum}>{d.getDate()}</span>
        <span className={s.dow}>{d.toLocaleDateString('es-CO', { month: 'short' }).replace('.', '')}</span>
      </div>
      <div className={s.slotBody}>
        <p className={s.role} data-role={session.myRole}>{teaching ? 'Enseñas' : 'Aprendes'}</p>
        <h3><Link to={`/publicaciones/${p.id}`}>{p.title}</Link></h3>
        <p className={s.meta}>
          {[
            `${d.toLocaleDateString('es-CO', { weekday: 'long', day: 'numeric', month: 'long' })}, ${formatRange(p.startsAt, p.endsAt)}`,
            p.modality === 'IN_PERSON' ? session.placeOrLink || p.place : modalityLabel.VIRTUAL,
            others.length ? `Con ${others.join(', ')}` : 'Aún sin inscritos',
            ...(teaching ? [] : [formatCOP(p.price)]),
          ].join(' · ')}
        </p>
        {session.counterparts.filter((c) => c.phone).map((c) => (
          <p key={c.id} className={s.meta}>Teléfono de {firstName(c.fullName)}: <a href={`tel:${c.phone}`}>{c.phone}</a></p>
        ))}
        {access.calendar ? <CalendarActions session={session} autoPending={autoPending} /> : null}
        {p.price > 0 ? <PaymentBox session={session} onPaid={onChange} /> : null}
        {!access.calendar ? (
          <Notice>Falta aprobar el pago. El calendario, el chat y el cambio de horario se abren cuando el pago se apruebe.</Notice>
        ) : null}
        {access.reschedule && canReschedule(session) ? <ReschedulePanel session={session} onChange={onChange} /> : null}
        {access.chat ? (
          <button type="button" className={s.linkButton} aria-expanded={chatOpen} onClick={() => setChatOpen((o) => !o)}>
            {chatOpen ? 'Cerrar el chat' : 'Abrir el chat'}
          </button>
        ) : null}
        {chatOpen && access.chat ? <SessionChat sessionId={session.id} canWrite={session.status === 'SCHEDULED'} /> : null}
        {cancel.error ? <Notice tone="error">{cancel.error}</Notice> : null}
        {!cancelable && session.status === 'SCHEDULED' && p.capacity > 1 && !teaching ? (
          <p className={s.meta}>Si no puedes asistir, entrega tu cupo desde la publicación. La clase sigue para los demás.</p>
        ) : null}
        {cancelable && asking ? (
          <div className={s.confirm}>
            <p>
              Se avisará a {others.join(', ') || 'los participantes'} y el horario quedará libre.
              {inCalendar ? (calendar.hasAccess(account!.institutionalEmail) ? ' También se quita de Google Calendar.' : ' Se quitará de Google Calendar al reconectarlo.') : ''}
            </p>
            <div className={s.row}>
              <Button tone="danger" size="small" disabled={cancel.pending}
                onClick={async () => {
                  if (!(await cancel.run(account!.id, session.id)).ok) return;
                  if (inCalendar) {
                    // Sin permiso vigente no se abre la ventana de Google: queda pendiente de quitar.
                    await calendar.removeEvent(sessionToEvent(session, appUrl()), account!.institutionalEmail, { silent: true }).catch(() => false);
                  }
                  onChange();
                }}>
                Cancelar tutoría
              </Button>
              <Button tone="ghost" size="small" onClick={() => setAsking(false)}>Mantenerla</Button>
            </div>
          </div>
        ) : cancelable ? (
          <button type="button" className={s.linkButton} onClick={() => setAsking(true)}>Cancelar</button>
        ) : null}
      </div>
    </li>
  );
}
