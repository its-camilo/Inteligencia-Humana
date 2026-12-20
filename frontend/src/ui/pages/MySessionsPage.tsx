import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useRepositories } from '@/application/RepositoriesContext';
import { useSession } from '@/application/SessionContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { PostStatus, SessionView } from '@/domain/types';
import { sessionToEvent } from '@/domain/calendar';
import { cancelWindowOpen } from '@/domain/rules';
import { standingNotice } from '@/domain/attendance';
import { canCancelSession, isInProgress, pendingReviews, sessionAccess } from '@/domain/sessionAccess';
import { CalendarStatus } from '@/ui/components/CalendarStatus';
import { CalendarCredentialNotice } from '@/ui/components/CalendarCredentialNotice';
import { useCalendarSync } from '@/ui/layout/CalendarSyncBanner';
import { appUrl } from '@/ui/lib/appUrl';
import { markPromotionSeen, unseenPromotions } from '@/application/promotions';
import { ReviewBox } from '@/ui/components/Rating';
import { PaymentBox } from '@/ui/components/PaymentBox';
import { TutorPayoutBox } from '@/ui/components/TutorPayoutBox';
import { LearnerPayoutNote } from '@/ui/components/LearnerPayoutNote';
import { SessionChat } from '@/ui/components/SessionChat';
import { AttendanceBox } from '@/ui/components/AttendanceBox';
import { LoadError } from '@/ui/components/LoadError';
import { Button, ButtonLink, Notice } from '@/ui/components/controls';
import { firstName, formatCOP, formatDay, formatRange, formatTime, modalityLabel, postTypeLabel } from '@/ui/lib/format';
import { postulationMetaLine } from '@/ui/lib/postulationMeta';
import { SessionTimelineList } from '@/ui/pages/SessionTimelineList';
import s from './MySessionsPage.module.css';

const POST_STATUS: Record<PostStatus, string> = {
  OPEN: 'Abierta', FULL: 'Agendada', CANCELLED: 'Retirada', EXPIRED: 'Vencida', DECLINED: 'Rechazada por el tutor',
};
export function MySessionsPage() {
  const { account } = useSession();
  const { sessions, posts, waitlist } = useRepositories();
  const id = account!.id;
  const turns = useAsync(() => waitlist.mine(), [waitlist]);
  const [dismissed, setDismissed] = useState<string[]>([]);
  const gotSeat = unseenPromotions(turns.data ?? []).filter((e) => !dismissed.includes(e.id));
  const dismissSeat = (entryId: string) => { markPromotionSeen(entryId); setDismissed((d) => [...d, entryId]); };
  const agenda = useAsync(() => sessions.mine(id), [sessions, id]);
  const cal = useCalendarSync();
  const myPosts = useAsync(() => posts.list({ authorId: id }), [posts, id]);
  const myResponses = useAsync(() => posts.myResponses(id), [posts, id]);
  const incoming = useAsync(() => posts.incoming(id), [posts, id]);
  const answer = useAction(posts.answer);
  // RF-34: un fallo aquí no debe tapar la página; sin dato no se muestra el aviso.
  const standing = useAsync(() => sessions.attendanceStanding(id), [sessions, id]);
  const absenceNotice = standing.data
    ? standingNotice(standing.data, (iso) => `${formatDay(iso).toLowerCase()}, ${formatTime(iso)}`)
    : null;

  const respond = async (postId: string, accept: boolean) => {
    if ((await answer.run(id, postId, accept)).ok) { incoming.reload(); agenda.reload(); }
  };

  const upcoming = agenda.data?.filter((x) => x.status === 'SCHEDULED') ?? [];
  const past = agenda.data?.filter((x) => x.status !== 'SCHEDULED') ?? [];
  const toReview = pendingReviews(past);
  const pendingChoices = myPosts.data?.filter((p) =>
    p.type === 'REQUEST' && !p.targetTutorId && p.status === 'OPEN' && p.responseCount > 0) ?? [];

  return (
    <div className={`container ${s.page}`}>
      <h1 className={s.title}>Mis tutorías</h1>

      <CalendarCredentialNotice email={account!.institutionalEmail} />

      {gotSeat.map((e) => (
        <Notice key={e.id} tone="success">
          <span>
            <strong>¡Te dieron un cupo!</strong> Alguien entregó su lugar en <Link to={`/publicaciones/${e.postId}`}>{e.post.title}</Link> y
            pasaste de la lista de espera a la clase ({formatDay(e.post.startsAt)}, {formatRange(e.post.startsAt, e.post.endsAt)}).{' '}
            <button type="button" className={s.linkButton} onClick={() => dismissSeat(e.id)}>Entendido</button>
          </span>
        </Notice>
      ))}

      {turns.data?.some((e) => e.status === 'WAITING') ? (
        <Notice>
          <span>
            Estás en la lista de espera de:{' '}
            {turns.data.filter((e) => e.status === 'WAITING').map((e, n) => (
              <span key={e.id}>{n ? ', ' : ''}<Link to={`/publicaciones/${e.postId}`}>{e.post.title}</Link> (lugar {e.position})</span>
            ))}. Te avisamos aquí si se libera un cupo.
          </span>
        </Notice>
      ) : null}

      {pendingChoices.length ? (
        <Notice>
          <span>
            {pendingChoices.length === 1
              ? <>Tienes postulaciones esperando en <Link to={`/publicaciones/${pendingChoices[0]!.id}`}>{pendingChoices[0]!.title}</Link>. Elige a un tutor para agendar.</>
              : <>Tienes postulaciones esperando en {pendingChoices.length} solicitudes. Elige un tutor en cada una para agendar.</>}
          </span>
        </Notice>
      ) : null}

      {incoming.error ? (
        <LoadError level={2} title="No pudimos revisar si tienes solicitudes nuevas." error={incoming.error}
          onRetry={incoming.reload} retrying={incoming.loading} />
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
        {/* Estos avisos van dentro de la agenda: aparecen junto con ella y no empujan hacia abajo lo que ya se veía (CLS).
            Las inasistencias se cargan aparte, pero esa consulta es mucho más corta que la de la agenda. */}
        {agenda.data && absenceNotice ? (
          <div className={s.reviewNotice}><Notice tone={absenceNotice.tone}>{absenceNotice.text}</Notice></div>
        ) : null}
        {toReview.length ? (
          <div className={s.reviewNotice}>
            <Notice>
              {/* Notice es flex: el span mantiene el texto y el enlace en una misma línea. */}
              <span>
                {toReview.length === 1
                  ? <>¿Cómo te fue en <strong>{toReview[0]!.post.title}</strong>? Califica al tutor: ayuda a otros a elegir.</>
                  : <>Tienes {toReview.length} tutorías por calificar. Tu opinión ayuda a otros a elegir tutor.</>}{' '}
                <a href="#historial">Calificar ahora</a>
              </span>
            </Notice>
          </div>
        ) : null}
        {agenda.error ? (
          <LoadError level={3} title="No pudimos cargar tu agenda." error={agenda.error}
            onRetry={agenda.reload} retrying={agenda.loading} />
        ) : agenda.loading && !agenda.data ? <p className={s.muted}>Cargando…</p> : upcoming.length === 0 ? (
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
              <AgendaItem key={x.id} session={x} onChange={agenda.reload} />
            ))}
          </ol>
        )}
        {cal?.active ? (
          <div className={s.row}>
            <Button tone="ghost" size="small" disabled={cal.busy} onClick={() => void cal.resync()}>
              {cal.busy ? 'Sincronizando…' : 'Resincronizar calendar'}
            </Button>
            <p className={s.meta}>Agrega, actualiza o quita en Google Calendar las tutorías de tu agenda. Pide el permiso si falta.</p>
          </div>
        ) : null}
      </section>

      <div className={s.cols}>
        <section className={s.section} aria-labelledby="publicaciones">
          <h2 id="publicaciones" className={s.h2}>Mis publicaciones</h2>
          {myPosts.error ? (
            <LoadError level={3} title="No pudimos cargar tus publicaciones." error={myPosts.error}
              onRetry={myPosts.reload} retrying={myPosts.loading} />
          ) : !myPosts.data ? <p className={s.muted}>Cargando…</p> : myPosts.data.length === 0 ? <p className={s.muted}>Aún no has publicado nada.</p> : (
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
          {myResponses.error ? (
            <LoadError level={3} title="No pudimos cargar tus postulaciones." error={myResponses.error}
              onRetry={myResponses.reload} retrying={myResponses.loading} />
          ) : !myResponses.data ? <p className={s.muted}>Cargando…</p> : myResponses.data.length === 0 ? <p className={s.muted}>No te has postulado a ninguna solicitud.</p> : (
            <ul className={s.list}>
              {myResponses.data?.map((r) => (
                <li key={r.id}>
                  <Link to={`/publicaciones/${r.post.id}`} className={s.item}>
                    <span className={s.itemTitle}>{r.post.title}</span>
                    <span className={s.meta} data-status={r.status}>
                      {firstName(r.post.author.fullName)}, {r.post.subject.name}.{' '}
                      {postulationMetaLine(r.status, r.statusChangedAt ?? r.respondedAt ?? r.createdAt)}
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
  const role = x.myRole === 'TUTOR' ? 'Enseñaste' : 'Aprendiste';
  return (
    <li className={s.item}>
      <span className={s.itemTitle}>{x.post.title}</span>
      <span className={s.meta}>
        {role} · {x.status === 'CANCELLED' ? 'Cancelada' : 'Finalizada'}
        {x.status === 'CANCELLED' && calendar.syncedLink(x.id, account!.institutionalEmail) ? ' · Sigue en tu Google Calendar; se quitará al reconectar' : ''}
      </span>
      {x.timeline ? <SessionTimelineList timeline={x.timeline} /> : null}
      <AttendanceBox session={x} onDone={onChange} />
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

function AgendaItem({ session, onChange }: { session: SessionView; onChange(): void }) {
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
  const autoPending = access.calendar && calendar.enabled && session.status === 'SCHEDULED'
    && Date.parse(session.post.startsAt) > Date.now() && !inCalendar;
  const nowMs = useMinuteClock();
  const live = isInProgress(session, new Date(nowMs));
  const cancelable = canCancelSession(session, account!.id, nowMs);
  const cancelWindow = cancelWindowOpen(session.post, new Date(nowMs));

  return (
    <li className={s.slot}>
      <div className={s.date} aria-hidden="true">
        <span className={s.dow}>{d.toLocaleDateString('es-CO', { weekday: 'short' }).replace('.', '')}</span>
        <span className={s.dayNum}>{d.getDate()}</span>
        <span className={s.dow}>{d.toLocaleDateString('es-CO', { month: 'short' }).replace('.', '')}</span>
      </div>
      <div className={s.slotBody}>
        <div className={s.tags}>
          <p className={s.role} data-role={session.myRole}>{teaching ? 'Enseñas' : 'Aprendes'}</p>
          {live ? <p className={s.live}>En curso</p> : null}
        </div>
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
        {access.calendar ? <CalendarStatus session={session} autoPending={autoPending} /> : null}
        {p.price > 0 ? <PaymentBox session={session} onPaid={onChange} /> : null}
        {!access.calendar ? (
          <Notice>Falta aprobar el pago. El calendario y el chat se abren cuando el pago se apruebe.</Notice>
        ) : null}
        {access.chat ? (
          <button type="button" className={s.linkButton} aria-expanded={chatOpen} onClick={() => setChatOpen((o) => !o)}>
            {chatOpen ? 'Cerrar el chat' : 'Abrir el chat'}
          </button>
        ) : null}
        {chatOpen && access.chat ? <SessionChat sessionId={session.id} canWrite={session.status === 'SCHEDULED'} /> : null}
        <AttendanceBox session={session} onDone={onChange} />
        {cancel.error ? <Notice tone="error">{cancel.error}</Notice> : null}
        {!cancelable && session.status === 'SCHEDULED' && !cancelWindow.ok ? (
          <p className={s.meta}>{cancelWindow.reason}</p>
        ) : !cancelable && session.status === 'SCHEDULED' && p.capacity > 1 && !teaching ? (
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

/**
 * La hora actual, puesta al día cada minuto. Así "En curso", el aviso de cancelación y la pregunta de
 * asistencia cambian solos al llegar la hora, sin recargar la página.
 */
function useMinuteClock(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
