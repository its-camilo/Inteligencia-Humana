"""Valida Bearer: JWT de la API (simplejwt) vía /api/accounts/me/."""
from __future__ import annotations

import time

import httpx

from mcp.server.auth.provider import AccessToken, TokenVerifier

from .config import IH_API_BASE_URL, MCP_RESOURCE_URL


class InteligenciaHumanaTokenVerifier(TokenVerifier):
    """Acepta cualquier access JWT vigente emitido por la plataforma (Google, email u OAuth MCP)."""

    def __init__(self, api_base: str = IH_API_BASE_URL, resource_url: str = '') -> None:
        self.api_base = api_base.rstrip('/')
        self.resource_url = (resource_url or MCP_RESOURCE_URL or '').rstrip('/')

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token or not token.strip():
            return None
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f'{self.api_base}/api/accounts/me/',
                    headers={'Authorization': f'Bearer {token.strip()}'},
                )
        except httpx.RequestError:
            return None
        if response.status_code != 200:
            return None
        try:
            profile = response.json()
        except ValueError:
            return None
        subject = str(profile.get('id') or profile.get('email') or '')
        resource = self.resource_url or None
        return AccessToken(
            token=token.strip(),
            client_id='ih-api',
            scopes=['mcp:read'],
            expires_at=None,
            resource=resource,
            subject=subject or None,
        )