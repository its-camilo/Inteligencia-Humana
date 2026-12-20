"""Ofertas gratuitas de la cuenta prueba@unal.edu.co que deja `seed_demo`.

Casos: horarios de hoy/mañana/pasado, la regla de los 30 minutos, creación, idempotencia (correr de nuevo
no duplica) y que una oferta con inscritos no se borra.
Corre con: DB_ENGINE=sqlite python manage.py test tutoring.test_demo_prueba
"""
from datetime import datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import Account
from config import testing
from tutoring import metrics, services, synthetic
from tutoring.management.commands._demo_prueba import TITLES, prueba_slots, seed_prueba
from tutoring.models import Post

BOGOTA = ZoneInfo('America/Bogota')
PRUEBA = 'prueba@unal.edu.co'


def bogota(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=BOGOTA)


class PruebaSlotTests(TestCase):
    def test_at_eight_pm_today_offer_is_at_nine_and_the_other_two_follow(self):
        slots = prueba_slots(bogota(2026, 12, 13, 20, 0))
        self.assertEqual([s for _, s, _ in slots], [bogota(2026, 12, 13, 21), bogota(2026, 12, 14, 19),
                                                     bogota(2026, 12, 15, 18)])
        self.assertTrue(all(e - s == timedelta(hours=1) for _, s, e in slots))

    def test_inside_the_thirty_minute_window_today_moves_to_tomorrow_at_nine(self):
        slots = prueba_slots(bogota(2026, 12, 13, 20, 45))
        self.assertEqual(slots[0][1], bogota(2026, 12, 14, 21))

    def test_after_nine_pm_the_first_offer_is_tomorrow_at_nine(self):
        slots = prueba_slots(bogota(2026, 12, 13, 21, 30))
        self.assertEqual(slots[0][1], bogota(2026, 12, 14, 21))
        self.assertTrue(all(s > bogota(2026, 12, 13, 21, 30) for _, s, _ in slots))


class PruebaOffersTests(TestCase):
    def setUp(self):
        cache.clear()
        testing.subject('Programación')
        testing.subject('Cálculo diferencial')

    def offers(self):
        return Post.objects.filter(author__email=PRUEBA, type=Post.Type.OFFER).order_by('starts_at')

    def test_seed_creates_three_free_open_future_offers_with_seats(self):
        seed_prueba()
        offers = list(self.offers())
        self.assertEqual(len(offers), 3)
        self.assertEqual({o.title for o in offers}, set(TITLES))
        for o in offers:
            self.assertEqual((o.price, o.capacity, o.status), (0, 3, Post.Status.OPEN))
            self.assertGreater(o.starts_at, timezone.now())
            self.assertEqual(o.subject.name, 'Programación')

    def test_the_demo_account_is_a_validated_tutor_and_not_an_admin(self):
        account = seed_prueba()
        account.refresh_from_db()
        self.assertTrue(account.is_active_tutor)
        self.assertTrue(account.is_local_demo)
        self.assertFalse(account.is_admin or account.is_local_admin)

    def test_running_again_does_not_duplicate(self):
        seed_prueba()
        before = sorted(self.offers().values_list('pk', flat=True))
        seed_prueba()
        self.assertEqual(sorted(self.offers().values_list('pk', flat=True)), before)
        self.assertEqual(Account.objects.filter(email=PRUEBA).count(), 1)

    def test_an_old_unclaimed_offer_with_another_time_is_replaced(self):
        account = seed_prueba()
        stale_start = timezone.now() + timedelta(days=10)
        Post.objects.create(author=account, type=Post.Type.OFFER, subject=testing.subject('Programación'),
                            title=TITLES[0], description='', modality=Post.Modality.VIRTUAL, place='', price=0,
                            capacity=3, starts_at=stale_start, ends_at=stale_start + timedelta(hours=1))
        seed_prueba()
        self.assertEqual(self.offers().count(), 3)
        self.assertFalse(self.offers().filter(starts_at=stale_start).exists())

    def test_an_offer_someone_already_took_is_left_alone(self):
        account = seed_prueba()
        taken = self.offers().first()
        learner = testing.account('aprendiz@unal.edu.co')
        services.respond(learner, taken.pk, '', charge=False)
        taken.refresh_from_db()
        Post.objects.filter(pk=taken.pk).update(starts_at=timezone.now() + timedelta(days=20),
                                                ends_at=timezone.now() + timedelta(days=20, hours=1))
        seed_prueba()
        self.assertTrue(Post.objects.filter(pk=taken.pk).exists())  # tiene inscrito: no se borra
        self.assertEqual(account.pk, taken.author_id)


class FullSeedTests(TestCase):
    """`seed_demo` completo carga el catálogo, así que esta clase no crea materias a mano."""

    def test_seed_command_creates_the_offers_and_running_it_twice_adds_nothing(self):
        call_command('seed_demo', stdout=StringIO())
        offers = Post.objects.filter(author__email=PRUEBA, type=Post.Type.OFFER)
        self.assertEqual(offers.count(), 3)
        call_command('seed_demo', stdout=StringIO())
        self.assertEqual(offers.count(), 3)
        self.assertEqual(Account.objects.filter(email=PRUEBA).count(), 1)



class DisableDemoDataTests(TestCase):
    """Apagar los datos demo quita las ofertas de prueba; la cuenta y su contraseña se quedan."""

    def setUp(self):
        cache.clear()
        testing.subject('Programación')
        testing.subject('Cálculo diferencial')

    def test_disabling_removes_unclaimed_offers_and_keeps_the_account_and_password(self):
        account = seed_prueba()
        account.set_password('clave-de-prueba-2')
        account.save()
        synthetic.disable()
        self.assertFalse(Post.objects.filter(author__email=PRUEBA).exists())
        account.refresh_from_db()
        self.assertTrue(account.check_password('clave-de-prueba-2'))
        self.assertTrue(account.is_local_demo)

    def test_an_offer_someone_took_is_cancelled_not_deleted(self):
        seed_prueba()
        taken = Post.objects.filter(author__email=PRUEBA).first()
        services.respond(testing.account('aprendiz@unal.edu.co'), taken.pk, '', charge=False)
        synthetic.disable()
        taken.refresh_from_db()
        self.assertEqual(taken.status, Post.Status.CANCELLED)
        self.assertEqual(Post.objects.filter(author__email=PRUEBA).count(), 1)

    def test_the_demo_account_stays_out_of_the_metrics_unless_requested(self):
        before = metrics.collect()['users']['total']
        seed_prueba()
        self.assertEqual(metrics.collect()['users']['total'], before)
        self.assertEqual(metrics.collect(include_demo=True)['users']['total'], before + 1)
