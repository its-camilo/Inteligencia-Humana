"""Cliente de Wompi (Colombia). Solo reglas de Wompi: nada de tutorías aquí.

Documentación oficial usada:
- Checkout web y firma de integridad: https://docs.wompi.co/en/docs/colombia/widget-checkout-web/
  firma = SHA256(<referencia><monto en centavos><moneda>[<expiración>]<secreto de integridad>)
- Eventos y su firma: https://docs.wompi.co/en/docs/colombia/eventos/
  checksum = SHA256(<valores de signature.properties, en ese orden><timestamp><secreto de eventos>)
- Reembolsos V2: https://docs.wompi.co/en/docs/colombia/reembolsos-sandbox/  (POST /v1/refunds, llave privada)

Las llaves salen de variables de entorno (config/settings.py). Sin ellas, los pagos quedan apagados.
"""
import hashlib
import hmac
import re
from urllib.parse import urlencode

import requests
from django.conf import settings

CHECKOUT_URL = 'https://checkout.wompi.co/p/'
API_BASES = {'sandbox': 'https://sandbox.wompi.co/v1', 'production': 'https://production.wompi.co/v1'}
TIMEOUT_SECONDS = 10


class WompiError(Exception):
    """Wompi no aceptó la operación o no respondió."""


# Cada llave de Wompi lleva el entorno en el prefijo. Mezclar entornos (p. ej. llave pública de pruebas
# con secreto de producción) produce firmas que Wompi rechaza o, peor, cobros en el entorno equivocado.
KEY_PREFIXES = {
    'sandbox': {'WOMPI_PUBLIC_KEY': 'pub_test_', 'WOMPI_PRIVATE_KEY': 'prv_test_',
                'WOMPI_EVENTS_SECRET': 'test_events_', 'WOMPI_INTEGRITY_SECRET': 'test_integrity_'},
    'production': {'WOMPI_PUBLIC_KEY': 'pub_prod_', 'WOMPI_PRIVATE_KEY': 'prv_prod_',
                   'WOMPI_EVENTS_SECRET': 'prod_events_', 'WOMPI_INTEGRITY_SECRET': 'prod_integrity_'},
}


def configuration_issues() -> list[str]:
    """Qué impide activar los pagos. Solo nombres de ajustes, nunca valores."""
    prefixes = KEY_PREFIXES.get(settings.WOMPI_ENV)
    if prefixes is None:
        return [f'WOMPI_ENV debe ser sandbox o production (es "{settings.WOMPI_ENV}")']
    issues = []
    for name, prefix in prefixes.items():
        value = getattr(settings, name, '')
        if not value:
            issues.append(f'{name} está vacío')
        elif not value.startswith(prefix):
            issues.append(f'{name} no es de {settings.WOMPI_ENV} (debe empezar por {prefix})')
    return issues


def is_configured() -> bool:
    """Pagos activos solo con las cuatro llaves y todas del mismo entorno que WOMPI_ENV."""
    return not configuration_issues()


def api_base() -> str:
    return API_BASES['production' if settings.WOMPI_ENV == 'production' else 'sandbox']


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def integrity_signature(reference: str, amount_in_cents: int, currency: str, secret: str) -> str:
    return _sha256(f'{reference}{amount_in_cents}{currency}{secret}')


def checkout_url(*, reference: str, amount_in_cents: int, currency: str = 'COP', redirect_url: str = '') -> str:
    """URL del checkout web de Wompi para este pago (sandbox si la llave pública es pub_test_...)."""
    params = {
        'public-key': settings.WOMPI_PUBLIC_KEY,
        'currency': currency,
        'amount-in-cents': amount_in_cents,
        'reference': reference,
        'signature:integrity': integrity_signature(reference, amount_in_cents, currency, settings.WOMPI_INTEGRITY_SECRET),
    }
    if redirect_url:
        params['redirect-url'] = redirect_url
    return f'{CHECKOUT_URL}?{urlencode(params)}'


def _lookup(data: dict, path: str):
    value = data
    for key in path.split('.'):
        if not isinstance(value, dict) or key not in value:
            raise KeyError(path)
        value = value[key]
    return value


def event_checksum(event: dict, secret: str) -> str:
    """Checksum que Wompi debió calcular para este evento. KeyError si falta algún campo firmado."""
    properties = event['signature']['properties']
    values = ''.join(str(_lookup(event['data'], p)) for p in properties)
    return _sha256(f"{values}{event['timestamp']}{secret}")


def verify_event(event: dict, secret: str, header_checksum: str = '') -> bool:
    """True solo si el checksum del evento coincide con el que calculamos con nuestro secreto de eventos.

    Wompi envía el checksum en el encabezado X-Event-Checksum y en `signature.checksum`; si vienen los
    dos deben coincidir. Se compara en tiempo constante y sin distinguir mayúsculas (Wompi lo muestra en mayúsculas).
    """
    if not secret:
        return False
    try:
        expected = event_checksum(event, secret)
        received = str(event['signature']['checksum'])
    except (KeyError, TypeError):
        return False
    if header_checksum and header_checksum.lower() != received.lower():
        return False
    return hmac.compare_digest(expected.lower(), received.lower())


def create_refund(*, transaction_id: str, amount_in_cents: int, reason: str, reference: str) -> dict:
    """Pide el reembolso total de una transacción aprobada. Devuelve `data` de la respuesta de Wompi."""
    if not settings.WOMPI_PRIVATE_KEY:
        raise WompiError('Falta la llave privada de Wompi.')
    try:
        r = requests.post(
            f'{api_base()}/refunds', timeout=TIMEOUT_SECONDS,
            headers={'Authorization': f'Bearer {settings.WOMPI_PRIVATE_KEY}'},
            json={'transaction_id': transaction_id, 'amount_in_cents': amount_in_cents,
                  'reason': reason, 'reference': reference})
    except requests.RequestException as e:
        raise WompiError(f'Wompi no respondió: {type(e).__name__}')
    if r.status_code not in (200, 201):
        raise WompiError(f'Wompi respondió {r.status_code}.')
    try:
        return r.json()['data']
    except (ValueError, KeyError):
        raise WompiError('Respuesta de Wompi no válida.')


TRANSACTION_ID = re.compile(r'^[A-Za-z0-9_-]{1,60}$')


def _get(path: str, params: dict | None = None):
    if not settings.WOMPI_PRIVATE_KEY:
        raise WompiError('Falta la llave privada de Wompi.')
    try:
        r = requests.get(f'{api_base()}{path}', params=params, timeout=TIMEOUT_SECONDS,
                         headers={'Authorization': f'Bearer {settings.WOMPI_PRIVATE_KEY}'})
    except requests.RequestException as e:
        raise WompiError(f'Wompi no respondió: {type(e).__name__}')
    if r.status_code != 200:
        raise WompiError(f'Wompi respondió {r.status_code}.')
    try:
        return r.json()['data']
    except (ValueError, KeyError, TypeError):
        raise WompiError('Respuesta de Wompi no válida.')


def fetch_transaction(transaction_id: str) -> dict:
    """Consulta una transacción a Wompi. Es la fuente de verdad, no lo que traiga el navegador."""
    if not TRANSACTION_ID.match(transaction_id or ''):
        raise WompiError('Identificador de transacción no válido.')
    data = _get(f'/transactions/{transaction_id}')
    if not isinstance(data, dict):
        raise WompiError('Respuesta de Wompi no válida.')
    return data


def find_transactions(reference: str) -> list[dict]:
    """Transacciones de una referencia, la más reciente primero (Wompi permite varios intentos)."""
    data = _get('/transactions', {'reference': reference})
    if not isinstance(data, list):
        raise WompiError('Respuesta de Wompi no válida.')
    return sorted((t for t in data if isinstance(t, dict)), key=lambda t: str(t.get('created_at', '')), reverse=True)
