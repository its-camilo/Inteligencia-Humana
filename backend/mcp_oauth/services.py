"""Lógica de registro, códigos de autorización e inicio de sesión web."""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.utils import timezone

from accounts import services as account_services
from accounts.models import Account

from .conf import CODE_TTL_SECONDS, SCOPE_READ
from .models import OAuthAuthorizationCode, OAuthClient
from .pkce import verify_pkce
from .redirect import is_allowed_redirect_uri, redirect_uri_matches_registered


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def register_client(*, client_name: str, redirect_uris: list[str]) -> OAuthClient:
    cleaned = [u.strip() for u in redirect_uris if u and u.strip()]
    if not cleaned:
        raise ValueError('redirect_uris')
    for uri in cleaned:
        if not is_allowed_redirect_uri(uri):
            raise ValueError('redirect_uris')
    return OAuthClient.objects.create(client_name=client_name[:120], redirect_uris=cleaned)


def get_client(client_id: str) -> OAuthClient | None:
    return OAuthClient.objects.filter(client_id=client_id).first()


def validate_authorize_params(
    *,
    client: OAuthClient,
    redirect_uri: str,
    code_challenge: str,
    code_challenge_method: str,
    response_type: str,
    scope: str | None,
) -> str | None:
    if response_type != 'code':
        return 'unsupported_response_type'
    if code_challenge_method != 'S256':
        return 'invalid_request'
    if not code_challenge or len(code_challenge) < 43:
        return 'invalid_request'
    if not redirect_uri_matches_registered(redirect_uri, client.redirect_uris):
        return 'invalid_request'
    if scope and scope != SCOPE_READ:
        return 'invalid_scope'
    return None


def create_authorization_code(
    *,
    client: OAuthClient,
    user: Account,
    redirect_uri: str,
    code_challenge: str,
    code_challenge_method: str,
    resource: str,
) -> str:
    raw = secrets.token_urlsafe(32)
    OAuthAuthorizationCode.objects.create(
        code_hash=_hash(raw),
        client=client,
        user=user,
        redirect_uri=redirect_uri,
        scope=SCOPE_READ,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
        resource=resource,
        expires_at=timezone.now() + timedelta(seconds=CODE_TTL_SECONDS),
    )
    return raw


def exchange_authorization_code(
    *,
    client: OAuthClient,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> Account | None:
    code_hash = _hash(code)
    row = OAuthAuthorizationCode.objects.select_related('user').filter(code_hash=code_hash, client=client).first()
    if not row or row.used or row.expires_at <= timezone.now():
        return None
    if row.redirect_uri != redirect_uri:
        return None
    if not verify_pkce(code_verifier, row.code_challenge, row.code_challenge_method):
        return None
    row.mark_used()
    return row.user


def account_from_google_credential(credential: str) -> Account | None:
    email, full_name = account_services.verify_google_credential(credential)
    result = account_services.start_sign_in(email, full_name)
    if 'access' not in result:
        return None
    return Account.objects.filter(email=email, is_active=True).first()


def account_from_email(email: str) -> Account | None:
    result = account_services.start_sign_in(email.strip(), '')
    if 'access' not in result:
        return None
    return Account.objects.filter(email=email.strip().lower(), is_active=True).first()