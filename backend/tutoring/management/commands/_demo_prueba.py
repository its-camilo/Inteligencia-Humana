"""Cuenta de prueba prueba@unal.edu.co para Camilo: tutora validada y tres ofertas gratuitas con cupo.

Las ofertas son de hora Bogotá: hoy 21:00, mañana 19:00 y pasado mañana 18:00, de una hora cada una.
Si la de hoy ya no admite inscripciones (faltan menos de 30 minutos para las 21:00, el margen de
`APPLY_DEADLINE`), pasa a mañana a las 21:00 para no nacer cerrada.

Correr de nuevo no duplica nada: se quitan las ofertas de prueba que no tienen inscritos y se crean
las que faltan. Las que ya tienen inscritos no se tocan.
"""
from datetime import timedelta

from django.utils import timezone

from accounts import services as account_services
from accounts.models import Account
from catalog.models import Subject
from tutoring.demo_data import PRUEBA_TITLES
from tutoring import services
from tutoring.limits import APPLY_DEADLINE_MINUTES
from tutoring.models import Post

PRUEBA_SUBJECT = 'Programación'
TITLES = list(PRUEBA_TITLES)
CAPACITY = 3


def prueba_slots(now) -> list[tuple[str, object, object]]:
    """(título, inicio, fin) de las tres ofertas, calculadas desde `now` en hora de Bogotá."""
    local = timezone.localtime(now)

    def at_local(days: int, hour: int):
        return (local + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)

    first = at_local(0, 21)
    if first - now < timedelta(minutes=APPLY_DEADLINE_MINUTES):
        first = at_local(1, 21)
    starts = [first, at_local(1, 19), at_local(2, 18)]
    return [(title, start, start + timedelta(hours=1)) for title, start in zip(TITLES, starts)]


def seed_prueba(now=None) -> Account:
    """Crea o actualiza la cuenta de prueba y deja sus tres ofertas gratuitas abiertas."""
    now = now or timezone.now()
    account, _ = account_services.ensure_demo_account()  # sin contraseña: la fija create_demo_account
    subject = Subject.objects.get(name=PRUEBA_SUBJECT)
    for title, start, end in prueba_slots(now):
        same = Post.objects.filter(author=account, title=title, type=Post.Type.OFFER)
        # Ofertas de corridas anteriores con otro horario: se quitan si nadie las tomó.
        stale = [p.pk for p in same.exclude(starts_at=start) if not services.has_enrollments(p)]
        Post.objects.filter(pk__in=stale).delete()
        if same.filter(starts_at=start).exists():
            continue
        services.create_post(account, {
            'type': Post.Type.OFFER, 'subject': subject, 'title': title,
            'description': 'Oferta gratuita de prueba. Úsala para probar la inscripción y los correos.',
            'modality': Post.Modality.VIRTUAL, 'place': '', 'price': 0, 'capacity': CAPACITY,
            'starts_at': start, 'ends_at': end,
        })
    return account
