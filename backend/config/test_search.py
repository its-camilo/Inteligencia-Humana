"""Buscadores tolerantes: cartelera (/api/posts/) y tutores (/api/tutors/).

Sin mayúsculas, sin tildes y con espacios sobrantes da lo mismo; las palabras pueden venir en
cualquier orden. Corre con: python manage.py test config
"""
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Account, AvailabilitySlot, TutorProfile
from catalog.models import Category, Subject
from tutoring.models import Post

from .search import fold_text, query_words


def make_post(author, subject, title, description='', **extra):
    start = timezone.now() + timedelta(days=3)
    return Post.objects.create(author=author, type=Post.Type.REQUEST, subject=subject, title=title,
                               description=description, modality=Post.Modality.VIRTUAL, price=20000,
                               starts_at=start, ends_at=start + timedelta(hours=1), **extra)


class FoldTextTests(APITestCase):
    def test_python_normalization(self):
        self.assertEqual(fold_text('  Cálculo   DIFERENCIAL '), 'calculo diferencial')
        self.assertEqual(fold_text('Mañana pingüino'), 'manana pinguino')
        self.assertEqual(fold_text('e\u0301n'), 'en')  # forma descompuesta (NFD)
        self.assertEqual(query_words(''), [])
        self.assertEqual(query_words(None), [])


class PostSearchTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.category = Category.objects.create(name='Académico')
        self.calculo = Subject.objects.create(category=self.category, name='Cálculo diferencial')
        self.algebra = Subject.objects.create(category=self.category, name='Álgebra lineal')
        self.ana = Account.objects.create(username='ana@unal.edu.co', email='ana@unal.edu.co',
                                          full_name='Ana Pérez')
        self.limites = make_post(self.ana, self.calculo, 'Límites y derivadas',
                                 'Repaso antes del parcial de la semana 4')
        self.matrices = make_post(self.ana, self.algebra, 'Matrices inversas', 'Ejercicios del taller')

    def ids(self, text):
        r = self.client.get('/api/posts/', {'text': text})
        self.assertEqual(r.status_code, 200)
        return sorted(p['id'] for p in r.data)

    def test_accent_case_and_spaces_find_the_same_post(self):
        expected = [str(self.limites.pk)]
        for variant in ['calculo diferencial', 'calculo', 'CALCULO', '  cálculo  ', 'Cálculo', 'CÁLCULO   diferencial']:
            with self.subTest(variant=variant):
                self.assertEqual(self.ids(variant), expected)

    def test_words_in_any_order(self):
        self.assertEqual(self.ids('calculo diferencial'), self.ids('diferencial calculo'))
        self.assertEqual(self.ids('diferencial calculo'), [str(self.limites.pk)])

    def test_every_word_must_match(self):
        self.assertEqual(self.ids('calculo matrices'), [])
        self.assertEqual(self.ids('limites parcial'), [str(self.limites.pk)])  # título y descripción

    def test_matches_title_description_subject_category_and_author(self):
        self.assertEqual(self.ids('parcial'), [str(self.limites.pk)])        # descripción
        self.assertEqual(self.ids('academico'), sorted([str(self.limites.pk), str(self.matrices.pk)]))
        self.assertEqual(self.ids('algebra'), [str(self.matrices.pk)])       # materia
        self.assertEqual(self.ids('PEREZ'), sorted([str(self.limites.pk), str(self.matrices.pk)]))  # autora

    def test_enie_and_dieresis_are_ignored(self):
        make_post(self.ana, self.calculo, 'Mañana de estudio', 'Pingüino de ejemplo')
        self.assertEqual(len(self.ids('MANANA')), 1)
        self.assertEqual(len(self.ids('pinguino')), 1)
        self.assertEqual(len(self.ids('estudio manana')), 1)

    def test_empty_text_returns_everything_open(self):
        self.assertEqual(len(self.ids('')), 2)
        self.assertEqual(len(self.ids('   ')), 2)

    def test_like_wildcards_are_literal(self):
        self.assertEqual(self.ids('%'), [])
        self.assertEqual(self.ids('_'), [])


class TutorSearchTests(APITestCase):
    def setUp(self):
        cache.clear()
        category = Category.objects.create(name='Académico')
        self.programacion = Subject.objects.create(category=category, name='Programación')
        self.calculo = Subject.objects.create(category=category, name='Cálculo diferencial')
        self.valeria = self.tutor('vrojas', 'Valeria Rojas Peña', 'Explico Programación con ejercicios.',
                                  [self.programacion])
        self.julian = self.tutor('jcastano', 'Julián Castaño', 'Monitor de Cálculo.', [self.calculo])

    def tutor(self, user, name, bio, subjects):
        email = f'{user}@unal.edu.co'
        account = Account.objects.create(username=email, email=email, full_name=name)
        profile = TutorProfile.objects.create(approval_status='APPROVED', account=account, bio=bio, active=True)
        profile.subjects.set(subjects)
        AvailabilitySlot.objects.create(tutor_profile=profile, starts_at=timezone.now() + timedelta(days=1),
                                        ends_at=timezone.now() + timedelta(days=1, hours=2))
        return account

    def ids(self, **params):
        r = self.client.get('/api/tutors/', params)
        self.assertEqual(r.status_code, 200)
        return [t['id'] for t in r.data]

    def test_programacion_without_accent_finds_the_teacher(self):
        self.assertEqual(self.ids(text='programacion'), [str(self.valeria.pk)])
        self.assertEqual(self.ids(text='PROGRAMACIÓN'), [str(self.valeria.pk)])
        self.assertEqual(self.ids(text='  programacion  '), [str(self.valeria.pk)])

    def test_name_and_bio_are_searched_too(self):
        self.assertEqual(self.ids(text='rojas pena'), [str(self.valeria.pk)])
        self.assertEqual(self.ids(text='EJERCICIOS'), [str(self.valeria.pk)])
        self.assertEqual(self.ids(text='julian calculo'), [str(self.julian.pk)])

    def test_words_must_all_match(self):
        self.assertEqual(self.ids(text='programacion calculo'), [])
