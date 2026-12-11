"""URLs públicas del recurso MCP y del emisor OAuth."""
from __future__ import annotations

from django.conf import settings


def issuer_url() -> str:
    explicit = getattr(settings, 'MCP_OAUTH_ISSUER', '') or ''
    if explicit:
        return explicit.rstrip('/')
    domain = (getattr(settings, 'API_DOMAIN', '') or '').strip()
    if domain:
        return f'https://{domain}'
    return 'http://127.0.0.1:8000'


def resource_url() -> str:
    explicit = getattr(settings, 'MCP_RESOURCE_URL', '') or ''
    if explicit:
        return explicit.rstrip('/')
    return f'{issuer_url()}/mcp'


SCOPE_READ = 'mcp:read'
CODE_TTL_SECONDS = 10 * 60
REFRESH_TTL_DAYS = 7