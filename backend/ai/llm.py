"""Cliente del modelo externo. Cualquier servicio compatible con la API de chat de OpenAI.

Se configura solo con variables de entorno (AI_API_KEY, AI_BASE_URL, AI_MODEL). Sin AI_API_KEY no se
llama a nadie y el asistente trabaja con reglas. Al modelo solo se le envía la frase que escribió la
persona y los nombres de las materias: nunca datos de cuentas.
"""
import json
from urllib.parse import urlparse

import requests
from django.conf import settings


class LLMUnavailable(Exception):
    """No hay modelo configurado, no respondió o devolvió algo inutilizable."""


def is_configured() -> bool:
    return bool(settings.AI_API_KEY)


def _endpoint() -> str:
    base = settings.AI_BASE_URL.rstrip('/')
    url = urlparse(base)
    local = url.hostname in ('localhost', '127.0.0.1')
    if url.scheme != 'https' and not local:
        raise LLMUnavailable('AI_BASE_URL debe usar https.')  # la llave no viaja en claro
    return f'{base}/chat/completions'


def complete_json(system: str, user: str) -> dict:
    """Pide una respuesta en JSON. Lanza LLMUnavailable ante cualquier falla."""
    if not is_configured():
        raise LLMUnavailable('Sin llave de IA.')
    try:
        r = requests.post(
            _endpoint(), timeout=settings.AI_TIMEOUT_SECONDS,
            headers={'Authorization': f'Bearer {settings.AI_API_KEY}'},
            json={'model': settings.AI_MODEL, 'temperature': 0, 'max_tokens': 300,
                  'response_format': {'type': 'json_object'},
                  'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]})
        r.raise_for_status()
        content = r.json()['choices'][0]['message']['content']
        data = json.loads(content)
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
        raise LLMUnavailable(type(e).__name__)
    if not isinstance(data, dict):
        raise LLMUnavailable('Respuesta no válida.')
    return data
