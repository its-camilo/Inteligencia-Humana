"""Borrador de una acción a medias (\"¿a qué hora?\"). Viaja al navegador firmado: no se puede alterar.

El borrador solo lleva la acción y los datos ya entendidos (ids, fechas, precios). Al continuar, el servidor
vuelve a validar todo: la firma garantiza que el borrador es suyo, no que las entidades sigan siendo válidas.
"""
from django.core import signing

SALT = 'ai.assistant.draft'
MAX_AGE_SECONDS = 30 * 60


def dump(draft: dict) -> str:
    return signing.dumps(draft, salt=SALT, compress=True)


def load(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        draft = signing.loads(token, salt=SALT, max_age=MAX_AGE_SECONDS)
    except signing.BadSignature:  # incluye SignatureExpired
        return None
    if not isinstance(draft, dict) or not isinstance(draft.get('slots'), dict):
        return None
    intent = draft.get('intent')
    if intent is not None and not isinstance(intent, str):
        return None
    return draft
