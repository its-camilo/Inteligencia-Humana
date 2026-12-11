"""Línea de tiempo de tutorías para participantes (Mis tutorías → Historial).

Correr con: DB_ENGINE=sqlite python manage.py test tutoring.test_user_timeline
"""
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from config import testing
from tutoring import services
from tutoring.models import Post, TutoringSession


class UserTimelineTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.calc = testing.subject('Cálculo diferencial')
        self.tutor = testing.tutor('tlinea@unal.edu.co', [self.calc], name='Yony Tutor')
        self.learner = testing.account('alumna@unal.edu.co', 'Laura Alumna')
        self.session = testing.scheduled_session(self.tutor, self.learner, days=3, price=2000)
        self.post = Post.objects.get(pk=self.session.post_id)

    def fetch(self, who, session_id=None):
        session_id = session_id or self.session.pk
        self.client.force_authenticate(who)
        return self.client.get(f'/api/sessions/{session_id}/timeline/')

    def mine(self, who):
        self.client.force_authenticate(who)
        return self.client.get('/api/sessions/mine/')

    def test_participant_can_read_timeline(self):
        r = self.fetch(self.learner)
        self.assertEqual(r.status_code, 200)
        self.assertIn('events', r.data)
        self.assertIn('scheduled_label', r.data)
        self.assertTrue(any('Pagaste' in e['text'] for e in r.data['events']))

    def test_stranger_gets_404(self):
        stranger = testing.account('otro@unal.edu.co', 'Otro')
        self.assertEqual(self.fetch(stranger).status_code, 404)

    def test_events_are_chronological(self):
        events = self.fetch(self.learner).data['events']
        times = [e['at'] for e in events]
        self.assertEqual(times, sorted(times))

    def test_event_texts_avoid_double_terminal_period(self):
        events = self.fetch(self.learner).data['events']
        self.assertGreater(len(events), 0)
        for event in events:
            text = event['text']
            self.assertFalse(text.endswith('..'), text)
            self.assertNotIn('a. m..', text)
            self.assertNotIn('p. m..', text)

    def test_cancelled_by_shows_name_in_second_person(self):
        services.cancel_session(self.learner, self.session.pk)
        data = self.fetch(self.tutor).data
        cancel = next(e for e in data['events'] if e['kind'] == 'CANCELACION')
        self.assertIn('Laura', cancel['text'])
        mine = self.fetch(self.learner).data
        own = next(e for e in mine['events'] if e['kind'] == 'CANCELACION')
        self.assertIn('Cancelaste', own['text'])

    def test_cancelled_by_persisted_on_session(self):
        services.cancel_session(self.learner, self.session.pk)
        row = TutoringSession.objects.get(pk=self.session.pk)
        self.assertEqual(row.cancelled_by_id, self.learner.pk)

    def test_historial_in_mine_includes_timeline(self):
        services.cancel_session(self.learner, self.session.pk)
        rows = self.mine(self.learner).data
        past = next(x for x in rows if x['id'] == str(self.session.pk))
        self.assertIsNotNone(past.get('timeline'))
        self.assertGreater(len(past['timeline']['events']), 0)

    def test_scheduled_sessions_omit_timeline_in_mine(self):
        rows = self.mine(self.learner).data
        row = next(x for x in rows if x['id'] == str(self.session.pk))
        self.assertIsNone(row.get('timeline'))

    def test_my_responses_include_status_changed_at(self):
        self.client.force_authenticate(self.tutor)
        r = self.client.get('/api/responses/mine/')
        self.assertEqual(r.status_code, 200)
        if r.data:
            self.assertIn('status_changed_at', r.data[0])