"""La migración 0009 convierte franjas con fecha en franjas semanales sin perder el horario.

Corre con: DB_ENGINE=sqlite python manage.py test accounts.test_weekly_migration
"""
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

BOGOTA = ZoneInfo('America/Bogota')


class WeeklyMigrationTests(TransactionTestCase):
    migrate_from = [('accounts', '0008_alter_adminauditlog_action')]
    migrate_to = [('accounts', '0009_recurring_availability')]

    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_from)
        old_apps = executor.loader.project_state(self.migrate_from).apps
        Account = old_apps.get_model('accounts', 'Account')
        Profile = old_apps.get_model('accounts', 'TutorProfile')
        Slot = old_apps.get_model('accounts', 'AvailabilitySlot')
        acc = Account.objects.create(username='mig@unal.edu.co', email='mig@unal.edu.co', full_name='Migración')
        profile = Profile.objects.create(account_id=acc.pk, active=True)
        # Lunes 14 de diciembre de 2026, 2:00 a 4:00 p. m. (hora de Bogotá).
        monday = datetime(2026, 12, 14, 14, 0, tzinfo=BOGOTA)
        Slot.objects.create(tutor_profile_id=profile.pk, starts_at=monday, ends_at=monday.replace(hour=16))
        # Mismo lunes y hora en otra fecha: debe fusionarse con la primera.
        Slot.objects.create(tutor_profile_id=profile.pk, starts_at=monday.replace(day=21),
                            ends_at=monday.replace(day=21, hour=16))
        # Miércoles de 8 a 12, en otra semana.
        Slot.objects.create(tutor_profile_id=profile.pk, starts_at=datetime(2026, 12, 16, 8, 0, tzinfo=BOGOTA),
                            ends_at=datetime(2026, 12, 16, 12, 0, tzinfo=BOGOTA))
        self.profile_id = profile.pk
        MigrationExecutor(connection).migrate(self.migrate_to)

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_dated_slots_become_weekly_and_duplicates_merge(self):
        from accounts.models import AvailabilitySlot

        slots = sorted(
            (s.weekday, s.start_time, s.end_time)
            for s in AvailabilitySlot.objects.filter(tutor_profile_id=self.profile_id))
        self.assertEqual(slots, [(0, time(14, 0), time(16, 0)), (2, time(8, 0), time(12, 0))])
