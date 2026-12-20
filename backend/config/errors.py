"""Todas las respuestas de error salen como {"code": ..., "detail": ...}.

El frontend (frontend/src/infrastructure/http/httpClient.ts) lee ese formato
y muestra `detail` tal cual, así que el texto debe servirle a una persona.
"""
from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler


class DomainError(Exception):
    """Una regla de negocio no se cumple (BR-xx). Se responde 400 o 409."""

    def __init__(self, code: str, detail: str, http_status: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.http_status = http_status


def _first_message(data) -> str:
    if isinstance(data, list) and data:
        return _first_message(data[0])
    if isinstance(data, dict) and data:
        return _first_message(next(iter(data.values())))
    return str(data)


def exception_handler(exc, context):
    if isinstance(exc, DomainError):
        return Response({'code': exc.code, 'detail': exc.detail}, status=exc.http_status)
    # Http404 sale de get_object()/get_object_or_404 (p. ej. /accounts/<id>/ o /posts/<id>/ que no existen).
    # Sin esto DRF respondería code "ERROR" y un texto en inglés ("No Account matches the given query.").
    if isinstance(exc, (ObjectDoesNotExist, Http404)):
        return Response({'code': 'NOT_FOUND', 'detail': 'Lo que buscas ya no existe.'}, status=status.HTTP_404_NOT_FOUND)
    response = drf_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, exceptions.ValidationError):
        response.data = {'code': 'INVALID', 'detail': _first_message(exc.detail)}
    else:
        code = str(getattr(exc, 'default_code', 'error')).upper()
        detail = response.data.get('detail', response.data) if isinstance(response.data, dict) else response.data
        response.data = {'code': code, 'detail': _first_message(detail)}
    return response
