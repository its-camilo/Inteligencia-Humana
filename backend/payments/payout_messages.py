"""Textos de los avisos y correos de las solicitudes de pago. Español, sin datos de contacto de nadie."""
from dataclasses import dataclass

from django.conf import settings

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
    text: str  # cuerpo del correo


def money(pesos: int) -> str:
    return f'${pesos:,} COP'.replace(',', '.')


def _footer() -> list[str]:
    link = f'{settings.APP_URL}{LINK}' if settings.APP_URL else ''
    lines = [f'Ver mis tutorías: {link}', ''] if link else ['']
    return lines + ['Este mensaje es automático, no respondas a este correo.',
                    'Inteligencia Humana · Universidad Nacional de Colombia']


def _details(payout: PayoutRequest) -> list[str]:
    post = payout.session.post
    return [f'Tutoría: {post.title}', f'Materia: {post.subject.name}',
            f'Cuándo: {when(post.starts_at, post.ends_at)}', f'Monto cobrado: {money(payout.amount)}']


def _email(greeting_name: str, title: str, lead: str, payout: PayoutRequest, extra: list[str] = ()) -> tuple[str, str]:
    subject = f'{title}: {payout.session.post.title}'
    lines = [f'Hola {greeting_name},', '', lead, '', *_details(payout), *extra, '', *_footer()]
    return subject, '\n'.join(lines)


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
        lead = 'El administrador marcó tu pago como enviado.'
        extra = [f'Fecha de envío: {payout.sent_on.isoformat()}', f'Referencia: {payout.transfer_reference}']
    else:
        raise ValueError(f'Sin aviso para el estado {status}')
    subject, text = _email(first, title, lead, payout, extra)
    return Message(TUTOR_KIND[status], title, body[:300], subject, text)


def opinion_request(payout: PayoutRequest, learner) -> Message:
    """Pide a un estudiante que pagó su opinión (reseña) de la tutoría."""
    first = (learner.full_name or 'estudiante').split()[0]
    title = 'Cuéntanos cómo fue tu tutoría'
    body = f'{payout.session.post.title} · tu opinión ayuda a liberar el pago del tutor'
    lead = ('Tu opinión y tu calificación al tutor son necesarias para que el pago de la tutoría avance a revisión.')
    subject, text = _email(first, title, lead, payout, ['Déjala desde Mis tutorías, en la tutoría realizada.'])
    return Message(K.OPINION_REQUESTED, title, body[:300], subject, text)
