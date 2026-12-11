"""PKCE S256 (RFC 7636)."""
from __future__ import annotations

import base64
import hashlib
import re

_CODE_VERIFIER_RE = re.compile(r'^[A-Za-z0-9\-._~]{43,128}$')


def verify_pkce(code_verifier: str, code_challenge: str, method: str) -> bool:
    if method != 'S256':
        return False
    if not _CODE_VERIFIER_RE.match(code_verifier or ''):
        return False
    digest = hashlib.sha256(code_verifier.encode('ascii')).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')
    return computed == code_challenge