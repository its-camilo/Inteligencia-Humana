"""Validación de redirect_uri para clientes MCP públicos."""
from __future__ import annotations

import re
from urllib.parse import urlparse

_LOCALHOST_HTTP = re.compile(
    r'^http://(127\.0\.0\.1|localhost)(:\d+)?(/.*)?$',
    re.IGNORECASE,
)
_CURSOR = re.compile(r'^cursor://', re.IGNORECASE)
_CLAUDE = re.compile(r'^https://claude\.ai/api/mcp/auth_callback/?$', re.IGNORECASE)


def is_allowed_redirect_uri(uri: str) -> bool:
    uri = (uri or '').strip()
    if not uri:
        return False
    if _LOCALHOST_HTTP.match(uri):
        return True
    if _CURSOR.match(uri):
        return True
    if _CLAUDE.match(uri):
        return True
    parsed = urlparse(uri)
    # Esquemas personalizados de escritorio (p. ej. claude://) excepto los ya cubiertos
    if parsed.scheme and parsed.scheme not in ('http', 'https') and '://' in uri:
        return True
    return False


def redirect_uri_matches_registered(requested: str, registered: list[str]) -> bool:
    requested = requested.strip()
    return any(requested == (item or '').strip() for item in registered)