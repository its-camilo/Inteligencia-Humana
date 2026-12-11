from __future__ import annotations

import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


def _random_id(prefix: str = '') -> str:
    return f'{prefix}{secrets.token_urlsafe(24)}'


class OAuthClient(models.Model):
    """Cliente público registrado dinámicamente (RFC 7591)."""

    client_id = models.CharField(max_length=64, unique=True, default=_random_id)
    client_name = models.CharField(max_length=120, blank=True)
    redirect_uris = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.client_name or self.client_id[:12]


class OAuthAuthorizationCode(models.Model):
    code_hash = models.CharField(max_length=64, unique=True)
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name='codes')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    redirect_uri = models.TextField()
    scope = models.CharField(max_length=200, default='mcp:read')
    code_challenge = models.CharField(max_length=128)
    code_challenge_method = models.CharField(max_length=10, default='S256')
    resource = models.TextField(blank=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def used(self) -> bool:
        return self.used_at is not None

    def mark_used(self) -> None:
        self.used_at = timezone.now()
        self.save(update_fields=['used_at'])


class OAuthRefreshToken(models.Model):
    token_hash = models.CharField(max_length=64, unique=True)
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name='refresh_tokens')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    scope = models.CharField(max_length=200, default='mcp:read')
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    replaced_by = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL, related_name='replaces',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def revoked(self) -> bool:
        return self.revoked_at is not None