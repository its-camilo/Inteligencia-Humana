"""Disponibilidad semanal: franjas por día de la semana o de todos los días, en hora de Bogotá.

Corre con: DB_ENGINE=sqlite python manage.py test accounts.test_weekly_availability
"""
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts.availability import covers_any, slot_covers, slot_on_day
from accounts.models import AvailabilitySlot, TutorProfile
from catalog.models import Category, Subject
from config import testing

BOGOTA = ZoneInfo('America/Bogota')
MONDAY = datetime(2026, 12, 14, tzinfo=BOGOTA)  # lunes


def at(day, hour, minute=0):
    return datetime.combine(day.date(), time(hour, minute), BOGOTA)


class SlotRuleTests(APITestCase):
    def setUp(self):
        self.profile = TutorProfile.objects.create(account=testing.account('rule@unal.edu.co'), active=True)

    def slot(self, weekday, start, end):
        return AvailabilitySlot(tutor_profile=self.profile, weekday=weekday,
                                start_time=time(*start), end_time=time(*end))

    def test_weekday_slot_covers_only_its_day_and_hours(self):
        s = self.slot(0, (14, 0), (16, 0))
        self.assertTrue(slot_covers(s, at(MONDAY, 14), at(MONDAY, 15, 30)))
        self.assertFalse(slot_covers(s, at(MONDAY, 13, 30), at(MONDAY, 14, 30)))  # empieza antes
        self.assertFalse(slot_covers(s, at(MONDAY, 15), at(MONDAY, 16, 30)))      # termina después
        self.assertFalse(slot_covers(s, at(MONDAY, 14), at(MONDAY.replace(day=15), 14)))  # otro día

    def test_all_days_slot_covers_any_day(self):
        s = self.slot(None, (8, 0), (12, 0))
        self.assertTrue(slot_on_day(s, MONDAY.date()))
        self.assertTrue(slot_covers(s, at(MONDAY, 9), at(MONDAY, 10)))
        self.assertTrue(slot_covers(s, at(MONDAY.replace(day=20), 9), at(MONDAY.replace(day=20), 10)))

    def test_session_crossing_midnight_is_never_covered(self):
        s = self.slot(None, (22, 0), (23, 59))
        self.assertFalse(slot_covers(s, at(MONDAY, 23), at(MONDAY.replace(day=15), 0, 30)))

    def test_covers_any_checks_every_slot(self):
        slots = [self.slot(1, (9, 0), (10, 0)), self.slot(0, (14, 0), (16, 0))]
        self.assertTrue(covers_any(slots, at(MONDAY, 14), at(MONDAY, 15)))
        self.assertFalse(covers_any(slots, at(MONDAY, 9), at(MONDAY, 9, 30)))


class WeeklyProfileApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.category = Category.objects.create(name='Académico')
        self.subject = Subject.objects.create(category=self.category, name='Cálculo diferencial')
        self.tutor = testing.account('weekly@unal.edu.co', 'Tutora Semanal')
        self.client.force_authenticate(self.tutor)

    def save_profile(self, availability):
        return self.client.put('/api/accounts/me/tutor-profile/', {
            'bio': 'Explico con ejercicios cortos.', 'active': True,
            'subject_ids': [str(self.subject.pk)], 'availability': availability,
        }, format='json')

    def test_saves_weekday_and_all_days_slots(self):
        r = self.save_profile([
            {'weekday': 0, 'start_time': '14:00', 'end_time': '16:00'},
            {'weekday': None, 'start_time': '08:00', 'end_time': '12:00'},
        ])
        self.assertEqual(r.status_code, 200, r.content)
        slots = r.data['tutor_profile']['availability']
        self.assertEqual([(x['weekday'], x['start_time'], x['end_time']) for x in slots],
                         [(None, '08:00', '12:00'), (0, '14:00', '16:00')])

    def test_rejects_a_slot_that_does_not_end_after_it_starts(self):
        r = self.save_profile([{'weekday': 2, 'start_time': '16:00', 'end_time': '14:00'}])
        self.assertEqual(r.status_code, 400)

    def test_public_search_filters_by_weekday_and_all_days(self):
        self.save_profile([{'weekday': 0, 'start_time': '14:00', 'end_time': '16:00'}])
        TutorProfile.objects.filter(account=self.tutor).update(approval_status=TutorProfile.Approval.APPROVED)
        todos = testing.tutor('todos@unal.edu.co', subjects=[self.subject], slots=[], name='Tutor Todos')
        AvailabilitySlot.objects.create(tutor_profile=todos.tutor_profile, weekday=None,
                                        start_time=time(8), end_time=time(12))

        def names(day):
            return {t['full_name'] for t in self.client.get(f'/api/tutors/?weekday={day}').data}

        self.assertIn('Tutora Semanal', names(0))        # tiene franja el lunes
        self.assertNotIn('Tutora Semanal', names(1))     # el martes no
        self.assertIn('Tutor Todos', names(1))           # la de todos los días aparece cualquier día
        self.assertIn('Tutor Todos', names(0))

    def test_weekday_filter_must_be_a_valid_day(self):
        self.assertEqual(self.client.get('/api/tutors/?weekday=9').status_code, 400)
        self.assertEqual(self.client.get('/api/tutors/?weekday=abc').status_code, 400)
