"""Servidor MCP de solo lectura para Inteligencia Humana."""
from __future__ import annotations

import json
from typing import Any

from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import JSONResponse

from .api_client import ApiClient
from .compact import (
    clamp_limit,
    compact_notification,
    compact_post,
    compact_session,
    compact_subject,
    compact_tutor,
    filter_posts_by_date,
    paginate_list,
)
from .config import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, MCP_HOST, MCP_PORT, MCP_OAUTH_ISSUER, MCP_RESOURCE_URL
from .token_verifier import InteligenciaHumanaTokenVerifier

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)


def _headers_from_ctx(ctx: Context | None) -> dict[str, str]:
    if ctx is None:
        return {}
    req = ctx.request_context.request
    if not isinstance(req, Request):
        return {}
    return dict(req.headers)


def _client(ctx: Context | None) -> ApiClient:
    return ApiClient.from_headers(_headers_from_ctx(ctx))


def _dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'))


def create_server() -> FastMCP:
    issuer = MCP_OAUTH_ISSUER or 'http://127.0.0.1:8000'
    resource = MCP_RESOURCE_URL or f'{issuer.rstrip("/")}/mcp'
    auth = AuthSettings(
        issuer_url=AnyHttpUrl(issuer.rstrip('/')),
        resource_server_url=AnyHttpUrl(resource),
        validate_token_resource=False,
        required_scopes=None,
    )
    mcp = FastMCP(
        'Inteligencia Humana',
        instructions=(
            'Herramientas de solo lectura sobre la plataforma de tutorías UNAL. '
            'Usa OAuth del servidor o Authorization: Bearer con el JWT de la API.'
        ),
        host=MCP_HOST,
        port=MCP_PORT,
        streamable_http_path='/mcp',
        stateless_http=True,
        auth=auth,
        token_verifier=InteligenciaHumanaTokenVerifier(resource_url=resource),
    )

    @mcp.custom_route('/health', methods=['GET'])
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({'status': 'ok'})

    @mcp.tool(name='listar_materias', description='Lista materias del catálogo (/api/subjects/).', annotations=READ_ONLY)
    async def listar_materias(ctx: Context, limite: int | None = None) -> str:
        limit = clamp_limit(limite, default=DEFAULT_PAGE_LIMIT, max_limit=MAX_PAGE_LIMIT)
        data = await _client(ctx).get('/api/subjects/')
        if not isinstance(data, list):
            raise ToolError('Respuesta inesperada de la API.')
        rows = [compact_subject(x) for x in data if isinstance(x, dict)]
        return _dump(paginate_list(rows, limit))

    @mcp.tool(
        name='buscar_tutorias',
        description=(
            'Busca publicaciones en la cartelera (/api/posts/). Filtros: materia (subject_id), '
            'texto, modalidad (IN_PERSON|VIRTUAL), tipo (REQUEST|OFFER), categoría. '
            'fecha (AAAA-MM-DD) filtra por starts_at en el servidor MCP.'
        ),
        annotations=READ_ONLY,
    )
    async def buscar_tutorias(
        ctx: Context,
        texto: str | None = None,
        materia_id: int | None = None,
        modalidad: str | None = None,
        tipo: str | None = None,
        categoria_id: int | None = None,
        fecha: str | None = None,
        limite: int | None = None,
    ) -> str:
        params: dict[str, Any] = {}
        if texto:
            params['text'] = texto
        if materia_id is not None:
            params['subject_id'] = materia_id
        if modalidad:
            params['modality'] = modalidad
        if tipo:
            params['type'] = tipo
        if categoria_id is not None:
            params['category_id'] = categoria_id
        data = await _client(ctx).get('/api/posts/', params=params or None)
        if not isinstance(data, list):
            raise ToolError('Respuesta inesperada de la API.')
        posts = [compact_post(x) for x in data if isinstance(x, dict)]
        posts = filter_posts_by_date(posts, fecha)
        limit = clamp_limit(limite, default=DEFAULT_PAGE_LIMIT, max_limit=MAX_PAGE_LIMIT)
        return _dump(paginate_list(posts, limit))

    @mcp.tool(name='ver_tutoria', description='Detalle de una publicación por id (/api/posts/<id>/).', annotations=READ_ONLY)
    async def ver_tutoria(ctx: Context, publicacion_id: int) -> str:
        data = await _client(ctx).get(f'/api/posts/{publicacion_id}/')
        if isinstance(data, dict):
            return _dump(compact_post(data))
        raise ToolError('Respuesta inesperada de la API.')

    @mcp.tool(
        name='buscar_tutores',
        description='Busca tutores aprobados (/api/tutors/). Filtros: materia_id, texto, weekday 0-6.',
        annotations=READ_ONLY,
    )
    async def buscar_tutores(
        ctx: Context,
        texto: str | None = None,
        materia_id: int | None = None,
        weekday: int | None = None,
        limite: int | None = None,
    ) -> str:
        params: dict[str, Any] = {}
        if texto:
            params['text'] = texto
        if materia_id is not None:
            params['subject_id'] = materia_id
        if weekday is not None:
            params['weekday'] = weekday
        data = await _client(ctx).get('/api/tutors/', params=params or None)
        if not isinstance(data, list):
            raise ToolError('Respuesta inesperada de la API.')
        rows = [compact_tutor(x) for x in data if isinstance(x, dict)]
        limit = clamp_limit(limite, default=DEFAULT_PAGE_LIMIT, max_limit=MAX_PAGE_LIMIT)
        return _dump(paginate_list(rows, limit))

    @mcp.tool(name='mis_tutorias', description='Tus tutorías programadas (/api/sessions/mine/). Requiere sesión.', annotations=READ_ONLY)
    async def mis_tutorias(ctx: Context, limite: int | None = None) -> str:
        data = await _client(ctx).get('/api/sessions/mine/', auth_required=True)
        if not isinstance(data, list):
            raise ToolError('Respuesta inesperada de la API.')
        rows = [compact_session(x) for x in data if isinstance(x, dict)]
        limit = clamp_limit(limite, default=DEFAULT_PAGE_LIMIT, max_limit=MAX_PAGE_LIMIT)
        return _dump(paginate_list(rows, limit))

    @mcp.tool(name='mis_notificaciones', description='Centro de notificaciones (/api/notifications/). Requiere sesión.', annotations=READ_ONLY)
    async def mis_notificaciones(ctx: Context, limite: int | None = None) -> str:
        data = await _client(ctx).get('/api/notifications/', auth_required=True)
        if not isinstance(data, dict):
            raise ToolError('Respuesta inesperada de la API.')
        results = data.get('results') or []
        rows = [compact_notification(x) for x in results if isinstance(x, dict)]
        limit = clamp_limit(limite, default=DEFAULT_PAGE_LIMIT, max_limit=MAX_PAGE_LIMIT)
        return _dump({'unread_count': data.get('unread_count'), **paginate_list(rows, limit)})

    @mcp.tool(
        name='buscar_con_asistente',
        description='Búsqueda en lenguaje natural (/api/ai/search/). Solo lectura; requiere sesión.',
        annotations=READ_ONLY,
    )
    async def buscar_con_asistente(ctx: Context, consulta: str) -> str:
        data = await _client(ctx).post_json('/api/ai/search/', {'query': consulta}, auth_required=True)
        return _dump(data)

    @mcp.tool(name='quien_soy', description='Perfil de la cuenta autenticada (/api/accounts/me/).', annotations=READ_ONLY)
    async def quien_soy(ctx: Context) -> str:
        data = await _client(ctx).get('/api/accounts/me/', auth_required=True)
        if not isinstance(data, dict):
            raise ToolError('Respuesta inesperada de la API.')
        return _dump({
            'id': data.get('id'),
            'email': data.get('institutional_email') or data.get('email'),
            'full_name': data.get('full_name'),
            'faculty': data.get('faculty'),
            'active_role': data.get('active_role'),
        })

    @mcp.resource('ih://catalogo/materias')
    async def catalogo_materias(ctx: Context) -> str:
        data = await _client(ctx).get('/api/subjects/')
        if not isinstance(data, list):
            return '[]'
        return _dump([compact_subject(x) for x in data if isinstance(x, dict)])

    return mcp


def main() -> None:
    create_server().run(transport='streamable-http')


if __name__ == '__main__':
    main()