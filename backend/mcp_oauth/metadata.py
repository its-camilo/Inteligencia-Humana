"""Documentos RFC 8414 y RFC 9728."""
from __future__ import annotations

from .conf import SCOPE_READ, issuer_url, resource_url


def authorization_server_metadata() -> dict:
    base = issuer_url()
    return {
        'issuer': f'{base}/',
        'authorization_endpoint': f'{base}/oauth/authorize',
        'token_endpoint': f'{base}/oauth/token',
        'registration_endpoint': f'{base}/oauth/register',
        'response_types_supported': ['code'],
        'grant_types_supported': ['authorization_code', 'refresh_token'],
        'code_challenge_methods_supported': ['S256'],
        'token_endpoint_auth_methods_supported': ['none'],
        'scopes_supported': [SCOPE_READ],
        'service_documentation': 'https://github.com/its-camilo/Inteligencia-Humana/blob/production/docs/MCP.md',
    }


def protected_resource_metadata() -> dict:
    return {
        'resource': resource_url(),
        'authorization_servers': [f'{issuer_url()}/'],
        'scopes_supported': [SCOPE_READ],
        'bearer_methods_supported': ['header'],
        'resource_name': 'Inteligencia Humana MCP',
    }