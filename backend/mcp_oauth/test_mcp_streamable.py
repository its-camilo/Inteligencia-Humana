"""OAuth + MCP Streamable HTTP (cliente Python real → tools/list)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import LiveServerTestCase, override_settings

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

User = get_user_model()
MCP_PORT = 8766


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)[:64]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


@override_settings(
    ALLOW_EMAIL_LOGIN=True,
    MCP_OAUTH_ISSUER='http://127.0.0.1:9000',
    MCP_RESOURCE_URL='http://127.0.0.1:9000/mcp',
)
class OAuthMcpStreamableTests(LiveServerTestCase):
    """Flujo OAuth (registro → consent → token) y tools/list con el SDK MCP."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ['IH_API_BASE_URL'] = cls.live_server_url
        os.environ['MCP_OAUTH_ISSUER'] = 'http://127.0.0.1:9000'
        os.environ['MCP_RESOURCE_URL'] = f'http://127.0.0.1:{MCP_PORT}/mcp'
        from mcp_server.server import create_server
        import uvicorn

        app = create_server().streamable_http_app()
        cls._uvicorn = uvicorn.Server(
            uvicorn.Config(app, host='127.0.0.1', port=MCP_PORT, log_level='error'),
        )

        def _serve() -> None:
            asyncio.run(cls._uvicorn.serve())

        cls._mcp_thread = threading.Thread(target=_serve, daemon=True)
        cls._mcp_thread.start()
        time.sleep(0.6)
        cls.mcp_url = f'http://127.0.0.1:{MCP_PORT}/mcp'

    @classmethod
    def tearDownClass(cls):
        cls._uvicorn.should_exit = True
        time.sleep(0.3)
        super().tearDownClass()

    def setUp(self):
        self.user = User.objects.create_user(
            username='mcp-e2e@unal.edu.co',
            email='mcp-e2e@unal.edu.co',
            full_name='MCP E2E',
            password='x',
        )
        self.user.set_unusable_password()
        self.user.save()

    def _oauth_access_token(self) -> str:
        reg = self.client.post(
            '/oauth/register',
            data=json.dumps({
                'client_name': 'E2E',
                'redirect_uris': ['http://127.0.0.1:8765/callback'],
            }),
            content_type='application/json',
        )
        self.assertEqual(reg.status_code, 201)
        client_id = reg.json()['client_id']
        verifier, challenge = _pkce()
        state = 'e2e'
        redirect_uri = 'http://127.0.0.1:8765/callback'
        self.client.get(
            f'/oauth/authorize?response_type=code&client_id={client_id}&redirect_uri={redirect_uri}'
            f'&state={state}&code_challenge={challenge}&code_challenge_method=S256'
        )
        session = self.client.session
        session['oauth'] = {
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'response_type': 'code',
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'state': state,
            'scope': 'mcp:read',
            'resource': f'http://127.0.0.1:{MCP_PORT}/mcp',
        }
        session.save()
        self.client.force_login(self.user)
        consent = self.client.post('/oauth/consent/', {'action': 'approve'})
        self.assertEqual(consent.status_code, 302)
        code = parse_qs(urlparse(consent['Location']).query)['code'][0]
        token = self.client.post('/oauth/token', {
            'grant_type': 'authorization_code',
            'client_id': client_id,
            'code': code,
            'redirect_uri': redirect_uri,
            'code_verifier': verifier,
        })
        self.assertEqual(token.status_code, 200, token.content)
        me = self.client.get('/api/accounts/me/', HTTP_AUTHORIZATION=f"Bearer {token.json()['access_token']}")
        self.assertEqual(me.status_code, 200)
        return token.json()['access_token']

    def test_www_authenticate_and_metadata(self):
        meta = self.client.get('/.well-known/oauth-protected-resource/mcp')
        self.assertEqual(meta.status_code, 200)
        self.assertIn('authorization_servers', meta.json())
        asm = self.client.get('/.well-known/openid-configuration')
        self.assertEqual(asm.status_code, 200)
        self.assertIn('registration_endpoint', asm.json())

    def test_authorize_requires_login_html(self):
        reg = self.client.post(
            '/oauth/register',
            data=json.dumps({'client_name': 'T', 'redirect_uris': ['http://127.0.0.1:1/c']}),
            content_type='application/json',
        )
        cid = reg.json()['client_id']
        v, c = _pkce()
        r = self.client.get(
            f'/oauth/authorize?response_type=code&client_id={cid}&redirect_uri=http://127.0.0.1:1/c'
            f'&state=s&code_challenge={c}&code_challenge_method=S256'
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Conectar asistente', r.content)

    def test_mcp_tools_list_with_oauth_jwt(self):
        import httpx
        from mcp.client.session import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        access = self._oauth_access_token()

        async def run_list():
            headers = {'Authorization': f'Bearer {access}'}
            async with httpx.AsyncClient(headers=headers, timeout=30.0) as http:
                async with streamable_http_client(self.mcp_url, http_client=http) as parts:
                    read, write = parts[0], parts[1]
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        return await session.list_tools()

        tools = asyncio.run(run_list())
        names = {t.name for t in tools.tools}
        self.assertIn('quien_soy', names)
        self.assertIn('listar_materias', names)