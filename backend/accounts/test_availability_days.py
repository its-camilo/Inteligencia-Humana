"""Punto 2: franjas por días marcados. Guardar crea una franja por cada día y, al menos, un día es obligatorio.

Correr con: DB_ENGINE=sqlite python manage.py test accounts.test_availability_days
"""
from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts.models import AvailabilitySlot
from config import testing
from catalog.models import Category, Subject


class CheckboxDaysTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.subject = Subject.objects.create(category=Category.objects.create(name='Académico'), name='Física')
        self.tutor = testing.account('dias@unal.edu.co', 'Tutor Días')
        self.client.force_authenticate(self.tutor)

    def save(self, availability):
        return self.client.put('/api/accounts/me/tutor-profile/', {
            'bio': 'Explico con ejemplos.', 'active': True,
            'subject_ids': [str(self.subject.pk)], 'availability': availability,
        }, format='json')

    def stored(self):
        rows = [(x.weekday, x.start_time.strftime('%H:%M'), x.end_time.strftime('%H:%M'))
                for x in AvailabilitySlot.objects.filter(tutor_profile__account=self.tutor)]
        return sorted(rows, key=lambda row: (row[0] is not None, row[0] or 0, row[1]))

    def test_each_checked_day_creates_its_own_slot(self):
        r = self.save([{'weekdays': [0, 2, 4], 'start_time': '14:00', 'end_time': '16:00'}])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.stored(), [(0, '14:00', '16:00'), (2, '14:00', '16:00'), (4, '14:00', '16:00')])

    def test_repeated_days_are_saved_once(self):
        self.save([{'weekdays': [1, 1, 3], 'start_time': '08:00', 'end_time': '09:00'}])
        self.assertEqual(self.stored(), [(1, '08:00', '09:00'), (3, '08:00', '09:00')])

    def test_at_least_one_day_is_required(self):
        r = self.save([{'weekdays': [], 'start_time': '14:00', 'end_time': '16:00'}])
        self.assertEqual(r.status_code, 400)
        self.assertIn('al menos un día', r.data['detail'])
        self.assertEqual(self.stored(), [])

    def test_day_must_be_monday_to_sunday(self):
        r = self.save([{'weekdays': [7], 'start_time': '14:00', 'end_time': '16:00'}])
        self.assertEqual(r.status_code, 400)

    def test_hours_still_must_make_sense_with_checkboxes(self):
        r = self.save([{'weekdays': [2], 'start_time': '16:00', 'end_time': '14:00'}])
        self.assertEqual(r.status_code, 400)

    def test_saving_again_replaces_the_previous_days(self):
        self.save([{'weekdays': [0, 1], 'start_time': '14:00', 'end_time': '16:00'}])
        self.save([{'weekdays': [5], 'start_time': '10:00', 'end_time': '11:00'}])
        self.assertEqual(self.stored(), [(5, '10:00', '11:00')])

    def test_old_single_day_and_all_days_format_still_works(self):
        r = self.save([{'weekday': None, 'start_time': '08:00', 'end_time': '12:00'},
                       {'weekday': 6, 'start_time': '09:00', 'end_time': '10:00'}])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.stored(), [(None, '08:00', '12:00'), (6, '09:00', '10:00')])
