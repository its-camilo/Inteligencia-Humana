"""Candados distribuidos vía caché (Redis en producción) para comandos programados."""
from django.core.cache import cache

_PREFIX = 'ih:lock:mgmt:'


def try_management_lock(name: str, *, ttl_seconds: int = 540) -> bool:
    """True si se obtuvo el candado; False si otra corrida del mismo comando sigue activa."""
    return cache.add(f'{_PREFIX}{name}', '1', ttl_seconds)


def release_management_lock(name: str) -> None:
    cache.delete(f'{_PREFIX}{name}')