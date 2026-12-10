"""De una frase en español a filtros. Reglas puras, sin red: sirven solas y validan lo que diga el modelo.

"tutor de cálculo mañana en la tarde, máximo 30 mil, virtual"
  → materia Cálculo (diferencial e integral), mañana, tarde, hasta $30.000, virtual.
"""
import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from config.search import fold_text

MORNING, AFTERNOON, EVENING = 'MORNING', 'AFTERNOON', 'EVENING'
# Franjas del día (hora local, fin exclusivo).
PART_OF_DAY_HOURS = {MORNING: (6, 12), AFTERNOON: (12, 18), EVENING: (18, 22)}
PART_OF_DAY_LABEL = {MORNING: 'en la mañana', AFTERNOON: 'en la tarde', EVENING: 'en la noche'}
MIN_PRICE, MAX_PRICE = 500, 1_000_000
MAX_RANGE_DAYS = 31

WEEKDAYS = {'lunes': 0, 'martes': 1, 'miercoles': 2, 'jueves': 3, 'viernes': 4, 'sabado': 5, 'domingo': 6}
MONTHS = {m: i + 1 for i, m in enumerate(
    ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
     'noviembre', 'diciembre'])}
# Palabras que no nombran una materia aunque aparezcan en su nombre.
NAME_STOPWORDS = {'basica', 'academica', 'lineal'}
# Atajos de lenguaje cotidiano → nombre (sin tildes) de la materia.
SYNONYMS = {
    'python': 'programacion', 'java': 'programacion', 'codigo': 'programacion', 'algoritmos': 'programacion',
    'derivada': 'calculo diferencial', 'derivadas': 'calculo diferencial', 'limite': 'calculo diferencial',
    'limites': 'calculo diferencial', 'matriz': 'algebra lineal', 'matrices': 'algebra lineal',
    'vectores': 'algebra lineal', 'english': 'ingles', 'dibujar': 'dibujo', 'nadar': 'natacion',
    'bailar': 'salsa', 'baile': 'salsa', 'quimica': 'quimica basica', 'fisica': 'fisica mecanica',
    'estadistica': 'probabilidad y estadistica', 'probabilidad': 'probabilidad y estadistica',
}
QUERY_STOPWORDS = set('''
quiero necesito busco busca buscando necesitaria quisiera algun alguna alguien tutor tutora tutores tutoria tutorias
clase clases taller talleres curso oferta ofertas profesor profe monitor monitora para con que una uno unos unas
los las del por favor ayuda ayudame ayudar puede pueda alguno hay tenga tengan sobre este esta estos como mas
menos maximo hasta pesos virtual presencial hoy manana tarde noche semana proxima proximo
hola buenas buenos dias tardes noches gracias saludos aprender aprendo aprendiendo estudiar entender mejorar reforzar
repasar practicar saber cosa cosas algo
'''.split())

_AMOUNT = r'(\d{1,3}(?:[.,]\d{3})+|\d+)'
_MULT = r'(mil|k|lucas?)'
_PRICE_CUE = re.compile(
    rf'(?:menos de|maximo|hasta|no mas de|presupuesto(?: de| maximo)?|por debajo de|\$)\s*\$?\s*{_AMOUNT}(?:\s*{_MULT}\b)?')
_PRICE_TAIL = re.compile(rf'{_AMOUNT}\s*(?:{_MULT}|(pesos|cop))\b')
_MORNING = re.compile(r'\b(?:por|en|de|durante)\s+la\s+manana\b|\bmananas\b|\btemprano\b')
_NUMERIC_DATE = re.compile(r'\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b')
_TEXT_DATE = re.compile(rf"\b(\d{{1,2}})\s+de\s+({'|'.join(MONTHS)})\b")


@dataclass(frozen=True)
class Filters:
    subject_ids: tuple[int, ...] = ()
    max_price: int | None = None
    date_from: date | None = None
    date_to: date | None = None
    part_of_day: str | None = None
    modality: str | None = None        # 'VIRTUAL' | 'IN_PERSON'
    kind: str = 'any'                  # 'any' | 'tutors' | 'offers'
    text: str = ''                     # palabras sueltas si no se reconoció una materia
    notes: list = field(default_factory=list, compare=False)

    @property
    def has_schedule(self) -> bool:
        return bool(self.date_from or self.part_of_day)


def _amount(raw: str, mult: str | None) -> int | None:
    value = int(re.sub(r'[.,]', '', raw))
    if mult and value < 1000:
        value *= 1000  # "30 mil", "20k", "25 lucas"
    return value if MIN_PRICE <= value <= MAX_PRICE else None


def parse_price(text: str) -> tuple[int | None, str]:
    """Presupuesto máximo en pesos y el texto sin esa parte. Exige una pista (máximo, $, pesos, mil...)."""
    m = _PRICE_CUE.search(text)
    if m:
        return _amount(m.group(1), m.group(2)), text[:m.start()] + ' ' + text[m.end():]
    m = _PRICE_TAIL.search(text)
    if m:
        return _amount(m.group(1), m.group(2)), text[:m.start()] + ' ' + text[m.end():]
    return None, text


def _next_weekday(today: date, weekday: int) -> date:
    return today + timedelta(days=(weekday - today.weekday()) % 7)


def _valid_day(year: int, month: int, day: int, today: date) -> date | None:
    for y in (year, year + 1):
        try:
            d = date(y, month, day)
        except ValueError:
            return None
        if d >= today:
            return d
    return None


def parse_dates(text: str, today: date) -> tuple[date | None, date | None, str]:
    """Rango de fechas pedido (o None) y el texto sin esas palabras."""
    def cut(pattern: str, s: str) -> str:
        return re.sub(pattern, ' ', s, count=1)

    if re.search(r'\bpasado manana\b', text):
        d = today + timedelta(days=2)
        return d, d, cut(r'\bpasado manana\b', text)
    if re.search(r'\bhoy\b', text):
        return today, today, cut(r'\bhoy\b', text)
    if re.search(r'\bmanana\b', text):
        d = today + timedelta(days=1)
        return d, d, cut(r'\bmanana\b', text)
    if re.search(r'\bfin de semana\b|\bfinde\b', text):
        sat = _next_weekday(today, 5)
        if today.weekday() == 6:
            sat = today  # domingo: queda el domingo
        return max(sat, today), sat + timedelta(days=1), cut(r'\bfin de semana\b|\bfinde\b', text)
    if re.search(r'\bproxima semana\b|\bsemana que viene\b', text):
        monday = today + timedelta(days=7 - today.weekday())
        return monday, monday + timedelta(days=6), cut(r'\bproxima semana\b|\bsemana que viene\b', text)
    if re.search(r'\besta semana\b', text):
        return today, today + timedelta(days=6 - today.weekday()), cut(r'\besta semana\b', text)
    m = _TEXT_DATE.search(text)
    if m and (d := _valid_day(today.year, MONTHS[m.group(2)], int(m.group(1)), today)):
        return d, d, text[:m.start()] + ' ' + text[m.end():]
    m = _NUMERIC_DATE.search(text)
    if m and (d := _valid_day(today.year, int(m.group(2)), int(m.group(1)), today)):
        return d, d, text[:m.start()] + ' ' + text[m.end():]
    for name, weekday in WEEKDAYS.items():
        if re.search(rf'\b{name}\b', text):
            d = _next_weekday(today, weekday)
            return d, d, cut(rf'(?:\b(?:el|este|proximo)\s+)*\b{name}\b', text)
    return None, None, text


def parse_part_of_day(text: str) -> tuple[str | None, str]:
    """Franja del día. Se lee antes que las fechas para que "en la mañana" no se confunda con "mañana"."""
    if _MORNING.search(text):
        return MORNING, _MORNING.sub(' ', text)
    if re.search(r'\bnoche\b|\bnocturn[oa]s?\b', text):
        return EVENING, re.sub(r'\bnoche\b|\bnocturn[oa]s?\b', ' ', text)
    if re.search(r'\btarde\b|\btardes\b', text):
        return AFTERNOON, re.sub(r'\btardes?\b', ' ', text)
    return None, text


def _name_tokens(folded_name: str) -> list[str]:
    return [t for t in folded_name.split() if len(t) >= 4 and t not in NAME_STOPWORDS]


def match_subjects(text: str, subjects) -> tuple[list[int], set[str]]:
    """Materias nombradas en el texto. `subjects` son objetos con `id` y `name`.

    Una materia coincide si aparece una palabra significativa de su nombre ("calculo" sirve para
    Cálculo diferencial y Cálculo integral). Si varias coinciden, quedan las que más palabras comparten.
    """
    words = text.split()
    for word in list(words):
        if word in SYNONYMS:
            words.append(SYNONYMS[word])
    haystack = ' '.join(words)
    scored = []
    used: set[str] = set()
    for s in subjects:
        folded = fold_text(s.name)
        tokens = _name_tokens(folded)
        hits = {w for w in set(haystack.split()) for t in tokens if w == t or (len(w) >= 5 and t.startswith(w))}
        score = len(hits) + (3 if folded in haystack else 0)
        if score:
            scored.append((score, s.id))
            used |= hits
    if not scored:
        return [], set()
    best = max(score for score, _ in scored)
    return [sid for score, sid in scored if score == best], used


def parse_rules(query: str, subjects, today: date) -> Filters:
    """Interpreta la frase con reglas. Lo que no entiende queda vacío (no se inventa nada)."""
    text = fold_text(query)[:300]
    price, text = parse_price(text)
    part, text = parse_part_of_day(text)
    date_from, date_to, text = parse_dates(text, today)
    modality = None
    if re.search(r'\bvirtual(?:es)?\b|\bonline\b|\ben linea\b|\bremot[oa]\b', text):
        modality = 'VIRTUAL'
    elif re.search(r'\bpresencial(?:es)?\b|\ben persona\b', text):
        modality = 'IN_PERSON'
    wants_offers = bool(re.search(r'\b(?:clases?|talleres?|cursos?|grupal(?:es)?|ofertas?|cupos?)\b', text))
    wants_tutors = bool(re.search(r'\b(?:tutor(?:es|a)?|profesor(?:es)?|profe|monitor(?:es|a)?|alguien)\b', text))
    kind = 'offers' if wants_offers and not wants_tutors else 'tutors' if wants_tutors and not wants_offers else 'any'
    text = re.sub(r'[^\w\s]', ' ', text)  # comas, puntos y signos pegados a las palabras
    subject_ids, used = match_subjects(text, subjects)
    leftover = ''
    if not subject_ids:
        words = [w for w in text.split() if len(w) >= 4 and w not in QUERY_STOPWORDS and not w.isdigit()]
        leftover = ' '.join(words[:3])
    return Filters(subject_ids=tuple(subject_ids), max_price=price, date_from=date_from, date_to=date_to,
                   part_of_day=part, modality=modality, kind=kind, text=leftover)


def merge(base: Filters, override: Filters) -> Filters:
    """`override` manda donde tenga valor; donde esté vacío se queda lo de `base` (las reglas rellenan al modelo)."""
    return replace(
        base,
        subject_ids=override.subject_ids or base.subject_ids,
        max_price=override.max_price or base.max_price,
        date_from=override.date_from or base.date_from,
        date_to=override.date_to or base.date_to,
        part_of_day=override.part_of_day or base.part_of_day,
        modality=override.modality or base.modality,
        kind=override.kind if override.kind != 'any' else base.kind,
        text=override.text or base.text)
