"""Datos sintéticos de prueba: cuentas `demo.*@unal.edu.co` con sus publicaciones.

Lo usan el comando `seed_demo` y el endpoint de administración. Las cuentas reales
nunca se borran: si una publicación real apunta a un tutor demo, se retira (queda
CANCELLED) antes de borrar el tutor, para que la cascada no la elimine.

Camilo (`clagosm@unal.edu.co`) es una cuenta real. Al activar los datos, `seed_demo` solo
la enriquece si existe. Al desactivarlos, se borran únicamente las publicaciones que el
seed le creó (identificadas por título); su cuenta, su perfil de tutor y su bandera de
administrador se conservan.
"""
from io import StringIO

from django.core.management import call_command
from django.db import transaction
from django.db.models import Q

from accounts.models import Account
from accounts.services import DEMO_EMAIL as PRUEBA_EMAIL
from config.cache import invalidate_public
from tutoring.demo_data import CAMILO_SEED_TITLES, PRUEBA_TITLES
from tutoring.models import Post, PostResponse, TutoringSession

DEMO_EMAIL_PREFIX = 'demo.'
CAMILO_EMAIL = 'clagosm@unal.edu.co'


def demo_accounts():
    return Account.objects.filter(email__startswith=DEMO_EMAIL_PREFIX)


def status() -> dict:
    accounts = demo_accounts().count()
    posts = Post.objects.filter(author__email__startswith=DEMO_EMAIL_PREFIX).count()
    return {'enabled': accounts > 0, 'demo_accounts': accounts, 'demo_posts': posts}


@transaction.atomic
def enable() -> None:
    """Borra y recrea los datos demo (idempotente): corre seed_demo."""
    call_command('seed_demo', stdout=StringIO())
    invalidate_public()


@transaction.atomic
def disable() -> None:
    """Borra las cuentas demo, sus publicaciones/respuestas y las publicaciones sembradas de Camilo.

    Las ofertas de la cuenta prueba@unal.edu.co también se quitan (la cuenta y su contraseña se quedan).
    Sin datos demo no borra nada más. Las cuentas reales y sus perfiles quedan intactos.
    """
    Post.objects.filter(author__email=CAMILO_EMAIL, title__in=CAMILO_SEED_TITLES).delete()
    _disable_prueba_offers()
    demo_ids = list(demo_accounts().values_list('pk', flat=True))
    if not demo_ids:
        invalidate_public()
        return
    linked_ids = list(
        Post.objects.exclude(author_id__in=demo_ids)
        .filter(Q(target_tutor_id__in=demo_ids) | Q(sessions__participants__account_id__in=demo_ids))
        .values_list('pk', flat=True).distinct()
    )
    if linked_ids:
        TutoringSession.objects.filter(post_id__in=linked_ids).update(status=TutoringSession.Status.CANCELLED)
        Post.objects.filter(pk__in=linked_ids).update(status=Post.Status.CANCELLED, target_tutor=None)
    demo_accounts().delete()
    invalidate_public()


def _disable_prueba_offers() -> None:
    """Quita las ofertas de prueba sin inscritos. Si alguien ya tomó una, se cancela (no se borra con ella)."""
    offers = Post.objects.filter(author__email=PRUEBA_EMAIL, title__in=PRUEBA_TITLES)
    taken = list(offers.filter(
        Q(responses__status__in=[PostResponse.Status.PENDING, PostResponse.Status.ACCEPTED])
        | Q(sessions__status__in=[TutoringSession.Status.SCHEDULED, TutoringSession.Status.COMPLETED])
        | Q(payments__isnull=False)).values_list('pk', flat=True).distinct())
    if taken:
        TutoringSession.objects.filter(post_id__in=taken).update(status=TutoringSession.Status.CANCELLED)
        Post.objects.filter(pk__in=taken).update(status=Post.Status.CANCELLED)
    offers.exclude(pk__in=taken).delete()
