"""Ajustes HTTP del flujo OAuth MCP (HTML + Google Identity Services)."""
from __future__ import annotations

GIS_POPUP_COOP = 'same-origin-allow-popups'

_OAUTH_HTML_PATHS = frozenset({
    '/oauth/authorize',
    '/oauth/login/',
    '/oauth/consent/',
})


class GisPopupCoopMiddleware:
    """Tras SecurityMiddleware: el popup de GIS requiere ``same-origin-allow-popups``."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path not in _OAUTH_HTML_PATHS:
            return response
        content_type = response.get('Content-Type', '')
        if not content_type.startswith('text/html'):
            return response
        response.headers['Cross-Origin-Opener-Policy'] = GIS_POPUP_COOP
        return response