"""Formato de error {code, detail} para lo que no existe (issue #17: distinguir "no existe" de "falló").

Corre con: python manage.py test config.test_errors
"""
from rest_framework.test import APITestCase


class NotFoundFormatTests(APITestCase):
    def test_missing_post_and_account_answer_not_found_in_spanish(self):
        for url in ('/api/posts/999999/', '/api/accounts/999999/'):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 404, url)
            self.assertEqual(res.json(), {'code': 'NOT_FOUND', 'detail': 'Lo que buscas ya no existe.'}, url)
