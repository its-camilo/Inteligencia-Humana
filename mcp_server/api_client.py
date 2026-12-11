"""Cliente HTTP hacia la API DRF; reenvía JWT y renueva el access si hay refresh."""
from __future__ import annotations

import re
from typing import Any

import httpx

from mcp.server.fastmcp.exceptions import ToolError

from .config import IH_API_BASE_URL

_BEARER_RE = re.compile(r'^\s*Bearer\s+(.+)\s*$', re.IGNORECASE)


class ApiClient:
    def __init__(
        self,
        *,
        authorization: str | None = None,
        refresh_token: str | None = None,
        base_url: str = IH_API_BASE_URL,
    ) -> None:
        self.base_url = base_url.rstrip('/')
        self._authorization = authorization.strip() if authorization else None
        self._refresh_token = refresh_token.strip() if refresh_token else None

    @classmethod
    def from_headers(cls, headers: dict[str, str], *, base_url: str = IH_API_BASE_URL) -> ApiClient:
        """Construye el cliente desde los headers HTTP del request MCP (case-insensitive)."""
        lowered = {k.lower(): v for k, v in headers.items()}
        return cls(
            authorization=lowered.get('authorization'),
            refresh_token=lowered.get('x-refresh-token'),
            base_url=base_url,
        )

    def _access_token(self) -> str | None:
        if not self._authorization:
            return None
        match = _BEARER_RE.match(self._authorization)
        return match.group(1) if match else None

    def require_auth(self) -> None:
        if not self._access_token():
            raise ToolError(
                'No autorizado: envía el header Authorization: Bearer <access JWT> '
                '(y opcionalmente X-Refresh-Token para renovación automática).'
            )

    async def _refresh_access(self, client: httpx.AsyncClient) -> bool:
        if not self._refresh_token:
            return False
        r = await client.post(
            f'{self.base_url}/api/auth/token/refresh/',
            json={'refresh': self._refresh_token},
            headers={'Accept': 'application/json'},
        )
        if r.status_code != 200:
            return False
        data = r.json()
        access = data.get('access')
        if not isinstance(access, str) or not access:
            return False
        self._authorization = f'Bearer {access}'
        return True

    def _request_headers(self) -> dict[str, str]:
        headers = {'Accept': 'application/json'}
        if self._authorization:
            headers['Authorization'] = self._authorization
        return headers

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        auth_required: bool = False,
    ) -> Any:
        if auth_required:
            self.require_auth()
        url = f'{self.base_url}{path}'
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await self._send(client, method, url, params=params, json_body=json_body)
            if response.status_code == 401 and await self._refresh_access(client):
                response = await self._send(client, method, url, params=params, json_body=json_body)
            if response.status_code == 401:
                raise ToolError('No autorizado (401): token inválido o expirado.')
            if response.status_code == 403:
                raise ToolError('Prohibido (403): no tienes permiso para este recurso.')
            if response.status_code == 404:
                raise ToolError('No encontrado (404).')
            if response.status_code >= 400:
                raise ToolError(f'Error de la API ({response.status_code}).')
            if not response.content:
                return None
            return response.json()

    async def _send(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None,
        json_body: dict[str, Any] | None,
    ) -> httpx.Response:
        try:
            return await client.request(
                method,
                url,
                params=params,
                json=json_body,
                headers=self._request_headers(),
            )
        except httpx.RequestError as exc:
            # Nunca incluir headers ni tokens en el mensaje.
            safe = str(exc)
            for key in ('Authorization', 'authorization', 'refresh'):
                if key in safe:
                    safe = 'fallo de red hacia la API'
                    break
            raise ToolError(f'No se pudo contactar la API: {safe}') from exc

    async def get(self, path: str, *, params: dict[str, Any] | None = None, auth_required: bool = False) -> Any:
        return await self.request('GET', path, params=params, auth_required=auth_required)

    async def post_json(
        self,
        path: str,
        body: dict[str, Any],
        *,
        auth_required: bool = False,
    ) -> Any:
        return await self.request('POST', path, json_body=body, auth_required=auth_required)