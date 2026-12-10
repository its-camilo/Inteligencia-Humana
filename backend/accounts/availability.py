"""Reglas de la disponibilidad recurrente (franjas por día de la semana o todos los días).

Todo se mide en hora local (America/Bogota), porque el tutor piensa en "los lunes de 2 a 4".
"""
from datetime import date, datetime

from django.utils import timezone


def slot_covers(slot, starts_at: datetime, ends_at: datetime) -> bool:
    """¿La franja contiene completa la tutoría? Debe caer en un solo día local."""
    start = timezone.localtime(starts_at)
    end = timezone.localtime(ends_at)
    if start.date() != end.date():
        return False
    if slot.weekday is not None and slot.weekday != start.weekday():
        return False
    return slot.start_time <= start.time() and end.time() <= slot.end_time


def slot_on_day(slot, day: date) -> bool:
    """¿La franja se repite el día dado? Las de 'todos los días' se repiten siempre."""
    return slot.weekday is None or slot.weekday == day.weekday()


def covers_any(slots, starts_at: datetime, ends_at: datetime) -> bool:
    return any(slot_covers(slot, starts_at, ends_at) for slot in slots)



def slot_for(profile, starts_at: datetime, ends_at: datetime):
    """Franja semanal que replica un horario con fecha: mismo día de la semana y mismas horas (hora local)."""
    from accounts.models import AvailabilitySlot

    start, end = timezone.localtime(starts_at), timezone.localtime(ends_at)
    return AvailabilitySlot(tutor_profile=profile, weekday=start.weekday(),
                            start_time=start.time(), end_time=end.time())


DAY_NAMES = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']


def describe(slot) -> str:
    """Texto para personas: 'los lunes de 14:00 a 16:00' o 'todos los días de 14:00 a 16:00'."""
    day = f'los {DAY_NAMES[slot.weekday]}' if slot.weekday is not None else 'todos los días'
    return f'{day} de {slot.start_time:%H:%M} a {slot.end_time:%H:%M}'
