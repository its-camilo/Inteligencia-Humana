"""Registro de auditoría de acciones de administración (quién, qué, cuándo y sobre quién)."""
from .models import AdminAuditLog


def record(actor, action: str, *, target_type: str = '', target_id='', target_label: str = '',
           detail: str = '') -> AdminAuditLog:
    """Guarda una acción. `actor` es la cuenta administradora que la hizo."""
    return AdminAuditLog.objects.create(
        actor=actor, actor_label=(actor.full_name or actor.username)[:120] + f' ({actor.username})'[:40],
        action=action, target_type=target_type, target_id=str(target_id), target_label=target_label[:160],
        detail=detail[:300])


def record_on_account(actor, action: str, account, *, detail: str = '') -> AdminAuditLog:
    """Atajo para acciones cuyo objetivo es una cuenta."""
    return record(actor, action, target_type='account', target_id=account.pk,
                  target_label=f'{account.full_name} <{account.email}>', detail=detail)
