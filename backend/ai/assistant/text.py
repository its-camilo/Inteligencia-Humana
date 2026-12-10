"""Extracción de datos de una frase en español: horas, duraciones, calificaciones, textos y ordinales.

Todo son reglas puras y sin red. Lo que no se entiende devuelve None: el asistente pregunta, no supone.
"""
import re
from datetime import datetime, time, timedelta

from django.utils import timezone

from config.search import fold_text

# Palabras que nombran una acción o un objeto de la plataforma, no a una persona ni a una materia.
ACTION_WORDS = frozenset('''
cancela cancelar cancelo anula anular tutoria tutorias clase clases sesion sesiones reserva reservas cupo cupos
publica publicar publicacion oferta solicitud postulacion postulo postulacion acepta aceptar rechaza rechazar
elige elegir favorito favoritos sigue seguir quitar retira retirar mensaje mensajes escribe escribele dile avisa
reprograma reprogramar horario cambia cambiar califica calificar calificacion resena opinion estrellas paga
pagar pago tomar toma reservar espera fila lista entrega entregar libera liberar propuesta pasa mover nuevo
nueva favor para con que dame quiero necesito busco quisiera mis mi tu del las los una uno unos unas este esta
hora fecha dia manana tarde noche semana lugar sitio salon virtual presencial gratis gratuita
porfa porfavor ayuda ayudame esa ese este esta esto eso sobre desde hasta cual cuales vez porque pero puedo puedes
podrias quisiera algun alguna agrega agregar marca marcar guarda guardar quita quitar desmarca desmarcar seguir
sigue mil pesos cop favorito favoritos dias proxima proximo
confirma confirmar confirmo confirmada hizo realizo realizada termina termino fue
'''.split())

ORDINAL_WORDS = frozenset({'primera', 'primero', 'segunda', 'segundo', 'tercera', 'tercero', 'cuarta', 'cuarto',
                           'quinta', 'quinto'})

_HOUR = r'(\d{1,2})(?::(\d{2}))?'
_PERIOD = r'(?:\s*(am|pm|de la manana|de la tarde|de la noche|de la madrugada|del mediodia|mediodia))?'
_CLOCK = re.compile(rf'(?:\b(?:a las?|las?)\s+)?\b{_HOUR}{_PERIOD}\b')
_RANGE = re.compile(rf'\bde\s+{_HOUR}{_PERIOD}\s+a\s+{_HOUR}{_PERIOD}\b')
_DURATION = re.compile(r'\b(?:(?:dura|durara|durante|de|por)\s+)?(\d+|una|media)\s*(horas?|h|minutos?|min)\b')
_HALF_HOUR = re.compile(r'\bmedia hora\b')
_DURATION_HM = re.compile(r'\b(\d+)\s*h\s*(\d{1,2})\b|\b(\d+)\s*horas?\s+(\d{1,2})\s*(?:min|minutos?)\b')
_RATING = re.compile(r'\b([1-5])\s*(?:estrellas?|\/\s*5|\bde\s+5\b)|\b(?:calificacion|calificar|califica|puntua\w*|nota|dale|con)\s+(?:de\s+|con\s+)?([1-5])\b')
_ORDINALS = {'primera': 0, 'primero': 0, 'segunda': 1, 'segundo': 1, 'tercera': 2, 'tercero': 2,
             'cuarta': 3, 'cuarto': 3, 'quinta': 4, 'quinto': 4}


def fold(text: str) -> str:
    return fold_text(text)


def _period_hour(hour: int, minute: int, period: str | None) -> int | None:
    """Hora 0-23 con el periodo del día dicho. Sin periodo: 7 a 11 es mañana, 1 a 6 es tarde."""
    if hour > 23 or minute > 59:
        return None
    if period in ('pm', 'de la tarde', 'de la noche'):
        return hour + 12 if hour < 12 else hour
    if period in ('am', 'de la manana', 'de la madrugada'):
        return 0 if hour == 12 else hour
    if period in ('mediodia', 'del mediodia'):
        return 12 if hour in (12, 1) else hour + 12 if hour < 12 else hour
    if hour == 12:
        return 12
    if 1 <= hour <= 6:
        return hour + 12
    return hour


def _to_time(match_hour: str, match_minute: str | None, period: str | None) -> time | None:
    hour = _period_hour(int(match_hour), int(match_minute or 0), period)
    return None if hour is None else time(hour, int(match_minute or 0))


def parse_range(text: str) -> tuple[time, time] | None:
    """\"de 3 a 5 de la tarde\" → (15:00, 17:00). El periodo del final vale para el inicio si no tiene uno."""
    m = _RANGE.search(text)
    if not m:
        return None
    h1, m1, p1, h2, m2, p2 = m.groups()
    end_period = p2 or p1
    start_period = p1 or p2
    start, end = _to_time(h1, m1, start_period), _to_time(h2, m2, end_period)
    if start is None or end is None or end <= start:
        return None
    return start, end


def parse_clock(text: str) -> time | None:
    """Una sola hora: \"a las 3 pm\", \"15:30\", \"a las 9 de la mañana\". Sin periodo, ver `_period_hour`."""
    if _RANGE.search(text):
        return None
    for m in _CLOCK.finditer(text):
        h, mi, period = m.group(1), m.group(2), m.group(3)
        if mi is None and period is None and not re.search(r'\b(?:a las?|las?)\s+' + h + r'\b', text):
            continue  # un número suelto (\"4 personas\") no es una hora
        t = _to_time(h, mi, period)
        if t is not None:
            return t
    return None


def parse_duration(text: str) -> timedelta | None:
    """Duración pedida: \"de 2 horas\", \"una hora\", \"media hora\", \"1h30\", \"90 minutos\"."""
    m = _DURATION_HM.search(text)
    if m:
        h, mi = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        return timedelta(hours=int(h), minutes=int(mi))
    if _HALF_HOUR.search(text):
        return timedelta(minutes=30)
    m = _DURATION.search(text)
    if not m:
        return None
    amount, unit = m.group(1), m.group(2)
    value = {'una': 1, 'media': 0.5}.get(amount, None)
    value = float(amount) if value is None else value
    if unit.startswith('min'):
        return timedelta(minutes=value)
    return timedelta(hours=value)


def parse_rating(text: str) -> int | None:
    m = _RATING.search(text)
    if not m:
        return None
    return int(m.group(1) or m.group(2))


def parse_ordinal(text: str) -> int | None:
    for word in fold(text).split():
        if word in _ORDINALS:
            return _ORDINALS[word]
    return None


def extract_body(text: str) -> str:
    """Texto del mensaje: lo que va después de \":\", \"que\" o \"diciendo\". Vacío si no hay nada."""
    raw = ' '.join(text.split())
    m = re.search(r':\s*(.+)$', raw) or re.search(r'\b(?:que|diciendo)\s+(.+)$', raw, re.IGNORECASE)
    return m.group(1).strip() if m else ''


def name_tokens(text: str) -> set[str]:
    """Palabras significativas (de 3 letras o más) del texto, sin tildes, sin palabras de acción ni ordinales."""
    return {w for w in fold(text).split() if len(w) >= 3 and w not in ACTION_WORDS and w not in ORDINAL_WORDS}


def match_score(text: str, *haystacks: str) -> int:
    """Cuántas palabras significativas de `text` aparecen en los textos dados."""
    words = name_tokens(text)
    if not words:
        return 0
    hay = set(fold(' '.join(haystacks)).split())
    return sum(1 for w in words if w in hay)


_WEEKDAYS_SHORT = ['lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom']
_WEEKDAYS_LONG = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']


def local_label(dt: datetime) -> str:
    """\"mar 15/12 14:00\" en hora local (America/Bogota)."""
    local = timezone.localtime(dt)
    return f'{_WEEKDAYS_SHORT[local.weekday()]} {local:%d/%m} {local:%H:%M}'


def when_text(dt: datetime) -> str:
    """\"martes 15/12 a las 14:00\", para tarjetas y mensajes."""
    local = timezone.localtime(dt)
    return f'{_WEEKDAYS_LONG[local.weekday()]} {local:%d/%m} a las {local:%H:%M}'


def part_of(dt: datetime) -> str | None:
    """Franja del día (MORNING, AFTERNOON, EVENING) de una hora local."""
    from ai.parsing import PART_OF_DAY_HOURS

    hour = timezone.localtime(dt).hour
    for part, (start, end) in PART_OF_DAY_HOURS.items():
        if start <= hour < end:
            return part
    return None
