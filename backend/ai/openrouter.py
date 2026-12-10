"""Cliente de OpenRouter (API compatible con OpenAI) para la etapa de generación del RAG.

La llave sale solo de la variable de entorno OPENROUTER_API_KEY (ver settings.py). Sin llave no se llama
a nadie. Cualquier falla (red, tiempo, HTTP, respuesta ilegible) se reporta como LLMUnavailable y el
asistente responde con reglas.
"""
import json
import re

import requests
from django.conf import settings

from .llm import LLMUnavailable

_FENCE = re.compile(r'^```(?:json)?\s*|\s*```$', re.IGNORECASE)


def is_configured() -> bool:
    return bool(settings.OPENROUTER_API_KEY)


def _endpoint() -> str:
    base = settings.OPENROUTER_BASE_URL.rstrip('/')
    if not base.startswith('https://'):
        raise LLMUnavailable('OPENROUTER_BASE_URL debe usar https.')  # la llave no viaja en claro
    return f'{base}/chat/completions'


def parse_json_object(content: str) -> dict:
    """Los modelos gratis a veces envuelven el JSON en ``` o en texto: toma el primer objeto completo."""
    text = _FENCE.sub('', (content or '').strip())
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end <= start:
        raise LLMUnavailable('Respuesta sin JSON.')
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        raise LLMUnavailable('JSON ilegible.')
    if not isinstance(data, dict):
        raise LLMUnavailable('Respuesta no válida.')
    return data


def chat_json(system: str, user: str) -> dict:
    """Pide al modelo una respuesta JSON. Lanza LLMUnavailable ante cualquier falla."""
    if not is_configured():
        raise LLMUnavailable('Sin llave de OpenRouter.')
    try:
        r = requests.post(
            _endpoint(), timeout=settings.OPENROUTER_TIMEOUT_SECONDS,
            headers={'Authorization': f'Bearer {settings.OPENROUTER_API_KEY}'},
            json={"model": settings.OPENROUTER_MODEL, "temperature": 0, "max_tokens": settings.OPENROUTER_MAX_TOKENS,
                  'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]})
        r.raise_for_status()
        content = r.json()['choices'][0]['message']['content']
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
        raise LLMUnavailable(type(e).__name__)
    if not isinstance(content, str):
        raise LLMUnavailable('Respuesta no válida.')
    return parse_json_object(content)
