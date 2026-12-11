"""Límites de una publicación nueva. Frontend: frontend/src/domain/rules.ts (mismos valores)."""

PRICE_MIN = 2000  # pesos COP, total de la sesión
PRICE_MAX = 500000
CAPACITY_MIN = 1  # personas por oferta
CAPACITY_MAX = 40
# Plazo mínimo antes del inicio para postularse, tomar cupo o confirmar pago (frontend: rules.ts).
APPLY_DEADLINE_MINUTES = 30
# Plazo mínimo antes del inicio para cancelar o entregar cupo (frontend: rules.ts).
CANCEL_DEADLINE_MINUTES = 15
# Lo que el asistente propone cuando alguien pide "gratis": una publicación no puede costar 0 (ver PRICE_MIN).
FREE_PRICE_SUGGESTION = 20000


def check_publish_limits(price: int, capacity: int) -> None:
    """Para publicar desde cualquier entrada (API, asistente): precio y cupo dentro de los límites."""
    from config.errors import DomainError

    if not PRICE_MIN <= price <= PRICE_MAX:
        raise DomainError('PRICE_RANGE', f'El precio va de ${PRICE_MIN:,} a ${PRICE_MAX:,} COP.'.replace(',', '.'))
    if not CAPACITY_MIN <= capacity <= CAPACITY_MAX:
        raise DomainError('CAPACITY_RANGE', f'El cupo va de {CAPACITY_MIN} a {CAPACITY_MAX} personas.')
