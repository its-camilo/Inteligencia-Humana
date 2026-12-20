"""Límites de una publicación nueva. Frontend: frontend/src/domain/rules.ts (mismos valores).

Las publicaciones ya guardadas con un precio anterior (p. ej. $2.000) no se invalidan: estos límites solo se
revisan al crear o al cambiar el precio o el cupo.
"""

PRICE_MIN = 15000  # pesos COP, total de la sesión (tutorías pagas). Decisión de Camilo, 14 dic 2026.
PRICE_MAX = 500000
CAPACITY_MIN = 1  # personas por oferta
CAPACITY_MAX = 40
# Plazo mínimo antes del inicio para postularse, tomar cupo o confirmar pago (frontend: rules.ts).
APPLY_DEADLINE_MINUTES = 30
# Plazo mínimo antes del inicio para cancelar o entregar cupo (frontend: rules.ts).
CANCEL_DEADLINE_MINUTES = 15


def _money(n: int) -> str:
    return f'{n:,}'.replace(',', '.')


def validate_publish_price(price: int) -> None:
    """Precio 0 (gratuita) o entre PRICE_MIN y PRICE_MAX. Entre 1 y PRICE_MIN - 1 se rechaza."""
    from config.errors import DomainError

    if price == 0:
        return
    if PRICE_MIN <= price <= PRICE_MAX:
        return
    if 1 <= price < PRICE_MIN:
        raise DomainError(
            'PRICE_RANGE',
            f'El precio mínimo de una tutoría paga es ${_money(PRICE_MIN)} COP. '
            f'Si la tutoría es gratuita, usa $0.',
        )
    raise DomainError(
        'PRICE_RANGE',
        f'El precio puede ser gratuito ($0) o de ${_money(PRICE_MIN)} a ${_money(PRICE_MAX)} COP.',
    )


def check_capacity(capacity: int) -> None:
    from config.errors import DomainError

    if not CAPACITY_MIN <= capacity <= CAPACITY_MAX:
        raise DomainError('CAPACITY_RANGE', f'El cupo va de {CAPACITY_MIN} a {CAPACITY_MAX} personas.')


def check_publish_limits(price: int, capacity: int) -> None:
    """Para publicar desde cualquier entrada (API, asistente): precio y cupo dentro de los límites."""
    validate_publish_price(price)
    check_capacity(capacity)