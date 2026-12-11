"""Flujo OAuth MCP (PKCE, registro, tokens)."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from rest_framework_simplejwt.tokens import UntypedToken

from accounts import services

from .models import OAuthClient
from .pkce import verify_pkce

User = get_user_model()


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)[:64]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


@override_settings(
    MCP_OAUTH_ISSUER='http://testserver',
    MCP_RESOURCE_URL='http://testserver/mcp',
    ALLOW_EMAIL_LOGIN=True,
)
class OAuthFlowTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='est@unal.edu.co',
            email='est@unal.edu.co',
            full_name='Estudiante Prueba',
            password='unused',
        )
        self.user.set_unusable_password()
        self.user.save()

    def test_metadata_endpoints(self):
        r = self.client.get('/.well-known/oauth-authorization-server')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data['issuer'], 'http://testserver')
        self.assertFalse(data['issuer'].endswith('/'))
        self.assertEqual(data['code_challenge_methods_supported'], ['S256'])
        self.assertIn('authorization_code', data['grant_types_supported'])

        pr = self.client.get('/.well-known/oauth-protected-resource/mcp')
        self.assertEqual(pr.status_code, 200)
        pr_data = pr.json()
        self.assertEqual(pr_data['resource'], 'http://testserver/mcp')
        self.assertEqual(pr_data['authorization_servers'], ['http://testserver'])

    def test_access_without_iss_accepted_when_mcp_issuer_configured(self):
        """MCP_OAUTH_ISSUER no debe forzar validación de `iss` en JWT de la web."""
        from django.conf import settings

        self.assertEqual(settings.MCP_OAUTH_ISSUER, 'http://testserver')
        self.assertNotIn('ISSUER', settings.SIMPLE_JWT)

        access = services.tokens_for(self.user)['access']
        payload = UntypedToken(access).payload
        self.assertIsNone(payload.get('iss'))

        authed = Client()
        authed.defaults['HTTP_AUTHORIZATION'] = f'Bearer {access}'
        me = authed.get('/api/accounts/me/')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()['id'], str(self.user.pk))

    @override_settings(
        SECURE_CROSS_ORIGIN_OPENER_POLICY='same-origin',
        DEBUG=False,
        GOOGLE_CLIENT_IDS=['936635710364-test.apps.googleusercontent.com'],
    )
    def test_oauth_html_pages_set_coop_for_gis_popup(self):
        reg = self.client.post(
            '/oauth/register',
            data=json.dumps({
                'client_name': 'GIS',
                'redirect_uris': ['http://127.0.0.1:8765/callback'],
            }),
            content_type='application/json',
        )
        self.assertEqual(reg.status_code, 201)
        client_id = reg.json()['client_id']
        _, challenge = _pkce_pair()
        auth_url = (
            f'/oauth/authorize?response_type=code&client_id={client_id}'
            '&redirect_uri=http://127.0.0.1:8765/callback&state=st-coop'
            f'&code_challenge={challenge}&code_challenge_method=S256'
        )
        login_page = self.client.get(auth_url)
        self.assertEqual(login_page.status_code, 200)
        self.assertEqual(login_page['Content-Type'].split(';')[0], 'text/html')
        self.assertEqual(login_page['Cross-Origin-Opener-Policy'], 'same-origin-allow-popups')

        meta = self.client.get('/.well-known/oauth-authorization-server')
        self.assertEqual(meta['Cross-Origin-Opener-Policy'], 'same-origin')

        self.client.force_login(self.user)
        session = self.client.session
        session['oauth'] = {
            'client_id': client_id,
            'redirect_uri': 'http://127.0.0.1:8765/callback',
            'response_type': 'code',
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'state': 'st-coop',
            'scope': 'mcp:read',
            'resource': 'http://testserver/mcp',
        }
        session.save()
        consent = self.client.get(auth_url)
        self.assertEqual(consent['Cross-Origin-Opener-Policy'], 'same-origin-allow-popups')

    def test_dynamic_registration_rejects_bad_redirect(self):
        r = self.client.post(
            '/oauth/register',
            data=json.dumps({'client_name': 'x', 'redirect_uris': ['https://evil.example/cb']}),
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 400)

    def test_register_and_pkce_flow(self):
        reg = self.client.post(
            '/oauth/register',
            data=json.dumps({
                'client_name': 'Inspector',
                'redirect_uris': ['http://127.0.0.1:8765/callback'],
            }),
            content_type='application/json',
        )
        self.assertEqual(reg.status_code, 201)
        client_id = reg.json()['client_id']

        verifier, challenge = _pkce_pair()
        state = 'st-test'
        redirect_uri = 'http://127.0.0.1:8765/callback'
        auth_url = (
            f'/oauth/authorize?response_type=code&client_id={client_id}'
            f'&redirect_uri={redirect_uri}&state={state}'
            f'&code_challenge={challenge}&code_challenge_method=S256'
        )
        self.client.force_login(self.user)
        session = self.client.session
        session['oauth'] = {
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'state': state,
            'scope': 'mcp:read',
            'resource': 'http://testserver/mcp',
        }
        session.save()
        consent = self.client.post('/oauth/consent/', {'action': 'approve'})
        loc = consent['Location']
        parsed = urlparse(loc)
        code = parse_qs(parsed.query)['code'][0]

        bad = self.client.post('/oauth/token', {
            'grant_type': 'authorization_code',
            'client_id': client_id,
            'code': code,
            'redirect_uri': redirect_uri,
            'code_verifier': 'short',
        })
        self.assertEqual(bad.status_code, 400)

        ok = self.client.post('/oauth/token', {
            'grant_type': 'authorization_code',
            'client_id': client_id,
            'code': code,
            'redirect_uri': redirect_uri,
            'code_verifier': verifier,
        })
        self.assertEqual(ok.status_code, 200)
        tokens = ok.json()
        self.assertIn('access_token', tokens)
        refresh = tokens['refresh_token']

        rot = self.client.post('/oauth/token', {
            'grant_type': 'refresh_token',
            'client_id': client_id,
            'refresh_token': refresh,
        })
        self.assertEqual(rot.status_code, 200)
        self.assertNotEqual(rot.json()['refresh_token'], refresh)

        reuse = self.client.post('/oauth/token', {
            'grant_type': 'refresh_token',
            'client_id': client_id,
            'refresh_token': refresh,
        })
        self.assertEqual(reuse.status_code, 400)

    def test_pkce_helper(self):
        v, c = _pkce_pair()
        self.assertTrue(verify_pkce(v, c, 'S256'))
        self.assertFalse(verify_pkce(v, c, 'plain'))