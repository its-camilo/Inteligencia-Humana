"""Cliente de Pagos a Terceros de Wompi: envía el pago de una solicitud al celular del tutor.

Orden de intentos: primero Nequi (transferencia bancaria al celular) y, si Wompi lo rechaza con seguridad,
Bre-B con el mismo número como llave. Documentación usada (verificada el 14 dic 2026):
- Dispersión a cuenta bancaria y Bre-B: https://docs.wompi.co/en/docs/colombia/crear-dispersion-breb/
- Preview de llave Bre-B: https://docs.wompi.co/en/docs/colombia/previsualizar-breb/
- Consultas (bancos, cuentas): https://docs.wompi.co/en/docs/colombia/consultas-y-operaciones/

Dos clases de error, y la diferencia importa:
- `rejected=True`: Wompi no movió dinero (validación, permisos, llave inexistente, sin respuesta a una consulta).
  Solo entonces se intenta Bre-B.
- `rejected=False`: el envío pudo salir aunque no hubo respuesta clara (timeout, 5xx, 409 de idempotencia).
  No se intenta nada más: con otra clave se podría pagar dos veces.

Las credenciales van solo en cabeceras y nunca aparecen en mensajes de error ni en registros.
"""
import logging
import re
from dataclasses import dataclass

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10
# Dispersiones y resolución de llaves: versión 2 (la que pide `idempotency-key`).
WRITE_VERSION = 'v2'
# Bancos y cuentas: la documentación de consultas los publica bajo /v1.
QUERY_VERSION = 'v1'
ROOTS = {'production': 'https://api.payouts.wompi.co', 'sandbox': 'https://api.sandbox.payouts.wompi.co'}
NEQUI_CODE = '1507'
UNCERTAIN_TAIL = 'No sabemos si Wompi envió el dinero: revisa el panel de Wompi antes de transferir a mano.'

NEQUI, BREB = 'Nequi', 'Bre-B'

_CACHE: dict[str, str] = {}  # bankId de Nequi y accountId de la Wompi Cuenta, solo en memoria del proceso


class DispersionError(Exception):
    def __init__(self, message: str, *, rejected: bool = True):
        super().__init__(message)
        self.rejected = rejected


@dataclass(frozen=True)
class Sent:
    wompi_payout_id: str
    method: str  # NEQUI o BREB


def is_configured() -> bool:
    """Hay credenciales para dispersar. La cuenta de origen puede descubrirse, así que no es obligatoria."""
    return bool(settings.WOMPI_PAYOUTS_API_KEY and settings.WOMPI_PAYOUTS_USER_PRINCIPAL_ID)


def reset_cache() -> None:
    _CACHE.clear()


def normalize_phone(raw) -> str | None:
    """Celular colombiano de 10 dígitos que empieza por 3. Acepta +57, espacios y guiones. None si no sirve."""
    digits = re.sub(r'\D', '', raw or '')
    if len(digits) == 12 and digits.startswith('57'):
        digits = digits[2:]
    return digits if re.fullmatch(r'3\d{9}', digits) else None


def _root() -> str:
    configured = (settings.WOMPI_PAYOUTS_BASE_URL or '').strip().rstrip('/')
    if configured:
        return re.sub(r'/v[12]$', '', configured)  # acepta la URL con o sin /v2
    return ROOTS['production' if settings.WOMPI_ENV == 'production' else 'sandbox']


def _url(version: str, path: str) -> str:
    return f'{_root()}/{version}{path}'


def _headers(idempotency_key: str = '') -> dict:
    headers = {'x-api-key': settings.WOMPI_PAYOUTS_API_KEY,
               'user-principal-id': settings.WOMPI_PAYOUTS_USER_PRINCIPAL_ID,
               'Content-Type': 'application/json'}
    if idempotency_key:
        headers['idempotency-key'] = idempotency_key
    return headers


def _body(r) -> dict:
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _wompi_message(r) -> str:
    """Código y mensaje que Wompi dio en un error. Nunca incluye cabeceras ni credenciales."""
    body = _body(r)
    message = body.get('message', '')
    if isinstance(message, list):
        message = '; '.join(str(m) for m in message)
    text = f"{body.get('code', '')} {message}".strip()
    return text[:160]


def _data(r):
    body = _body(r)
    if not body:
        raise DispersionError('Wompi respondió algo que no entendimos.')
    return body.get('data', body)


def _as_list(data) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return next((v for v in data.values() if isinstance(v, list)), [])
    return []


def _get(version: str, path: str, params: dict | None = None):
    """Consulta de solo lectura. Un fallo aquí no mueve dinero, así que siempre es `rejected`."""
    try:
        r = requests.get(_url(version, path), params=params, headers=_headers(), timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        raise DispersionError(f'No pudimos consultar Wompi ({path}): no hubo respuesta.')
    if r.status_code != 200:
        raise DispersionError(f'Wompi respondió {r.status_code} al consultar {path}. {_wompi_message(r)}'.strip())
    return _data(r)


def _nequi_bank_id() -> str:
    if 'nequi_bank_id' not in _CACHE:
        for bank in _as_list(_get(QUERY_VERSION, '/banks')):
            values = [str(v).strip().upper() for v in bank.values() if isinstance(v, (str, int))]
            bank_id = bank.get('id') or bank.get('bankId')
            if bank_id and any('NEQUI' in v or v == NEQUI_CODE for v in values):
                _CACHE['nequi_bank_id'] = str(bank_id)
                break
        else:
            raise DispersionError('Wompi no tiene Nequi en su lista de bancos para dispersiones.')
    return _CACHE['nequi_bank_id']


def _account_id() -> str:
    """Cuenta de origen: la del ajuste si existe; si no, la única Wompi Cuenta activa."""
    if settings.WOMPI_PAYOUTS_ACCOUNT_ID:
        return settings.WOMPI_PAYOUTS_ACCOUNT_ID
    if 'account_id' not in _CACHE:
        accounts = _as_list(_get(QUERY_VERSION, '/accounts', {'status': 'ACTIVE'}))
        wompi = [a for a in accounts
                 if (a.get('id') or a.get('accountId'))
                 and 'WOMPI' in ' '.join(str(v) for v in a.values() if isinstance(v, str)).upper()]
        if len(wompi) != 1:
            raise DispersionError('No encontré una única Wompi Cuenta activa. Define WOMPI_PAYOUTS_ACCOUNT_ID.')
        _CACHE['account_id'] = str(wompi[0].get('id') or wompi[0].get('accountId'))
    return _CACHE['account_id']


def _resolve_breb_key(phone: str) -> None:
    """Confirma que el celular tiene llave Bre-B activa antes de dispersar. Es solo lectura."""
    try:
        r = requests.post(_url(WRITE_VERSION, '/breb/keys/resolve'), json={'keyValue': phone, 'keyType': 'PHONE'},
                          headers=_headers(), timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        raise DispersionError('No pudimos confirmar la llave Bre-B: no hubo respuesta de Wompi.')
    if r.status_code != 200:
        if _body(r).get('code') == 'EXC_034':
            raise DispersionError('El celular no tiene llave Bre-B activa.')
        raise DispersionError(f'Wompi no confirmó la llave Bre-B ({r.status_code}). {_wompi_message(r)}'.strip())


def _post_payout(payload: dict, idempotency_key: str) -> str:
    """Crea la dispersión. Devuelve el id de Wompi. Solo aquí se distingue «no salió» de «no sabemos»."""
    try:
        r = requests.post(_url(WRITE_VERSION, '/payouts'), json=payload, headers=_headers(idempotency_key),
                          timeout=TIMEOUT_SECONDS)
    except requests.RequestException:
        raise DispersionError(f'No hubo respuesta de Wompi al enviar el pago. {UNCERTAIN_TAIL}', rejected=False)
    if r.status_code == 409:
        raise DispersionError(f'Wompi ya tiene una dispersión con esta clave. {UNCERTAIN_TAIL}', rejected=False)
    if r.status_code >= 500:
        raise DispersionError(f'Wompi respondió {r.status_code} sin confirmar el envío. {UNCERTAIN_TAIL}', rejected=False)
    if r.status_code not in (200, 201):
        raise DispersionError(f'Wompi no aceptó el envío ({r.status_code}). {_wompi_message(r)}'.strip())
    body = _body(r)
    data = body.get('data', body) if body else None
    if not isinstance(data, dict):
        raise DispersionError(f'Respuesta de Wompi sin datos de la dispersión. {UNCERTAIN_TAIL}', rejected=False)
    if 'success' in data and int(data.get('success') or 0) < 1:
        raise DispersionError('Wompi rechazó la transacción por validación. No se envió nada.')
    payout_id = data.get('payoutId')
    if not payout_id:
        raise DispersionError(f'Wompi respondió sin identificador de la dispersión. {UNCERTAIN_TAIL}', rejected=False)
    return str(payout_id)


def _send_nequi(ref: str, cents: int, phone: str, name: str, email: str, description: str) -> Sent:
    payload = {
        'reference': f'{ref}-nequi', 'accountId': _account_id(), 'paymentType': 'OTHER',
        'transactions': [{'bankId': _nequi_bank_id(), 'accountType': 'AHORROS', 'accountNumber': phone,
                          'amount': cents, 'name': name, 'email': email, 'description': description}],
    }
    return Sent(_post_payout(payload, f'{ref}-nequi'), NEQUI)


def _send_breb(ref: str, cents: int, phone: str, name: str, email: str, description: str) -> Sent:
    _resolve_breb_key(phone)
    payload = {
        'reference': f'{ref}-breb', 'accountId': _account_id(), 'paymentType': 'OTHER',
        'transactions': [{'key': phone, 'amount': cents, 'name': name, 'email': email,
                          'description': description}],
    }
    return Sent(_post_payout(payload, f'{ref}-breb'), BREB)


def send(*, reference: str, amount_pesos: int, phone: str, name: str, email: str, description: str) -> Sent:
    """Envía `amount_pesos` (COP enteros) al celular: Nequi, y Bre-B solo si Nequi fue rechazado.

    `reference` identifica la operación y es la base de las claves de idempotencia (`<reference>-nequi`,
    `<reference>-breb`): repetirla dentro de 24 h no crea otra dispersión, Wompi responde 409.
    Lanza DispersionError con un mensaje en español.
    """
    if not is_configured():
        raise DispersionError('Faltan las credenciales de Pagos a Terceros de Wompi.')
    cents = amount_pesos * 100  # Wompi recibe centavos: $25.000 = 2500000
    if cents <= 0:
        raise DispersionError('El monto a dispersar debe ser positivo.')
    args = (reference, cents, phone, name, email, description)
    try:
        return _send_nequi(*args)
    except DispersionError as nequi_error:
        if not nequi_error.rejected:
            raise
        logger.info('Dispersión %s: Nequi no salió (%s). Se intenta Bre-B.', reference, nequi_error)
        nequi_reason = str(nequi_error)
    try:
        return _send_breb(*args)
    except DispersionError as breb_error:
        raise DispersionError(f'Nequi: {nequi_reason} Bre-B: {breb_error}', rejected=breb_error.rejected) from breb_error


def send_to_tutor(*, payout_id: int, session_id: int, name: str, email: str, phone: str, amount_pesos: int) -> Sent:
    """Pago de una solicitud al tutor. La clave sale del id de la solicitud (`ih-payout-<id>`)."""
    return send(reference=f'ih-payout-{payout_id}', amount_pesos=amount_pesos, phone=phone, name=name,
                email=email, description=f'Tutoria IH {session_id}')
