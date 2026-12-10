"""Qué quiere hacer la persona. Reglas de palabras clave sobre el texto sin tildes, en un orden fijo.

Devuelve el nombre de la acción o None. El orden importa: \"cancela la solicitud\" es retirar la publicación,
no cancelar una tutoría, y \"acepta el nuevo horario\" es responder una reprogramación, no aceptar a alguien.
No ejecuta nada: solo decide qué tipo de pregunta planear.
"""
import re

SEARCH = 'search'

# (acción, patrón). Se prueban en este orden; la primera que coincide gana.
_RULES: list[tuple[str, re.Pattern]] = [
    ('list_sessions', re.compile(r'\b(mis|tengo)\s+(tutorias|clases|sesiones|agenda)\b(?!.*\b(cancel|pag|acept|rechaz))')),
    ('reschedule_withdraw', re.compile(r'\b(retir\w*|quit\w*|cancel\w*)\b.*\b(propuesta|reprogramacion|nuevo horario|cambio de horario)\b')),
    ('reschedule_answer', re.compile(r'\b(acept\w*|rechaz\w*|respond\w*)\b.*\b(horario|reprogramacion|cambio de horario|propuesta de horario|nueva hora)\b')),
    ('reschedule', re.compile(r'\b(reprogram\w*|cambi\w* (?:de )?(?:el )?(?:horario|hora|fecha|dia)|mover (?:la|mi|el) (?:tutoria|clase|sesion)|pasar (?:la|mi) (?:tutoria|clase)|proponer (?:un )?(?:nuevo )?horario|nuevo horario)\b')),
    ('review_session', re.compile(r'\b(calific\w*|resen\w*|opin\w*|estrellas?|puntu\w*)\b')),
    ('confirm_session', re.compile(r'\b(confirm\w*)\b.*\b(realiz\w*|tutoria|clase|sesion|termin\w*|se hizo|fue)\b|\b(ya (?:se )?(?:hizo|realizo|termino))\b')),
    ('cancel_post', re.compile(r'\b(cancel\w*|retir\w*|quit\w*|elimin\w*|borr\w*|anul\w*)\b.*\b(publicacion|mi oferta|mi solicitud|mi clase publicada|la oferta|la solicitud publicada)\b')),
    ('cancel_session', re.compile(r'\b(cancel\w*|anul\w*)\b.*\b(tutoria|clase|sesion|reserva|cita)\b|\b(cancel\w*|anul\w*)\b')),
    ('give_up_seat', re.compile(r'\b(entreg\w*\s+(?:mi\s+|el\s+|un\s+)?(?:cupo|lugar|puesto)|suelt\w*|libera\w*\s+(?:mi\s+|el\s+)?(?:cupo|reserva|lugar)|dejar (?:mi |el )?cupo|renunc\w* (?:a|al) (?:mi )?cupo|devolver (?:mi )?cupo|ya no (?:voy|puedo) (?:a )?(?:ir|asistir))\b')),
    ('leave_waitlist', re.compile(r'\b(sal\w*|quit\w*|dej\w*|retir\w*)\b.*\b(lista de espera|la espera|la fila|espera)\b')),
    ('join_waitlist', re.compile(r'\b(lista de espera|la fila|en espera|a la espera|esperar un cupo|quiero esperar|entrar a la espera|anot\w* en la (?:lista|fila))\b')),
    ('withdraw_response', re.compile(r'\b(retir\w*|quit\w*|anul\w*|cancel\w*)\b.*\b(postulacion|postulo|postulaste|mi postulacion|mi respuesta|mi solicitud de tutor)\b')),
    ('choose_response', re.compile(r'\b(elig\w*|eleg\w*|escog\w*|selecciona\w*)\b.*\b(postulacion\w*|postulante\w*|a [a-z]+)\b|\bacept\w*\b.*\b(postulacion\w*|postulante\w*)\b')),
    ('answer_direct', re.compile(r'\b(acept\w*|rechaz\w*|declin\w*|respond\w*)\b.*\b(solicitud|pedido|peticion|me pidieron|me pidio|directa)\b')),
    ('favorite_remove', re.compile(r'\b(quit\w*|desmarc\w*|dej\w* de seguir|elimin\w*|sac\w*)\b.*\b(favorit\w*|seguir|seguido)\b|\bdesmarc\w*\b')),
    ('favorite_add', re.compile(r'\b(favorit\w*|seguir|sigue|marc\w*|guard\w*|agreg\w*)\b')),
    ('publish_request', re.compile(r'\b(publica\w*|crea\w*|abr\w*|sube\w*)\b.*\b(solicitud|pedido|peticion)\b|\b(necesito publicar|quiero publicar)\b.*\b(solicitud|pedido)\b')),
    ('publish_offer', re.compile(r'\b(publica\w*|crea\w*|abr\w*|sube\w*|ofrec\w*|ofrezco|doy|dar|ense\w*)\b.*\b(clase|oferta|cupo|taller|curso|tutoria)\b|\b(quiero dar|quiero ense\w*|quiero ofrecer)\b')),
    ('pay', re.compile(r'\b(pag\w*|cobr\w*|abonar|cancelar el pago|cuanto (?:debo|pago))\b')),
    ('send_message', re.compile(r'\b(mensaje\w*|escrib\w*|mand\w*|envi\w*|dile|avis\w*|digale|dec\w* a)\b')),
    ('book_offer', re.compile(r'\b(tom\w*|reserv\w*|inscrib\w*|apunt\w*|anot\w*|me (?:anoto|apunto|inscribo|meto|pongo)|unir\w*|quiero (?:la|el|un|una) (?:clase|tutoria|cupo|curso)|quiero tomar|entr\w* a la clase)\b')),
]

PUBLISH_AMBIGUOUS = re.compile(r'\b(publica\w*|sube\w*|crea\w*)\b.*\b(tutoria|tutorias)\b')
_SEARCH_WORDS = re.compile(r'\b(busc\w*|necesit\w*|quier\w*|tutor(?:es|a)?|clases?|alguien|recomiend\w*|encontr\w*|hay|profe|profes|profesor\w*|monitor(?:es|a)?)\b')


def detect(folded_text: str) -> str | None:
    """Acción pedida según las reglas (texto ya sin tildes y en minúsculas), o None si no se reconoce."""
    text = ' '.join(folded_text.split())
    if not text:
        return None
    if PUBLISH_AMBIGUOUS.search(text) and not re.search(r'\b(clase|oferta|cupo|solicitud|pedido|peticion|taller|curso)\b', text):
        return 'publish_ambiguous'
    for action, pattern in _RULES:
        if pattern.search(text):
            return action
    if _SEARCH_WORDS.search(text):
        return SEARCH
    return None
