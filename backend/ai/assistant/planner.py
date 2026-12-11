"""Planea una acción: qué entidad real es, qué datos faltan, y qué tarjeta mostrar antes de ejecutar.

Cada planificador devuelve uno de estos resultados (diccionarios):
- {'type': 'message'}: respuesta directa, sin acción (no hay candidatos, una consulta, ayuda).
- {'type': 'clarify'}: falta un dato. Se guarda el borrador y la siguiente frase lo completa.
- {'type': 'options'}: hay varias entidades posibles. Cada opción lleva un `pick` firmado por el servidor.
- {'type': 'proposal'}: acción lista. Trae `action`, `args` (lo que ejecutará el confirmar) y `card` (lo que se muestra).

Nada de esto cambia datos. Solo la confirmación ejecuta, y vuelve a validar (ver executors.py).
Las entidades salen siempre de consultas al usuario o al catálogo: nunca se inventa un id, precio u horario.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from accounts.models import Account, FavoriteTutor, TutorProfile
from catalog.models import Subject
from payments import wompi
from payments.guard import payment_pending_ids
from reviews.models import Review
from tutoring import lifecycle
from tutoring import services as tservices
from tutoring.models import (Post, PostResponse, RescheduleProposal, SessionParticipant, TutoringSession,
                             WaitlistEntry)
from ai import engine as search_engine
from ai import parsing

from . import text as tx

MAX_OPTIONS = 6
MAX_BODY = 500
MAX_TITLE = 120
MAX_PLACE = 150
SEATS = [PostResponse.Status.ACCEPTED]
ENTITY_KINDS = ('session', 'response', 'post', 'tutor', 'reschedule')
CHOICE_KEYS = {'subject_id', 'modality', 'accept', 'duration'}
PLANNABLE = frozenset({
    'publish_offer', 'publish_request', 'book_offer', 'pay', 'cancel_session', 'confirm_session',
    'give_up_seat', 'withdraw_response', 'choose_response', 'answer_direct', 'join_waitlist', 'leave_waitlist',
    'favorite_add', 'favorite_remove', 'send_message', 'reschedule', 'reschedule_answer', 'reschedule_withdraw',
    'review_session', 'cancel_post', 'list_sessions',
})


@dataclass
class Cand:
    """Una entidad real a la que el usuario puede actuar, con el texto con el que se la reconoce."""
    pick: str
    label: str
    haystack: str
    starts: datetime | None = None


@dataclass
class Ctx:
    account: Account
    raw: str                 # frase tal cual; vacía cuando la respuesta vino de un botón
    intent: str
    slots: dict
    continued: bool          # ¿la frase completa un borrador anterior?
    today: date
    folded: str = ''
    rest: str = ''           # frase sin fechas ni franjas: lo que queda para nombrar algo
    day: date | None = None
    part: str | None = None

    def __post_init__(self):
        self.folded = tx.fold(self.raw)
        part, rest = parsing.parse_part_of_day(self.folded)
        day, _, rest = parsing.parse_dates(rest, self.today)
        self.part, self.day, self.rest = part, day, rest


# ---------- Formas de respuesta ----------

def _msg(text: str, tone: str = 'info') -> dict:
    return {'type': 'message', 'message': text, 'tone': tone}


def _ask(ctx: Ctx, question: str) -> dict:
    return {'type': 'clarify', 'message': question, 'intent': ctx.intent, 'slots': ctx.slots}


def _options(ctx: Ctx, question: str, pairs: list[tuple[str, str]]) -> dict:
    return {'type': 'options', 'message': question, 'intent': ctx.intent, 'slots': ctx.slots,
            'options': [{'label': label, 'pick': pick} for label, pick in pairs[:MAX_OPTIONS]]}


def _proposal(ctx: Ctx, action: str, args: dict, title: str, details: list[tuple[str, str]], *,
              amount: int | None = None, consequences: list[str], confirm: str, checkout: bool = False) -> dict:
    return {
        'type': 'proposal', 'action': action, 'args': args, 'message': 'Revisa la acción antes de confirmarla.',
        'card': {
            'action': action, 'title': title, 'details': [{'label': k, 'value': v} for k, v in details],
            'amount': amount, 'consequences': consequences, 'confirm_label': confirm, 'checkout': checkout,
        },
    }


def _is_entity(pick: str) -> bool:
    return bool(re.fullmatch(r'(?:%s):\d+' % '|'.join(ENTITY_KINDS), pick or ''))


def _pk(pick: str) -> int:
    return int(pick.split(':', 1)[1])


def _money(value: int) -> str:
    return 'Gratis' if not value else search_engine._money(value)


def _other_name(session: TutoringSession, me: Account) -> str:
    others = [p.account.full_name for p in session.participants.all() if p.account_id != me.pk]
    return others[0] if others else 'la otra persona'


def _session_cand(session: TutoringSession, me: Account) -> Cand:
    post = session.post
    other = _other_name(session, me)
    return Cand(pick=f'session:{session.pk}', label=f'{post.subject.name} con {other} · {tx.local_label(post.starts_at)}',
                haystack=f'{post.subject.name} {other} {post.title}', starts=post.starts_at)


def _sessions_of(me: Account, status: str, *extra_q: Q):
    return (TutoringSession.objects.filter(participants__account=me, status=status, *extra_q)
            .select_related('post__subject').prefetch_related('participants__account').distinct()
            .order_by('post__starts_at'))


def _post_cand(post: Post, extra: str = '') -> Cand:
    label = f'{post.title} · {tx.local_label(post.starts_at)}'
    if post.price:
        label += f' · {_money(post.price)}'
    return Cand(pick=f'post:{post.pk}', label=label,
                haystack=f'{post.title} {post.subject.name} {post.author.full_name} {extra}', starts=post.starts_at)


def choose(ctx: Ctx, cands: list[Cand], *, none_text: str, question: str,
           by_date: bool = True) -> tuple[Cand | None, dict | None]:
    """Elige una entidad. Devuelve (candidato, None) o (None, respuesta que pide aclarar o informa).

    Orden: la que ya quedó en el borrador; si no, filtrar por fecha, franja y nombre; si sigue habiendo
    varias, preguntar con opciones. Nunca adivina entre varias.
    """
    if not cands:
        return None, _msg(none_text)
    by_pick = {c.pick: c for c in cands}
    chosen = ctx.slots.get('entity')
    if chosen in by_pick:
        return by_pick[chosen], None
    ctx.slots.pop('entity', None)
    pool = list(cands)
    if ctx.day and by_date:
        dated = [c for c in pool if c.starts and timezone.localtime(c.starts).date() == ctx.day]
        if not dated:
            return None, _msg(f'No encontré nada para el {ctx.day:%d/%m} entre tus opciones. {none_text}')
        pool = dated
    if ctx.part:
        parted = [c for c in pool if c.starts and tx.part_of(c.starts) == ctx.part]
        pool = parted or pool
    names = ' '.join(sorted(tx.name_tokens(ctx.rest)))
    if names:
        scores = [(tx.match_score(names, c.haystack), c) for c in pool]
        best = max(s for s, _ in scores)
        if best == 0:
            return None, _options(ctx, f'No encontré nada con «{names}». Estas son tus opciones:',
                                  [(c.label, c.pick) for c in pool])
        pool = [c for s, c in scores if s == best]
    ordinal = tx.parse_ordinal(ctx.folded)
    if ordinal is not None and ordinal < len(pool):
        return pool[ordinal], None
    if len(pool) == 1:
        return pool[0], None
    return None, _options(ctx, question, [(c.label, c.pick) for c in pool])


def _entity_ctx_pick(ctx: Ctx, cand: Cand) -> None:
    """Deja la entidad en el borrador para que la siguiente frase (p. ej. el mensaje) la use."""
    ctx.slots['entity'] = cand.pick


# ---------- Consultas de candidatos ----------

def _request_pay_cands(me: Account) -> list[Cand]:
    """Solicitudes con una elección pendiente de pago: el autor paga para confirmar al tutor.

    Cubre la solicitud abierta (tras elegir a un postulante) y la directa (tras aceptar el tutor):
    en ambos casos la respuesta queda PENDING y la tutoría solo se agenda al aprobarse el pago.
    No se aparta ningún cupo mientras tanto.
    """
    rows = (PostResponse.objects.filter(status=PostResponse.Status.PENDING, post__author=me,
                                        post__type=Post.Type.REQUEST, post__status=Post.Status.OPEN,
                                        post__price__gt=0, post__starts_at__gt=timezone.now())
            .select_related('post__subject', 'post__author', 'responder'))
    cands = []
    for r in rows:
        p = r.post
        cands.append(Cand(pick=f'response:{r.pk}',
                          label=f'{p.subject.name} con {r.responder.full_name} · {tx.local_label(p.starts_at)} · {_money(p.price)}',
                          haystack=f'{p.subject.name} {p.title} {r.responder.full_name}', starts=p.starts_at))
    return cands


def _pay_session_cands(me: Account) -> list[Cand]:
    learner_sessions = list(_sessions_of(me, TutoringSession.Status.SCHEDULED,
                                         Q(participants__role=SessionParticipant.Role.LEARNER)))
    pending = payment_pending_ids([s.pk for s in learner_sessions], me)
    return [_session_cand(s, me) for s in learner_sessions if s.pk in pending and s.post.price > 0]


def _seat_posts(me: Account):
    """Clases en las que tengo cupo confirmado y que todavía no empiezan."""
    now = timezone.now()
    rows = (PostResponse.objects.filter(responder=me, status__in=SEATS, post__type=Post.Type.OFFER,
                                        post__starts_at__gt=now).select_related('post__subject', 'post__author'))
    seen, posts = set(), []
    for r in rows:
        if r.post_id not in seen:
            seen.add(r.post_id)
            posts.append(r.post)
    return posts


def _open_offers_with_seat_left(ctx: Ctx) -> list[Post]:
    f = parsing.parse_rules(ctx.raw, list(Subject.objects.all()), ctx.today)
    offers = search_engine._find_offers(f, ctx.account, limit=50)
    mine = set(PostResponse.objects.filter(responder=ctx.account, status__in=SEATS)
               .values_list('post_id', flat=True))
    return [p for p in offers if p.pk not in mine and tservices.seats_taken(p) < p.capacity]


# ---------- Planificadores por acción ----------

def plan_list_sessions(ctx: Ctx) -> dict:
    rows = list(_sessions_of(ctx.account, TutoringSession.Status.SCHEDULED)[:5])
    if not rows:
        return _msg('No tienes tutorías programadas por ahora.')
    lines = [f'{i}. {s.post.subject.name} con {_other_name(s, ctx.account)}, {tx.when_text(s.post.starts_at)}'
             for i, s in enumerate(rows, start=1)]
    return _msg('Tus próximas tutorías:\n' + '\n'.join(lines))


def plan_cancel_session(ctx: Ctx) -> dict:
    cands = [_session_cand(s, ctx.account) for s in _sessions_of(ctx.account, TutoringSession.Status.SCHEDULED)]
    cand, reply = choose(ctx, cands, none_text='No tienes tutorías programadas para cancelar.',
                         question='¿Cuál tutoría quieres cancelar?')
    if reply:
        return reply
    session = TutoringSession.objects.select_related('post__subject').get(pk=_pk(cand.pick))
    post = session.post
    return _proposal(
        ctx, 'cancel_session', {'session_id': session.pk},
        title='Cancelar tutoría',
        details=[('Materia', post.subject.name), ('Con', _other_name(session, ctx.account)),
                 ('Cuándo', tx.when_text(post.starts_at))],
        amount=post.price or None,
        consequences=['La tutoría se cancela para las dos personas y el horario queda libre.',
                      'Si ya pagaste, el reembolso lo revisa un administrador. No se devuelve dinero desde aquí.'],
        confirm='Cancelar tutoría')


def plan_confirm_session(ctx: Ctx) -> dict:
    now = timezone.now()
    lifecycle.complete_due_sessions(now)
    cands = [_session_cand(s, ctx.account) for s in _sessions_of(ctx.account, TutoringSession.Status.SCHEDULED)
             if s.post.starts_at <= now]
    cand, reply = choose(ctx, cands, none_text='No tienes tutorías que ya hayan empezado para confirmar.',
                         question='¿Cuál tutoría se realizó?')
    if reply:
        return reply
    session = TutoringSession.objects.select_related('post__subject').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'confirm_session', {'session_id': session.pk}, title='Confirmar que la tutoría se realizó',
        details=[('Materia', session.post.subject.name), ('Con', _other_name(session, ctx.account)),
                 ('Cuándo', tx.when_text(session.post.starts_at))],
        consequences=['Confirmas que la tutoría ocurrió. Queda cerrada cuando confirman las dos personas.'],
        confirm='Confirmar')


def plan_pay(ctx: Ctx) -> dict:
    cands = _request_pay_cands(ctx.account) + _pay_session_cands(ctx.account)
    cand, reply = choose(ctx, cands, none_text='No tienes tutorías ni clases por pagar.',
                         question='¿Cuál quieres pagar?')
    if reply:
        return reply
    if not wompi.is_configured():
        return _msg('Los pagos en línea no están disponibles por ahora. No puedo llevarte al pago.', 'error')
    kind, pk = cand.pick.split(':', 1)
    if kind == 'response':
        response = PostResponse.objects.select_related('post__subject').get(pk=int(pk))
        post = response.post
        args = {'kind': 'response', 'id': response.pk}
    else:
        session = TutoringSession.objects.select_related('post__subject').get(pk=int(pk))
        post = session.post
        args = {'kind': 'session', 'id': session.pk}
    return _proposal(
        ctx, 'pay', args, title='Pagar tutoría',
        details=[('Materia', post.subject.name), ('Cuándo', tx.when_text(post.starts_at))],
        amount=post.price,
        consequences=['Te llevamos al pago seguro de Wompi. Aquí no se cobra nada.',
                      'El cupo queda confirmado solo cuando Wompi aprueba el pago.'],
        confirm='Ir a pagar en Wompi', checkout=True)


def plan_give_up_seat(ctx: Ctx) -> dict:
    cands = [_post_cand(p) for p in _seat_posts(ctx.account)]
    cand, reply = choose(ctx, cands, none_text='No tienes un cupo en clases que aún no empiezan.',
                         question='¿Cuál cupo quieres entregar?')
    if reply:
        return reply
    post = Post.objects.select_related('subject').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'give_up_seat', {'post_id': post.pk}, title='Entregar mi cupo',
        details=[('Clase', post.title), ('Cuándo', tx.when_text(post.starts_at))],
        amount=post.price or None,
        consequences=['Dejas la clase y tu horario queda libre.',
                      'La primera persona de la lista de espera recibe el cupo.',
                      'Si ya pagaste, el reembolso lo revisa un administrador.'],
        confirm='Entregar cupo')


def plan_withdraw_response(ctx: Ctx) -> dict:
    rows = (PostResponse.objects.filter(responder=ctx.account, status=PostResponse.Status.PENDING,
                                        post__type=Post.Type.REQUEST, post__status=Post.Status.OPEN,
                                        post__target_tutor__isnull=True)
            .select_related('post__subject', 'post__author'))
    cands = [Cand(pick=f'response:{r.pk}', label=f'{r.post.title} · {tx.local_label(r.post.starts_at)}',
                  haystack=f'{r.post.title} {r.post.subject.name} {r.post.author.full_name}',
                  starts=r.post.starts_at) for r in rows]
    cand, reply = choose(ctx, cands, none_text='No tienes postulaciones pendientes para retirar.',
                         question='¿Cuál postulación quieres retirar?')
    if reply:
        return reply
    response = PostResponse.objects.select_related('post__subject').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'withdraw_response', {'response_id': response.pk}, title='Retirar mi postulación',
        details=[('Solicitud', response.post.title), ('Cuándo', tx.when_text(response.post.starts_at))],
        consequences=['Tu postulación deja de contar. La persona que pidió la tutoría ya no la verá como pendiente.'],
        confirm='Retirar postulación')


def plan_choose_response(ctx: Ctx) -> dict:
    rows = (PostResponse.objects.filter(status=PostResponse.Status.PENDING, post__author=ctx.account,
                                        post__type=Post.Type.REQUEST, post__status=Post.Status.OPEN,
                                        post__target_tutor__isnull=True)
            .select_related('post__subject', 'responder'))
    cands = [Cand(pick=f'response:{r.pk}', label=f'{r.responder.full_name} para «{r.post.title}»',
                  haystack=f'{r.responder.full_name} {r.post.subject.name} {r.post.title}', starts=r.post.starts_at)
             for r in rows]
    cand, reply = choose(ctx, cands, none_text='Nadie se ha postulado a tus solicitudes abiertas.',
                         question='¿A cuál postulación quieres elegir?')
    if reply:
        return reply
    response = PostResponse.objects.select_related('post__subject', 'responder').get(pk=_pk(cand.pick))
    post = response.post
    consequences = ['Las demás postulaciones de esta solicitud se descartan.']
    if post.price:
        consequences.append('No se agenda nada hasta que pagues en Wompi: el cupo se confirma cuando el pago queda aprobado.')
    else:
        consequences.append('La tutoría queda agendada al instante con las dos personas.')
    return _proposal(
        ctx, 'choose_response', {'response_id': response.pk}, title='Elegir a esta persona',
        details=[('Persona', response.responder.full_name), ('Solicitud', post.title),
                 ('Cuándo', tx.when_text(post.starts_at)), ('Materia', post.subject.name)],
        amount=post.price or None, consequences=consequences, confirm='Elegir')


def plan_answer_direct(ctx: Ctx) -> dict:
    # El tutor ya respondió si dejó una postulación viva (PENDING a la espera del pago, o ACCEPTED).
    answered = set(PostResponse.objects.filter(responder=ctx.account,
                                               status__in=[PostResponse.Status.PENDING, PostResponse.Status.ACCEPTED],
                                               post__target_tutor=ctx.account)
                   .values_list('post_id', flat=True))
    rows = (Post.objects.filter(target_tutor=ctx.account, status=Post.Status.OPEN, starts_at__gt=timezone.now())
            .exclude(pk__in=answered).select_related('subject', 'author'))
    cands = [Cand(pick=f'post:{p.pk}', label=f'{p.author.full_name} pide {p.subject.name} · {tx.local_label(p.starts_at)}',
                  haystack=f'{p.author.full_name} {p.subject.name} {p.title}', starts=p.starts_at) for p in rows]
    cand, reply = choose(ctx, cands, none_text='No tienes solicitudes directas pendientes.',
                         question='¿Cuál solicitud quieres responder?')
    if reply:
        return reply
    if 'accept' not in ctx.slots:
        folded = ctx.folded
        if re.search(r'\b(rechaz\w*|declin\w*|no acept\w*|no quiero)\b', folded):
            ctx.slots['accept'] = 'no'
        elif re.search(r'\b(acept\w*|si|ok)\b', folded):
            ctx.slots['accept'] = 'yes'
        else:
            _entity_ctx_pick(ctx, cand)
            return _options(ctx, '¿Aceptas o rechazas esta solicitud?',
                            [('Aceptar', 'choice:accept:yes'), ('Rechazar', 'choice:accept:no')])
    post = Post.objects.select_related('subject', 'author').get(pk=_pk(cand.pick))
    accepted = ctx.slots['accept'] == 'yes'
    if accepted:
        if post.price:
            consequences = ['El estudiante debe pagar en Wompi; no se agenda ni se aparta nada hasta que el pago quede aprobado.']
        else:
            consequences = ['La tutoría se agenda al instante y tu horario queda bloqueado.']
        return _proposal(
            ctx, 'answer_direct', {'post_id': post.pk, 'accepted': True}, title='Aceptar solicitud',
            details=[('Estudiante', post.author.full_name), ('Materia', post.subject.name),
                     ('Cuándo', tx.when_text(post.starts_at)), ('Precio', _money(post.price))],
            amount=post.price or None,
            consequences=consequences,
            confirm='Aceptar solicitud')
    return _proposal(
        ctx, 'answer_direct', {'post_id': post.pk, 'accepted': False}, title='Rechazar solicitud',
        details=[('Estudiante', post.author.full_name), ('Materia', post.subject.name),
                 ('Cuándo', tx.when_text(post.starts_at))],
        consequences=['La solicitud se rechaza y el estudiante lo ve en sus avisos.'],
        confirm='Rechazar solicitud')


def plan_book_offer(ctx: Ctx) -> dict:
    offers = _open_offers_with_seat_left(ctx)
    cands = [_post_cand(p, extra=p.author.full_name) for p in offers]
    cand, reply = choose(ctx, cands, none_text='No encontré clases con cupo libre para eso. Prueba con otra materia o mira la cartelera.',
                         question='¿Cuál clase quieres tomar?')
    if reply:
        return reply
    post = Post.objects.select_related('subject', 'author').get(pk=_pk(cand.pick))
    if post.price and not wompi.is_configured():
        return _msg('Esta clase tiene costo y los pagos en línea no están disponibles, así que no puedo llevarte al pago.', 'error')
    if post.price:
        consequences = ['No se aparta ningún cupo: te llevamos al pago seguro de Wompi.',
                        'El cupo se confirma solo cuando Wompi aprueba el pago y todavía hay lugar.',
                        'Si al aprobar el pago ya no queda cupo, un administrador revisa la devolución.']
    else:
        consequences = ['Quedas agendado al instante, con el horario bloqueado.']
    return _proposal(
        ctx, 'book_offer', {'post_id': post.pk}, title='Tomar cupo en la clase',
        details=[('Clase', post.title), ('Materia', post.subject.name), ('Tutor', post.author.full_name),
                 ('Cuándo', tx.when_text(post.starts_at)), ('Modalidad', 'Virtual' if post.modality == 'VIRTUAL' else 'Presencial')],
        amount=post.price or None, consequences=consequences,
        confirm='Ir a pagar en Wompi' if post.price else 'Tomar cupo',
        checkout=bool(post.price))


def plan_join_waitlist(ctx: Ctx) -> dict:
    now = timezone.now()
    full = []
    for p in (Post.objects.filter(type=Post.Type.OFFER, status__in=[Post.Status.OPEN, Post.Status.FULL],
                                  starts_at__gt=now, target_tutor__isnull=True, author__is_active=True)
              .exclude(author=ctx.account).exclude(author__tutor_profile__approval_status='REJECTED')
              .select_related('subject', 'author')[:200]):
        if tservices.seats_taken(p) < p.capacity:
            continue
        if p.responses.filter(responder=ctx.account, status__in=SEATS).exists():
            continue
        if p.waitlist.filter(account=ctx.account, status=WaitlistEntry.Status.WAITING).exists():
            continue
        full.append(p)
    cands = [_post_cand(p, extra=p.author.full_name) for p in full]
    cand, reply = choose(ctx, cands, none_text='No hay clases llenas en las que puedas entrar a la lista de espera.',
                         question='¿En cuál clase llena quieres esperar?')
    if reply:
        return reply
    post = Post.objects.select_related('subject', 'author').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'join_waitlist', {'post_id': post.pk}, title='Entrar a la lista de espera',
        details=[('Clase', post.title), ('Materia', post.subject.name), ('Cuándo', tx.when_text(post.starts_at))],
        consequences=['Quedas en la fila. Si alguien deja su cupo, el primero de la fila lo recibe.',
                      'Puedes salir de la fila cuando quieras.'],
        confirm='Entrar a la fila')


def plan_leave_waitlist(ctx: Ctx) -> dict:
    rows = WaitlistEntry.objects.filter(account=ctx.account, status=WaitlistEntry.Status.WAITING).select_related('post__subject')
    cands = [Cand(pick=f'post:{e.post_id}', label=f'{e.post.title} · {tx.local_label(e.post.starts_at)}',
                  haystack=f'{e.post.title} {e.post.subject.name}', starts=e.post.starts_at) for e in rows]
    cand, reply = choose(ctx, cands, none_text='No estás en ninguna lista de espera.',
                         question='¿De cuál lista quieres salir?')
    if reply:
        return reply
    post = Post.objects.select_related('subject').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'leave_waitlist', {'post_id': post.pk}, title='Salir de la lista de espera',
        details=[('Clase', post.title), ('Cuándo', tx.when_text(post.starts_at))],
        consequences=['Pierdes tu lugar en la fila.'], confirm='Salir de la fila')


def plan_favorite_add(ctx: Ctx) -> dict:
    names = tx.name_tokens(ctx.rest)
    if not names:
        return _ask(ctx, '¿A qué tutor quieres agregar a favoritos? Escribe su nombre.')
    followed = set(FavoriteTutor.objects.filter(account=ctx.account).values_list('tutor_id', flat=True))
    tutors = (Account.objects.filter(is_active=True, tutor_profile__active=True,
                                     tutor_profile__approval_status=TutorProfile.Approval.APPROVED)
              .exclude(pk=ctx.account.pk).exclude(pk__in=followed)
              .prefetch_related('tutor_profile__subjects')[:500])
    cands = []
    for t in tutors:
        subjects = ' '.join(s.name for s in t.tutor_profile.subjects.all())
        if tx.match_score(' '.join(names), t.full_name) > 0:
            cands.append(Cand(pick=f'tutor:{t.pk}', label=t.full_name, haystack=f'{t.full_name} {subjects}'))
    cand, reply = choose(ctx, cands, none_text='No encontré un tutor con ese nombre.',
                         question='¿Cuál de estos tutores?')
    if reply:
        return reply
    tutor = Account.objects.get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'favorite_add', {'tutor_id': tutor.pk}, title='Agregar a favoritos',
        details=[('Tutor', tutor.full_name)],
        consequences=['Verás sus clases abiertas en la sección de favoritos.'], confirm='Agregar a favoritos')


def plan_favorite_remove(ctx: Ctx) -> dict:
    rows = FavoriteTutor.objects.filter(account=ctx.account).select_related('tutor')
    cands = [Cand(pick=f'tutor:{f.tutor_id}', label=f.tutor.full_name, haystack=f.tutor.full_name) for f in rows]
    cand, reply = choose(ctx, cands, none_text='No tienes tutores en favoritos.',
                         question='¿A cuál tutor quitas de favoritos?')
    if reply:
        return reply
    tutor = Account.objects.get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'favorite_remove', {'tutor_id': tutor.pk}, title='Quitar de favoritos',
        details=[('Tutor', tutor.full_name)],
        consequences=['Dejas de ver sus clases abiertas en favoritos.'], confirm='Quitar de favoritos')


def plan_send_message(ctx: Ctx) -> dict:
    sessions = list(_sessions_of(ctx.account, TutoringSession.Status.SCHEDULED))
    pending = payment_pending_ids([s.pk for s in sessions], ctx.account)
    cands = [_session_cand(s, ctx.account) for s in sessions if s.pk not in pending]
    cand, reply = choose(ctx, cands, none_text='No tienes tutorías programadas con chat abierto.',
                         question='¿En cuál tutoría quieres escribir?')
    if reply:
        return reply
    body = tx.extract_body(ctx.raw)
    if not body and ctx.continued and ctx.raw:
        body = ctx.raw.strip()  # respuesta a \"¿qué mensaje?\": toda la frase es el mensaje
    if not body:
        _entity_ctx_pick(ctx, cand)
        return _ask(ctx, '¿Qué mensaje le escribimos? Dilo tal cual; los datos de contacto se ocultan solos.')
    body = ' '.join(body.split())[:MAX_BODY]
    session = TutoringSession.objects.select_related('post__subject').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'send_message', {'session_id': session.pk, 'body': body}, title='Enviar mensaje en el chat',
        details=[('Para', _other_name(session, ctx.account)), ('Tutoría', session.post.subject.name),
                 ('Mensaje', body)],
        consequences=['El mensaje queda en el chat de la tutoría y lo ven las dos personas.',
                      'Los correos, teléfonos y enlaces de contacto se ocultan antes de guardarlo.'],
        confirm='Enviar mensaje')


def _new_schedule(ctx: Ctx, session: TutoringSession) -> tuple[datetime, datetime] | dict:
    """Nuevo horario que dijo la persona, o la pregunta que falta. Misma duración si no dice otra."""
    day = ctx.day or (date.fromisoformat(ctx.slots['day']) if ctx.slots.get('day') else None)
    if day is None:
        return _ask(ctx, '¿Para qué día quieres cambiar la tutoría?')
    rng = tx.parse_range(ctx.folded)
    clock = None if rng else (tx.parse_clock(ctx.folded) or (
        time.fromisoformat(ctx.slots['start']) if ctx.slots.get('start') else None))
    if rng is None and clock is None:
        ctx.slots['day'] = day.isoformat()
        return _ask(ctx, '¿A qué hora empezaría la tutoría?')
    tz = timezone.get_current_timezone()
    if rng:
        start, end = (datetime.combine(day, rng[0], tz), datetime.combine(day, rng[1], tz))
    else:
        duration = session.post.ends_at - session.post.starts_at
        start = datetime.combine(day, clock, tz)
        end = start + duration
    return start, end


def plan_reschedule(ctx: Ctx) -> dict:
    now = timezone.now()
    sessions = [s for s in _sessions_of(ctx.account, TutoringSession.Status.SCHEDULED)
                if s.post.starts_at > now and s.post.capacity == 1 and len(s.participants.all()) == 2
                and not s.reschedules.filter(status=RescheduleProposal.Status.PENDING).exists()]
    pending = payment_pending_ids([s.pk for s in sessions], ctx.account)
    cands = [_session_cand(s, ctx.account) for s in sessions if s.pk not in pending]
    cand, reply = choose(ctx, cands, none_text='No tienes tutorías que puedas reprogramar ahora.',
                         question='¿Cuál tutoría quieres mover?', by_date=False)
    if reply:
        return reply
    session = TutoringSession.objects.select_related('post__subject').prefetch_related('participants__account').get(pk=_pk(cand.pick))
    schedule = _new_schedule(ctx, session)
    if isinstance(schedule, dict):
        ctx.slots['entity'] = cand.pick
        return schedule
    start, end = schedule
    if start <= now:
        return _msg('El nuevo horario tiene que ser en el futuro.', 'error')
    ctx.slots.update({'day': start.astimezone(timezone.get_current_timezone()).date().isoformat(),
                      'start': start.astimezone(timezone.get_current_timezone()).strftime('%H:%M')})
    old = session.post
    return _proposal(
        ctx, 'reschedule', {'session_id': session.pk, 'starts_at': start.isoformat(), 'ends_at': end.isoformat()},
        title='Proponer nuevo horario',
        details=[('Tutoría', old.subject.name), ('Con', _other_name(session, ctx.account)),
                 ('Horario actual', tx.when_text(old.starts_at)), ('Nuevo horario', tx.when_text(start))],
        consequences=['La otra persona debe aceptar. Hasta entonces el horario no cambia.',
                      'Solo se puede tener una propuesta pendiente por tutoría.'],
        confirm='Proponer horario')


def plan_reschedule_answer(ctx: Ctx) -> dict:
    rows = (RescheduleProposal.objects.filter(status=RescheduleProposal.Status.PENDING,
                                              session__participants__account=ctx.account,
                                              session__status=TutoringSession.Status.SCHEDULED)
            .exclude(proposed_by=ctx.account).select_related('session__post__subject').distinct())
    cands = [Cand(pick=f'reschedule:{r.pk}',
                  label=f'{r.session.post.subject.name} · nuevo horario {tx.when_text(r.new_starts_at)}',
                  haystack=f'{r.session.post.subject.name} {r.session.post.title}', starts=r.new_starts_at) for r in rows]
    cand, reply = choose(ctx, cands, none_text='No tienes propuestas de horario por responder.',
                         question='¿Cuál propuesta quieres responder?')
    if reply:
        return reply
    if 'accept' not in ctx.slots:
        if re.search(r'\b(rechaz\w*|no acept\w*|no puedo|no me sirve)\b', ctx.folded):
            ctx.slots['accept'] = 'no'
        elif re.search(r'\b(acept\w*|si|ok|de acuerdo)\b', ctx.folded):
            ctx.slots['accept'] = 'yes'
        else:
            _entity_ctx_pick(ctx, cand)
            return _options(ctx, '¿Aceptas el nuevo horario?',
                            [('Aceptar', 'choice:accept:yes'), ('Rechazar', 'choice:accept:no')])
    proposal = RescheduleProposal.objects.select_related('session__post__subject').get(pk=_pk(cand.pick))
    accepted = ctx.slots['accept'] == 'yes'
    post = proposal.session.post
    if accepted:
        return _proposal(
            ctx, 'reschedule_answer', {'proposal_id': proposal.pk, 'accepted': True}, title='Aceptar nuevo horario',
            details=[('Tutoría', post.subject.name), ('Horario actual', tx.when_text(post.starts_at)),
                     ('Nuevo horario', tx.when_text(proposal.new_starts_at))],
            consequences=['El horario de la tutoría cambia para las dos personas.'], confirm='Aceptar horario')
    return _proposal(
        ctx, 'reschedule_answer', {'proposal_id': proposal.pk, 'accepted': False}, title='Rechazar nuevo horario',
        details=[('Tutoría', post.subject.name), ('Horario actual', tx.when_text(post.starts_at))],
        consequences=['Se mantiene el horario actual.'], confirm='Rechazar horario')


def plan_reschedule_withdraw(ctx: Ctx) -> dict:
    rows = (RescheduleProposal.objects.filter(status=RescheduleProposal.Status.PENDING, proposed_by=ctx.account)
            .select_related('session__post__subject'))
    cands = [Cand(pick=f'reschedule:{r.pk}', label=f'{r.session.post.subject.name} · {tx.when_text(r.new_starts_at)}',
                  haystack=r.session.post.subject.name, starts=r.new_starts_at) for r in rows]
    cand, reply = choose(ctx, cands, none_text='No tienes propuestas de horario pendientes.',
                         question='¿Cuál propuesta quieres retirar?')
    if reply:
        return reply
    proposal = RescheduleProposal.objects.select_related('session__post__subject').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'reschedule_withdraw', {'proposal_id': proposal.pk}, title='Retirar propuesta de horario',
        details=[('Tutoría', proposal.session.post.subject.name),
                 ('Horario propuesto', tx.when_text(proposal.new_starts_at))],
        consequences=['La propuesta se retira. El horario no cambia.'], confirm='Retirar propuesta')


def _rating_from(ctx: Ctx) -> int | None:
    if 'rating' in ctx.slots:
        return ctx.slots['rating']
    rating = tx.parse_rating(ctx.folded)
    if rating is None and ctx.continued and re.fullmatch(r'\s*[1-5]\s*', ctx.raw or ''):
        rating = int(ctx.raw.strip())
    return rating


def plan_review_session(ctx: Ctx) -> dict:
    lifecycle.complete_due_sessions()
    rows = (TutoringSession.objects.filter(status=TutoringSession.Status.COMPLETED,
                                           participants__account=ctx.account,
                                           participants__role=SessionParticipant.Role.LEARNER)
            .exclude(reviews__reviewer=ctx.account).select_related('post__subject').prefetch_related('participants__account')
            .distinct().order_by('-post__starts_at'))
    cands = [_session_cand(s, ctx.account) for s in rows]
    cand, reply = choose(ctx, cands, none_text='No tienes tutorías realizadas pendientes de calificar.',
                         question='¿Cuál tutoría quieres calificar?')
    if reply:
        return reply
    rating = _rating_from(ctx)
    if rating is None:
        _entity_ctx_pick(ctx, cand)
        return _ask(ctx, '¿Cuántas estrellas le das, de 1 a 5?')
    if not 1 <= rating <= 5:
        return _msg('La calificación va de 1 a 5 estrellas.', 'error')
    ctx.slots['rating'] = rating
    session = TutoringSession.objects.select_related('post__subject').prefetch_related('participants__account').get(pk=_pk(cand.pick))
    comment = tx.extract_body(ctx.raw)[:500]
    tutor = session.participants.get(role=SessionParticipant.Role.TUTOR).account
    if Review.objects.filter(session=session, reviewer=ctx.account).exists():
        return _msg('Ya calificaste esta tutoría.')
    return _proposal(
        ctx, 'review_session', {'session_id': session.pk, 'rating': rating, 'comment': comment},
        title='Calificar tutoría',
        details=[('Tutor', tutor.full_name), ('Materia', session.post.subject.name),
                 ('Calificación', f'{rating} de 5 estrellas'), ('Comentario', comment or 'Sin comentario')],
        consequences=['Solo puedes calificar una vez cada tutoría.',
                      'La reseña aparece en el perfil del tutor y cuenta para su promedio.'],
        confirm='Publicar reseña')


def plan_cancel_post(ctx: Ctx) -> dict:
    rows = (Post.objects.filter(author=ctx.account, status=Post.Status.OPEN, starts_at__gt=timezone.now())
            .select_related('subject'))
    cands = [_post_cand(p) for p in rows]
    cand, reply = choose(ctx, cands, none_text='No tienes publicaciones abiertas para retirar.',
                         question='¿Cuál publicación quieres retirar?')
    if reply:
        return reply
    post = Post.objects.select_related('subject').get(pk=_pk(cand.pick))
    return _proposal(
        ctx, 'cancel_post', {'post_id': post.pk}, title='Retirar mi publicación',
        details=[('Publicación', post.title), ('Materia', post.subject.name),
                 ('Cuándo', tx.when_text(post.starts_at))],
        consequences=['Deja de aparecer en la cartelera.',
                      'Los pagos en curso que aún no se aprueban no confirman ningún cupo.',
                      'Las tutorías ya agendadas también se cancelan.'],
        confirm='Retirar publicación')


# ---------- Publicar (oferta y solicitud) ----------

_CAPACITY = re.compile(r'\b(\d{1,2})\s*(?:cupos?|personas?|estudiantes?|alumnos?|cupo)\b')
_MODALITY = re.compile(r'\b(virtual(?:es)?|en linea|online|remot[oa]|presencial(?:es)?|en persona)\b')


def _extract_publish(ctx: Ctx) -> None:
    """Guarda en el borrador todo lo que la frase trae, aunque falte otra cosa. Nada se pregunta aquí.

    Así un dato dicho en un mensaje no se pierde porque el siguiente dato no llegó todavía.
    """
    if 'subject_id' not in ctx.slots:
        ids, _ = parsing.match_subjects(ctx.rest, list(Subject.objects.all()))
        if len(ids) == 1:
            ctx.slots['subject_id'] = ids[0]  # varias coincidencias se resuelven en el paso de materia
    if ctx.day:
        ctx.slots['day'] = ctx.day.isoformat()
    rng = tx.parse_range(ctx.folded)
    if rng:
        ctx.slots['start'] = rng[0].strftime('%H:%M')
        ctx.slots['duration'] = int((datetime.combine(date(2000, 1, 1), rng[1])
                                     - datetime.combine(date(2000, 1, 1), rng[0])).total_seconds() // 60)
    else:
        clock = tx.parse_clock(ctx.folded)
        if clock:
            ctx.slots['start'] = clock.strftime('%H:%M')
        duration = tx.parse_duration(ctx.folded)
        if duration:
            ctx.slots['duration'] = int(duration.total_seconds() // 60)
    if re.search(r'\b(gratis|gratuit[oa]|sin costo)\b', ctx.folded):
        ctx.slots['price'] = 0
        ctx.slots['free_requested'] = True
    else:
        parsed, _ = parsing.parse_price(ctx.folded)
        if parsed is not None:
            ctx.slots['price'] = parsed
            ctx.slots['free_requested'] = False
    m = _MODALITY.search(ctx.folded)
    if m:
        ctx.slots['modality'] = 'VIRTUAL' if m.group(1).startswith(('virtual', 'en linea', 'online', 'remot')) else 'IN_PERSON'
    c = _CAPACITY.search(ctx.folded)
    if c:
        ctx.slots['capacity'] = int(c.group(1))


def _publish_subject(ctx: Ctx) -> dict | None:
    if 'subject_id' in ctx.slots:
        return None
    subjects = list(Subject.objects.all())
    ids, _ = parsing.match_subjects(ctx.rest, subjects)
    if not ids:
        return _ask(ctx, '¿De qué materia es?' if ctx.intent == 'publish_offer' else '¿Con qué materia necesitas ayuda?')
    names = {s.id: s.name for s in subjects}
    return _options(ctx, '¿Cuál de estas materias?', [(names[i], f'choice:subject_id:{i}') for i in ids])


def _publish_day(ctx: Ctx) -> dict | None:
    if 'day' not in ctx.slots:
        return _ask(ctx, '¿Qué día es? Por ejemplo, "mañana" o "el viernes".')
    return None


def _publish_time(ctx: Ctx) -> dict | None:
    if 'start' not in ctx.slots:
        return _ask(ctx, '¿A qué hora empieza?')
    if 'duration' not in ctx.slots:
        return _ask(ctx, '¿Cuánto dura? Por ejemplo, "1 hora" o "2 horas".')
    return None


def _publish_price(ctx: Ctx) -> dict | None:
    if 'price' not in ctx.slots:
        return _ask(ctx, '¿Cuánto cobras por persona? Gratis ($0) o entre $2.000 y $500.000 COP.' if ctx.intent == 'publish_offer'
                    else '¿Cuánto pagarías por la tutoría en total? Gratis ($0) o entre $2.000 y $500.000 COP.')
    return None


def _publish_place(ctx: Ctx) -> dict | None:
    """Modalidad y lugar. Si es presencial y no hay lugar, la siguiente frase lo completa."""
    if 'modality' not in ctx.slots:
        return _options(ctx, '¿La tutoría es virtual o presencial?',
                        [('Virtual', 'choice:modality:VIRTUAL'), ('Presencial', 'choice:modality:IN_PERSON')])
    if ctx.slots['modality'] == 'VIRTUAL':
        ctx.slots['place'] = ''
        return None
    if ctx.slots.get('waiting') == 'place' and ctx.raw.strip():
        ctx.slots['place'] = ctx.raw.strip()[:MAX_PLACE]
        ctx.slots.pop('waiting', None)
    if not ctx.slots.get('place'):
        ctx.slots['waiting'] = 'place'
        return _ask(ctx, '¿En qué lugar? Escribe el edificio, salón o sitio.')
    return None


def plan_publish(ctx: Ctx) -> dict:
    is_offer = ctx.intent == 'publish_offer'
    if is_offer and not ctx.account.is_active_tutor:
        return _msg('Activa tu perfil de tutor para publicar clases. Mientras tanto puedes publicar una solicitud.', 'error')
    _extract_publish(ctx)
    for step in (_publish_subject, _publish_day, _publish_time, _publish_price, _publish_place):
        reply = step(ctx)
        if reply:
            return reply
    if is_offer:
        capacity = int(ctx.slots.get('capacity', 1))
        if not 1 <= capacity <= tservices.MAX_OFFER_CAPACITY:
            return _msg(f'El cupo va de 1 a {tservices.MAX_OFFER_CAPACITY} personas.', 'error')
    else:
        capacity = 1
    ctx.slots['capacity'] = capacity

    slots = ctx.slots
    day = date.fromisoformat(slots['day'])
    start = time.fromisoformat(slots['start'])
    tz = timezone.get_current_timezone()
    starts_at = datetime.combine(day, start, tz)
    ends_at = starts_at + timedelta(minutes=int(slots['duration']))
    if starts_at <= timezone.now():
        return _msg('Esa fecha y hora ya pasaron. Dime otra fecha.', 'error')
    subject = Subject.objects.get(pk=slots['subject_id'])
    modality, place, price = slots['modality'], slots.get('place', ''), int(slots['price'])
    title = (f'Clase de {subject.name}' if is_offer else f'Solicitud de {subject.name}')[:MAX_TITLE]
    details = [('Materia', subject.name), ('Cuándo', tx.when_text(starts_at)),
               ('Duración', f'{slots["duration"]} minutos'),
               ('Precio', _money(price) if is_offer else _money(price) + ' en total'),
               ('Modalidad', 'Virtual' if modality == 'VIRTUAL' else f'Presencial, {place}')]
    if is_offer:
        details.append(('Cupos', str(capacity)))
        if price > 0:
            consequences = ['La clase aparece en la cartelera y los estudiantes pueden tomar un cupo.',
                            'El cupo se paga en Wompi antes de quedar agendado.']
        else:
            consequences = ['La clase aparece en la cartelera y los estudiantes pueden tomar un cupo sin pago.',
                            'El cupo queda agendado al instante, sin pasar por Wompi.']
    else:
        consequences = ['La solicitud aparece en la cartelera. Los tutores pueden postularse y tú eliges uno.']
        if price == 0:
            consequences.append('Al elegir tutor, la tutoría se agenda sin pasar por Wompi.')
        else:
            consequences.append('Al elegir tutor, debe pagarse en Wompi para confirmar la tutoría.')
    return _proposal(
        ctx, 'publish_offer' if is_offer else 'publish_request',
        {'kind': 'offer' if is_offer else 'request', 'subject_id': subject.pk, 'title': title, 'modality': modality,
         'place': place, 'price': price, 'capacity': capacity, 'starts_at': starts_at.isoformat(),
         'ends_at': ends_at.isoformat()},
        title='Publicar clase con cupo' if is_offer else 'Publicar solicitud',
        details=details, amount=price or None, consequences=consequences,
        confirm='Publicar clase' if is_offer else 'Publicar solicitud')


# ---------- Mapa de intención → planificador ----------

PLANNERS = {
    'publish_offer': plan_publish,
    'publish_request': plan_publish,
    'book_offer': plan_book_offer,
    'pay': plan_pay,
    'cancel_session': plan_cancel_session,
    'confirm_session': plan_confirm_session,
    'give_up_seat': plan_give_up_seat,
    'withdraw_response': plan_withdraw_response,
    'choose_response': plan_choose_response,
    'answer_direct': plan_answer_direct,
    'join_waitlist': plan_join_waitlist,
    'leave_waitlist': plan_leave_waitlist,
    'favorite_add': plan_favorite_add,
    'favorite_remove': plan_favorite_remove,
    'send_message': plan_send_message,
    'reschedule': plan_reschedule,
    'reschedule_answer': plan_reschedule_answer,
    'reschedule_withdraw': plan_reschedule_withdraw,
    'review_session': plan_review_session,
    'cancel_post': plan_cancel_post,
    'list_sessions': plan_list_sessions,
}
assert set(PLANNERS) == PLANNABLE, 'PLANNERS y PLANNABLE deben decir lo mismo'


def run(ctx: Ctx) -> dict:
    """Planea la intención del contexto. Ver el módulo para las formas de respuesta."""
    planner = PLANNERS[ctx.intent]
    reply = planner(ctx)
    reply.setdefault('intent', ctx.intent)
    reply.setdefault('slots', ctx.slots)
    return reply


