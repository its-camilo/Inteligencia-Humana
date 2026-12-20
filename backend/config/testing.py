"""Fábricas para las pruebas: cuentas, tutores aprobados, ofertas y tutorías programadas.

Crean los datos por los mismos servicios que usa la API, así las pruebas no se saltan reglas.
"""
import uuid
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts.availability import slot_for
from accounts.models import Account, AvailabilitySlot, TutorProfile
from catalog.models import Category, Subject
from payments.models import Payment
from tutoring import services
from tutoring.models import Post, TutoringSession


def subject(name='Cálculo diferencial', category='Académico') -> Subject:
    cat, _ = Category.objects.get_or_create(name=category)
    return Subject.objects.get_or_create(name=name, defaults={'category': cat})[0]


def account(email: str, name: str | None = None, **extra) -> Account:
    acc = Account(username=email, email=email, full_name=name or email.split('@')[0].title(), **extra)
    acc.set_unusable_password()
    acc.save()
    return acc


def tutor(email: str, subjects=None, approved=True, slots=(), name=None, bio='Explico con ejercicios cortos.') -> Account:
    """Tutor con perfil activo. `slots` son pares (inicio, fin) con fecha; se guardan como franja semanal."""
    acc = account(email, name)
    profile = TutorProfile.objects.create(
        account=acc, bio=bio, active=True,
        approval_status=TutorProfile.Approval.APPROVED if approved else TutorProfile.Approval.PENDING)
    profile.subjects.set(subjects or [subject()])
    AvailabilitySlot.objects.bulk_create(slot_for(profile, a, b) for a, b in slots)
    return Account.objects.get(pk=acc.pk)  # relee con el perfil


def in_days(days: float, hour: int = 10):
    base = timezone.localtime() + timedelta(days=days)
    return base.replace(hour=hour, minute=0, second=0, microsecond=0)


def offer(author: Account, subj=None, days=3, hour=10, hours=1, capacity=1, price=0, **extra) -> Post:
    """Oferta gratuita por defecto: así se agenda al instante. Con precio, el cupo se confirma solo al aprobarse el pago.

    Los precios de prueba no siempre cumplen el mínimo pagado: muchas pruebas miden cifras con precios de $8.000 o
    $12.000. Por eso solo se salta la revisión de rango de precio aquí. El mínimo se prueba en
    tutoring/test_limits_and_rejected_offers.py, por la API y por el servicio.
    """
    start = in_days(days, hour)
    data = {'type': Post.Type.OFFER, 'subject': subj or subject(), 'title': 'Clase de prueba', 'description': '',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': price, 'capacity': capacity,
            'starts_at': start, 'ends_at': start + timedelta(hours=hours), **extra}
    with mock.patch('tutoring.limits.validate_publish_price'):
        return services.create_post(author, data)


def scheduled_session(tutor_acc: Account, learner: Account, days=3, hour=10, price=10000, paid=True) -> TutoringSession:
    """Oferta de un cupo tomada por el aprendiz: queda una tutoría programada.

    Con precio, `paid=True` (lo normal tras el cobro) registra el pago aprobado del aprendiz; así la tutoría
    ya da chat y calendario. `paid=False` deja la tutoría sin pago, como la que quedó de antes
    de que el pago fuera obligatorio: esas no dan acceso a nada de eso (ver payments/guard.py).
    El flujo de cobro completo está en payments/test_reservations.py.
    """
    post = offer(tutor_acc, days=days, hour=hour, price=price)
    services.respond(learner, post.pk, '', charge=False)
    session = post.sessions.get()
    if paid and price > 0:
        Payment.objects.create(session=session, payer=learner, reference=f'TEST-{uuid.uuid4().hex[:12]}',
                               amount_in_cents=price * 100, status=Payment.Status.APPROVED,
                               refund_status=Payment.Refund.NONE, paid_at=timezone.now())
    return session


def move_to_past(session: TutoringSession, hours_ago_end: float = 1, duration_hours: float = 1) -> None:
    """Pone la tutoría en el pasado (los servicios solo agendan a futuro)."""
    end = timezone.now() - timedelta(hours=hours_ago_end)
    Post.objects.filter(pk=session.post_id).update(starts_at=end - timedelta(hours=duration_hours), ends_at=end)
