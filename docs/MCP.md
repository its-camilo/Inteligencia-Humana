# Servidor MCP de Inteligencia Humana

Exposición **solo lectura** de la plataforma para asistentes (Cursor, Claude Desktop/Code, Grok Bot, MCP Inspector, etc.) mediante [Model Context Protocol](https://modelcontextprotocol.io/) con transporte **Streamable HTTP**.

URL pública del recurso:

`https://api.129.213.100.174.sslip.io/mcp`

(o la que tenga tu despliegue en `MCP_RESOURCE_URL`).

## Conectar un cliente (recomendado)

1. Añade el servidor MCP con la URL anterior **sin pegar tokens**.
2. El cliente recibe `401` con `WWW-Authenticate: Bearer resource_metadata="…/.well-known/oauth-protected-resource/mcp"`.
3. Descubre el autorizador (`/.well-known/oauth-authorization-server`), abre el navegador en `/oauth/authorize` y muestra el **mismo inicio de sesión** que la app (Google `@unal.edu.co` y, en desarrollo, correo institucional si está activo).
4. Tras el consentimiento de **solo lectura**, el cliente obtiene `access_token` + `refresh_token` (PKCE S256, registro dinámico de cliente público).

### Cursor

Archivo `.cursor/mcp.json` (o configuración de MCP del IDE):

```json
{
  "mcpServers": {
    "inteligencia-humana": {
      "url": "https://api.129.213.100.174.sslip.io/mcp"
    }
  }
}
```

Al guardar, Cursor inicia el flujo OAuth y abre el navegador.

### Claude Desktop / Claude Code

Usa la misma URL del recurso. Claude registra un cliente con redirect `https://claude.ai/api/mcp/auth_callback` (permitido en el servidor).

### Alternativa: JWT de la API

Si ya tienes `access` de `POST /api/auth/google/` o del registro, puedes enviar:

`Authorization: Bearer <access JWT>`

Opcional: `X-Refresh-Token: <refresh>` para que el servidor MCP renueve el access con `POST /api/auth/token/refresh/` antes de llamar a la API.

## Herramientas expuestas

| Tool | Descripción |
|------|-------------|
| `listar_materias` | Catálogo `/api/subjects/` |
| `buscar_tutorias` | Cartelera `/api/posts/` (filtros y fecha) |
| `ver_tutoria` | Detalle `/api/posts/<id>/` |
| `buscar_tutores` | `/api/tutors/` |
| `mis_tutorias` | `/api/sessions/mine/` (autenticado) |
| `mis_notificaciones` | `/api/notifications/` (autenticado) |
| `buscar_con_asistente` | `POST /api/ai/search/` (autenticado, lectura) |
| `quien_soy` | `/api/accounts/me/` (autenticado) |

Recurso opcional: `ih://catalogo/materias`.

Ninguna tool escribe ni modifica datos.

## OAuth en el backend

Rutas servidas por **Django** (Caddy envía todo excepto `/mcp*` al contenedor `api`):

| Ruta | Uso |
|------|-----|
| `/.well-known/oauth-protected-resource` y `…/mcp` | RFC 9728 |
| `/.well-known/oauth-authorization-server` | RFC 8414 |
| `/.well-known/openid-configuration` | Alias de metadatos AS |
| `POST /oauth/register` | RFC 7591 (clientes públicos) |
| `GET /oauth/authorize` | Login + consentimiento |
| `POST /oauth/token` | `authorization_code` + `refresh_token` |

Redirect URIs permitidas en registro: `http://127.0.0.1:*`, `http://localhost:*`, `cursor://…`, `https://claude.ai/api/mcp/auth_callback` y otros esquemas de escritorio.

## Variables de entorno nuevas

En `.env.prod` (ver `backend/.env.prod.example`):

| Variable | Descripción |
|----------|-------------|
| `MCP_OAUTH_ISSUER` | URL pública del emisor, p. ej. `https://api.tudominio.com` |
| `MCP_RESOURCE_URL` | Identificador del recurso MCP, p. ej. `https://api.tudominio.com/mcp` |
| `API_DOMAIN` | Ya existente; debe coincidir con el host de las URLs anteriores |

El contenedor `mcp` recibe además `IH_API_BASE_URL=http://api:8000` (red interna de Compose).

No guardes secretos en el repo.

## Despliegue en el VPS

Después de merge, en el servidor (`/opt/inteligencia-humana/backend`):

```bash
docker compose -p inteligencia-humana -f docker-compose.prod.yml -f docker-compose.override.yml --env-file .env.prod up -d --build mcp caddy api
```

Migraciones (nueva app `mcp_oauth`):

```bash
docker compose -p inteligencia-humana -f docker-compose.prod.yml --env-file .env.prod exec api python manage.py migrate
```

## Pruebas rápidas

Metadatos del recurso:

```bash
curl -sS "https://api.129.213.100.174.sslip.io/.well-known/oauth-protected-resource/mcp" | jq .
```

Sin token, MCP debe devolver 401 con `resource_metadata`:

```bash
curl -sS -D - -o /dev/null -X POST "https://api.129.213.100.174.sslip.io/mcp" \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
```

Con JWT válido (sustituye `TOKEN`):

```bash
curl -sS "https://api.129.213.100.174.sslip.io/mcp" \
  -H "Authorization: Bearer TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
```

Inspector local (con la API en marcha):

```bash
npx @modelcontextprotocol/inspector
```

Transporte Streamable HTTP, URL `http://localhost:8080/mcp` si corres el contenedor `mcp` en desarrollo.

## Desarrollo local

```bash
# Terminal 1 — API
cd backend && DB_ENGINE=sqlite .venv/bin/python manage.py migrate && .venv/bin/python manage.py runserver

# Terminal 2 — MCP
pip install -r mcp_server/requirements.txt
export IH_API_BASE_URL=http://127.0.0.1:8000 MCP_OAUTH_ISSUER=http://127.0.0.1:8000 MCP_RESOURCE_URL=http://127.0.0.1:8000/mcp
python -m mcp_server
```

Tests: `python manage.py test mcp_oauth` (incluye OAuth + `tools/list` con cliente MCP Python) y `python -m unittest discover -s mcp_server/tests`.

### Flujo OAuth (checklist de requisitos)

| Requisito | Implementación |
|-----------|----------------|
| `401` + `WWW-Authenticate` + `resource_metadata` en `/mcp` | FastMCP + `AuthSettings.resource_server_url` |
| Protected Resource Metadata (RFC 9728) | `/.well-known/oauth-protected-resource` y `…/mcp` (Django) |
| Authorization Server Metadata (RFC 8414) | `/.well-known/oauth-authorization-server` y `openid-configuration` |
| Registro dinámico (RFC 7591) | `POST /oauth/register` |
| `/oauth/authorize` + login app + consentimiento | Plantillas `mcp_oauth/login.html`, `consent.html` |
| PKCE S256 obligatorio | `mcp_oauth/pkce.py` + validación en authorize/token |
| `/oauth/token` + refresh con rotación | `mcp_oauth/tokens.py` |
| Bearer JWT directo de la API | `ApiClient` + `InteligenciaHumanaTokenVerifier` |