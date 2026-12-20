"""Textos de los avisos y correos de las solicitudes de pago. Español, sin datos de contacto de nadie."""
from dataclasses import dataclass

from django.conf import settings

from notifications import email_render
from notifications.messages import when
from notifications.models import InAppNotification

from .models import PayoutRequest


P = PayoutRequest.Status
K = InAppNotification.Kind
LINK = '/mis-tutorias'
# Qué aviso dentro de la app corresponde a cada estado que ve el tutor.
TUTOR_KIND = {P.PENDING_OPINIONS: K.PAYOUT_RECEIVED, P.IN_REVIEW: K.PAYOUT_IN_REVIEW,
              P.APPROVED: K.PAYOUT_APPROVED, P.REJECTED: K.PAYOUT_REJECTED, P.SENT: K.PAYOUT_SENT}


@dataclass(frozen=True)
class Message:
    kind: str
    title: str  # aviso dentro de la app (máx. 120)
    body: str  # aviso dentro de la app (máx. 300)
    subject: str  # asunto del correo
    text: str  # cuerpo del correo (texto plano)
    html: str  # cuerpo del correo (HTML)


def money(pesos: int) -> str:
    return f'${pesos:,} COP'.replace(',', '.')


def _footer() -> list[str]:
    link = f'{settings.APP_URL}{LINK}' if settings.APP_URL else ''
    lines = [f'Ver mis tutorías: {link}', ''] if link else ['']
    return lines + ['Este mensaje es automático, no respondas a este correo.',
                    'Inteligencia Humana · Universidad Nacional de Colombia']


def _detail_rows(payout: PayoutRequest) -> list[tuple[str, str]]:
    post = payout.session.post
    return [('Tutoría', post.title), ('Materia', post.subject.name),
            ('Cuándo', when(post.starts_at, post.ends_at)), ('Monto cobrado', money(payout.amount)),
            ('Monto para el tutor (70 %)', money(payout.tutor_amount))]


def _details(payout: PayoutRequest) -> list[str]:
    return [f'{label}: {value}' for label, value in _detail_rows(payout)]


def _tone_for_status(status: str) -> str:
    if status == P.REJECTED:
        return 'payment_rejected'
    if status in (P.APPROVED, P.SENT):
        return 'payment_ok' if status == P.APPROVED else 'payment_sent'
    if status == P.PENDING_OPINIONS:
        return 'payment'
    return 'payment'


def _html(greeting_name: str, title: str, lead: str, payout: PayoutRequest, extra: list[str], tone: str) -> str:
    rows = [{'label': label, 'value': value} for label, value in _detail_rows(payout)]
    for line in extra:
        if ':' in line:
            label, _, value = line.partition(':')
            rows.append({'label': label.strip(), 'value': value.strip()})
        else:
            pass  # párrafos sueltos van en extra_paragraphs
    extra_paragraphs = [line for line in extra if ':' not in line or line.startswith('Déjala')]
    cta = f'{settings.APP_URL.rstrip("/")}{LINK}' if settings.APP_URL else ''
    return email_render.render_transactional(
        greeting=f'Hola {greeting_name},',
        headline_title=title,
        headline_lead=lead,
        tone=tone,
        rows=rows,
        extra_paragraphs=extra_paragraphs,
        preheader=f'{title} — {payout.session.post.title}',
        cta_url=cta,
    )


def _email(greeting_name: str, title: str, lead: str, payout: PayoutRequest, extra: list[str] = (),
           *, tone: str) -> tuple[str, str, str]:
    subject = f'{title}: {payout.session.post.title}'
    lines = [f'Hola {greeting_name},', '', lead, '', *_details(payout), *extra, '', *_footer()]
    text = '\n'.join(lines)
    html = _html(greeting_name, title, lead, payout, list(extra), tone)
    return subject, text, html


def for_tutor(payout: PayoutRequest, status: str, pending_opinions: int = 0) -> Message:
    """Aviso y correo del tutor para el estado nuevo `status`. `pending_opinions` sirve solo para PENDING_OPINIONS."""
    first = (payout.tutor.full_name or 'tutor').split()[0]
    post_title = payout.session.post.title
    if status == P.PENDING_OPINIONS:
        title, body = 'Recibimos tu solicitud de pago', f'{post_title} · faltan {pending_opinions} opinión(es)'
        lead = ('Recibimos tus evidencias. La solicitud pasa a revisión cuando todos los estudiantes que pagaron '
                f'dejen su opinión ({pending_opinions} pendiente(s) al enviarla).')
        extra: list[str] = []
    elif status == P.IN_REVIEW:
        title, body = 'Tu solicitud de pago está en revisión', f'{post_title} · el administrador la revisa'
        lead = 'Ya están tus evidencias y las opiniones de los estudiantes. El administrador la revisa a mano.'
        extra = []
    elif status == P.APPROVED:
        title, body = 'Tu pago fue aprobado', f'{post_title} · pendiente de envío'
        lead = 'El administrador aprobó tu pago. Lo envía de forma manual y te avisamos cuando salga.'
        extra = []
    elif status == P.REJECTED:
        title, body = 'Tu solicitud de pago fue rechazada', f'{post_title} · motivo: {payout.rejection_reason}'
        lead = 'El administrador no aprobó tu solicitud de pago.'
        extra = [f'Motivo: {payout.rejection_reason}']
    elif status == P.SENT:
        title, body = 'Tu pago fue enviado', f'{post_title} · referencia {payout.transfer_reference}'
        lead = ('Enviamos tu pago por Wompi.' if payout.wompi_payout_id
                else 'El administrador marcó tu pago como enviado.')
        extra = [f'Fecha de envío: {payout.sent_on.isoformat()}', f'Referencia: {payout.transfer_reference}']
    else:
        raise ValueError(f'Sin aviso para el estado {status}')
    subject, text, html = _email(first, title, lead, payout, extra, tone=_tone_for_status(status))
    return Message(TUTOR_KIND[status], title, body[:300], subject, text, html)


def opinion_request(payout: PayoutRequest, learner) -> Message:
    """Pide a un estudiante que pagó su opinión (reseña) de la tutoría."""
    first = (learner.full_name or 'estudiante').split()[0]
    title = 'Cuéntanos cómo fue tu tutoría'
    body = f'{payout.session.post.title} · tu opinión ayuda a liberar el pago del tutor'
    lead = ('Tu opinión y tu calificación al tutor son necesarias para que el pago de la tutoría avance a revisión.')
    extra = ['Déjala desde Mis tutorías, en la tutoría realizada.']
    subject, text, html = _email(first, title, lead, payout, extra, tone='opinion')
    return Message(K.OPINION_REQUESTED, title, body[:300], subject, text, html)