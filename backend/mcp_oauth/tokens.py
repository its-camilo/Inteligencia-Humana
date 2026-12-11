"""Emisión de JWT (simplejwt) y refresh opaco con rotación."""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Account

from .conf import REFRESH_TTL_DAYS, SCOPE_READ
from .models import OAuthClient, OAuthRefreshToken


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def jwt_access_for(user: Account) -> tuple[str, int]:
    refresh = RefreshToken.for_user(user)
    access = str(refresh.access_token)
    lifetime = int(refresh.access_token.lifetime.total_seconds())
    return access, lifetime


def issue_refresh_token(*, client: OAuthClient, user: Account, scope: str = SCOPE_READ) -> str:
    raw = secrets.token_urlsafe(48)
    OAuthRefreshToken.objects.create(
        token_hash=_hash(raw),
        client=client,
        user=user,
        scope=scope,
        expires_at=timezone.now() + timedelta(days=REFRESH_TTL_DAYS),
    )
    return raw


def rotate_refresh(*, raw_refresh: str, client: OAuthClient) -> tuple[str, str, int] | None:
    """Devuelve (access, refresh, expires_in) o None si inválido."""
    token_hash = _hash(raw_refresh)
    row = OAuthRefreshToken.objects.select_related('user').filter(token_hash=token_hash, client=client).first()
    if not row or row.revoked or row.expires_at <= timezone.now():
        return None
    row.revoked_at = timezone.now()
    row.save(update_fields=['revoked_at'])
    access, expires_in = jwt_access_for(row.user)
    new_refresh = issue_refresh_token(client=client, user=row.user, scope=row.scope)
    new_row = OAuthRefreshToken.objects.get(token_hash=_hash(new_refresh))
    row.replaced_by = new_row
    row.save(update_fields=['replaced_by'])
    return access, new_refresh, expires_in


def issue_token_response(*, client: OAuthClient, user: Account, scope: str = SCOPE_READ) -> dict:
    access, expires_in = jwt_access_for(user)
    refresh = issue_refresh_token(client=client, user=user, scope=scope)
    return {
        'access_token': access,
        'token_type': 'Bearer',
        'expires_in': expires_in,
        'refresh_token': refresh,
        'scope': scope,
    }