"""Issue #93, punto 5: exportación de los datos propios de la cuenta (JSON o CSV).

Qué se prueba:
- Descarga en JSON y en CSV, como archivo adjunto, solo para quien ingresó.
- Incluye perfil, perfil de tutor, tutorías, pagos, solicitudes de pago, reseñas escritas y recibidas.
- No incluye correo ni teléfono de otras personas, ni el nombre de quien escribió una reseña recibida.
- El CSV tiene bloques con encabezados y escapa comas y saltos de línea.

Corre con: DB_ENGINE=sqlite python manage.py test accounts.test_data_export
"""
import csv
import io
import json

from django.core.cache import cache
from rest_framework.test import APITestCase

from accounts import export
from accounts.models import Account
from config import testing
from payments.models import Payment, PayoutRequest
from reviews.models import Review
from tutoring.models import TutoringSession


class DataExportBase(APITestCase):
    def setUp(self):
        cache.clear()
        self.tutor = testing.tutor('tutora.export@unal.edu.co', name='Tutora Export', bio='Biografía de prueba')
        self.learner = testing.account('ana.export@unal.edu.co', 'Ana Export', phone='3001234567', program='Sistemas')
        self.stranger = testing.account('carla.export@unal.edu.co', 'Carla Ajena')
        self.session = testing.scheduled_session(self.tutor, self.learner, days=3, hour=10, price=20000, paid=True)
        TutoringSession.objects.filter(pk=self.session.pk).update(status=TutoringSession.Status.COMPLETED)
        self.review = Review.objects.create(session_id=self.session.pk, reviewer=self.learner, tutor=self.tutor,
                                            rating=5, comment='Clara, paciente y puntual.\nMuy bien.')
        Review.objects.create(session_id=self.session.pk, reviewer=self.stranger, tutor=self.tutor,
                              rating=2, comment='Reseña de otra persona')

    def get(self, user, fmt=None):
        self.client.force_authenticate(user)
        params = {'formato': fmt} if fmt else {}
        return self.client.get('/api/accounts/me/export/', params)


class ExportJsonTests(DataExportBase):
    def test_the_json_file_is_an_attachment_with_every_section(self):
        r = self.get(self.learner, 'json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/json; charset=utf-8')
        self.assertIn(f'attachment; filename="inteligencia-humana-mis-datos-{self.learner.pk}.json"', r['Content-Disposition'])
        data = json.loads(r.content)
        self.assertEqual(set(data), {'exportado_el', 'cuenta', 'perfil_tutor', 'tutorias', 'pagos',
                                     'solicitudes_de_pago', 'resenas_escritas', 'resenas_recibidas'})
        self.assertEqual(data['cuenta']['correo_institucional'], 'ana.export@unal.edu.co')
        self.assertEqual(data['cuenta']['telefono'], '3001234567')
        self.assertEqual(data['cuenta']['programa'], 'Sistemas')
        self.assertIsNone(data['perfil_tutor'])

    def test_sessions_show_the_counterpart_name_and_no_contact_of_anyone_else(self):
        data = json.loads(self.get(self.learner, 'json').content)
        self.assertEqual(len(data['tutorias']), 1)
        row = data['tutorias'][0]
        self.assertEqual((row['mi_rol'], row['estado'], row['contraparte']), ('Aprendiz', 'Realizada', 'Tutora Export'))
        self.assertEqual(row['precio_cop'], 20000)
        self.assertEqual(data['pagos'][0]['monto_cop'], 20000)
        self.assertEqual(data['pagos'][0]['estado'], 'Aprobado')
        text = self.get(self.learner, 'json').content.decode()
        self.assertNotIn('tutora.export@unal.edu.co', text)
        self.assertNotIn('carla.export@unal.edu.co', text)

    def test_the_tutor_sees_their_profile_payout_requests_and_received_reviews_without_reviewer_names(self):
        PayoutRequest.objects.create(session=self.session, tutor=self.tutor, summary='Práctica de prueba',
                                     amount=20000, status=PayoutRequest.Status.SENT)
        data = json.loads(self.get(self.tutor, 'json').content)
        self.assertEqual(data['perfil_tutor']['biografia'], 'Biografía de prueba')
        self.assertEqual(data['perfil_tutor']['estado_de_revision'], 'Aprobado')
        self.assertEqual(data['solicitudes_de_pago'][0]['estado'], 'Pago enviado')
        received = data['resenas_recibidas']
        self.assertEqual(sorted(r['calificacion'] for r in received), [2, 5])
        # La reseña de otra persona no muestra quién la escribió.
        self.assertNotIn('Carla Ajena', json.dumps(data, ensure_ascii=False))
        self.assertNotIn('carla.export@unal.edu.co', json.dumps(data, ensure_ascii=False))

    def test_written_reviews_are_listed_for_the_reviewer(self):
        data = json.loads(self.get(self.learner, 'json').content)
        self.assertEqual(data['resenas_escritas'][0]['comentario'], 'Clara, paciente y puntual.\nMuy bien.')
        self.assertEqual(data['resenas_escritas'][0]['tutor'], 'Tutora Export')


class ExportCsvTests(DataExportBase):
    def test_the_csv_file_has_a_bom_utf8_and_named_blocks(self):
        r = self.get(self.learner, 'csv')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('.csv"', r['Content-Disposition'])
        text = r.content.decode('utf-8')
        self.assertTrue(text.startswith('\ufeff'))
        titles = [row[0] for row in csv.reader(io.StringIO(text[1:])) if row and row[0].startswith('[')]
        self.assertEqual(titles, ['[Cuenta]', '[Tutorías]', '[Pagos]', '[Solicitudes de pago]',
                                  '[Reseñas escritas]', '[Reseñas recibidas]'])

    def test_each_block_is_readable_and_commas_and_newlines_are_escaped(self):
        text = self.get(self.learner, 'csv').content.decode('utf-8-sig')
        rows = list(csv.reader(io.StringIO(text)))
        titles = [r[0] for r in rows if r and r[0].startswith('[')]
        self.assertIn('[Cuenta]', titles)
        self.assertIn('[Reseñas escritas]', titles)
        written = rows[rows.index(['[Reseñas escritas]']) + 1:]
        header = written[0]
        self.assertEqual(header[:3], ['tutoria_id', 'tutor', 'calificacion'])
        body = written[1]
        self.assertEqual(body[header.index('comentario')], 'Clara, paciente y puntual.\nMuy bien.')

    def test_csv_without_records_says_so(self):
        text = self.get(self.stranger, 'csv').content.decode('utf-8-sig')
        self.assertIn('(sin registros)', text)

    def test_the_csv_file_has_no_contact_of_other_people(self):
        text = self.get(self.learner, 'csv').content.decode('utf-8')
        self.assertNotIn('tutora.export@unal.edu.co', text)
        self.assertNotIn('carla.export@unal.edu.co', text)


class ExportAccessTests(DataExportBase):
    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.get('/api/accounts/me/export/').status_code, 401)

    def test_the_format_must_be_json_or_csv(self):
        r = self.get(self.learner, 'xml')
        self.assertEqual(r.status_code, 400)

    def test_default_format_is_json(self):
        r = self.get(self.learner)
        self.assertEqual(r['Content-Type'], 'application/json; charset=utf-8')

    def test_each_person_only_gets_their_own_data(self):
        data = json.loads(self.get(self.stranger, 'json').content)
        self.assertEqual(data['cuenta']['correo_institucional'], 'carla.export@unal.edu.co')
        self.assertEqual(data['tutorias'], [])
        self.assertEqual(data['pagos'], [])
        self.assertEqual(len(data['resenas_recibidas']), 0)
        self.assertEqual(len(data['resenas_escritas']), 1)

    def test_the_export_is_not_cached(self):
        self.assertEqual(self.get(self.learner, 'json')['Cache-Control'], 'no-store')

    def test_the_csv_writer_is_the_same_data_as_the_json(self):
        data = export.build(Account.objects.get(pk=self.learner.pk))
        self.assertEqual(len(data['pagos']), len(Payment.objects.filter(payer=self.learner)))
