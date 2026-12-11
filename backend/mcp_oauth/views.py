"""Endpoints OAuth 2.1 / MCP y pantallas de inicio de sesión."""
from __future__ import annotations

import json
from urllib.parse import urlencode, urlparse, urlunparse

from django.contrib.auth import login
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from accounts.models import Account
from config.errors import DomainError

from . import metadata, services, tokens
from .conf import SCOPE_READ, resource_url
from .services import get_client


def _oauth_error_redirect(redirect_uri: str, error: str, state: str | None, description: str) -> HttpResponse:
    params = {'error': error, 'error_description': description}
    if state:
        params['state'] = state
    parsed = urlparse(redirect_uri)
    query = urlencode(params)
    join = '&' if parsed.query else '?'
    location = urlunparse(parsed._replace(query=f'{parsed.query}{join}{query}' if parsed.query else query))
    return redirect(location)


def _parse_authorize_query(request) -> dict | None:
    p = request.GET
    required = ('client_id', 'redirect_uri', 'response_type', 'code_challenge', 'code_challenge_method', 'state')
    if not all(p.get(k) for k in required):
        return None
    return {
        'client_id': p['client_id'],
        'redirect_uri': p['redirect_uri'],
        'response_type': p['response_type'],
        'code_challenge': p['code_challenge'],
        'code_challenge_method': p['code_challenge_method'],
        'state': p['state'],
        'scope': p.get('scope') or SCOPE_READ,
        'resource': p.get('resource') or resource_url(),
    }


@require_GET
def authorization_server_metadata_view(request):
    return JsonResponse(metadata.authorization_server_metadata())


@require_GET
def protected_resource_metadata_view(request):
    return JsonResponse(metadata.protected_resource_metadata())


@method_decorator(csrf_exempt, name='dispatch')
class RegisterView(View):
    """POST /oauth/register — RFC 7591."""

    def post(self, request):
        try:
            body = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'invalid_client_metadata'}, status=400)
        redirect_uris = body.get('redirect_uris') or []
        if not isinstance(redirect_uris, list):
            return JsonResponse({'error': 'invalid_client_metadata'}, status=400)
        client_name = str(body.get('client_name') or 'Cliente MCP')[:120]
        try:
            client = services.register_client(client_name=client_name, redirect_uris=redirect_uris)
        except ValueError as exc:
            if str(exc) == 'redirect_uris':
                return JsonResponse({'error': 'invalid_redirect_uri'}, status=400)
            return JsonResponse({'error': 'invalid_client_metadata'}, status=400)
        return JsonResponse({
            'client_id': client.client_id,
            'client_name': client.client_name,
            'redirect_uris': client.redirect_uris,
            'grant_types': ['authorization_code', 'refresh_token'],
            'token_endpoint_auth_method': 'none',
            'response_types': ['code'],
        }, status=201)


class AuthorizeView(View):
    """GET /oauth/authorize — login + consentimiento."""

    def get(self, request):
        params = _parse_authorize_query(request)
        if not params:
            return HttpResponse('Solicitud OAuth incompleta.', status=400, content_type='text/plain; charset=utf-8')
        client = get_client(params['client_id'])
        if not client:
            return HttpResponse('Cliente desconocido.', status=400, content_type='text/plain; charset=utf-8')
        err = services.validate_authorize_params(
            client=client,
            redirect_uri=params['redirect_uri'],
            code_challenge=params['code_challenge'],
            code_challenge_method=params['code_challenge_method'],
            response_type=params['response_type'],
            scope=params['scope'],
        )
        if err:
            return _oauth_error_redirect(params['redirect_uri'], err, params['state'], 'Parámetros no válidos.')
        request.session['oauth'] = params
        if request.user.is_authenticated:
            return render(request, 'mcp_oauth/consent.html', {
                'client_name': client.client_name or 'Un cliente MCP',
                'user_name': getattr(request.user, 'full_name', '') or request.user.email,
                'scope_label': 'acceso de solo lectura a tutorías, materias y tu perfil',
            })
        from django.conf import settings
        return render(request, 'mcp_oauth/login.html', {
            'google_client_id': (settings.GOOGLE_CLIENT_IDS or [''])[0],
            'allow_email': settings.ALLOW_EMAIL_LOGIN,
            'error': '',
        })


@require_POST
def login_submit_view(request):
    """POST /oauth/login/ — correo institucional o Google (misma política que la app)."""
    oauth = request.session.get('oauth')
    if not oauth:
        return HttpResponse('La sesión OAuth expiró. Vuelve a conectar desde el cliente MCP.', status=400)
    client = get_client(oauth['client_id'])
    if not client:
        return HttpResponse('Cliente desconocido.', status=400)

    account: Account | None = None
    error = ''
    if request.POST.get('google_credential'):
        try:
            account = services.account_from_google_credential(request.POST['google_credential'])
            if not account:
                error = 'Primero debes crear tu cuenta en Inteligencia Humana (ingreso con Google en la web).'
        except Exception:
            error = 'No se pudo verificar Google. Intenta de nuevo.'
    elif request.POST.get('email'):
        try:
            account = services.account_from_email(request.POST['email'])
            if not account:
                error = 'No hay cuenta con ese correo. Regístrate en la app web con tu @unal.edu.co.'
        except DomainError as exc:
            error = exc.detail
        except Exception:
            error = 'Correo no válido.'
    else:
        error = 'Elige Google o escribe tu correo @unal.edu.co.'

    if error or not account:
        from django.conf import settings
        return render(request, 'mcp_oauth/login.html', {
            'error': error,
            'google_client_id': (settings.GOOGLE_CLIENT_IDS or [''])[0],
            'allow_email': settings.ALLOW_EMAIL_LOGIN,
        }, status=400 if error else 403)

    login(request, account, backend='django.contrib.auth.backends.ModelBackend')
    return render(request, 'mcp_oauth/consent.html', {
        'client_name': client.client_name or 'Un cliente MCP',
        'user_name': account.full_name or account.email,
        'scope_label': 'acceso de solo lectura a tutorías, materias y tu perfil',
    })


@require_POST
def consent_view(request):
    oauth = request.session.get('oauth')
    if not oauth or not request.user.is_authenticated:
        return HttpResponse('Sesión expirada.', status=400)
    client = get_client(oauth['client_id'])
    if not client:
        return HttpResponse('Cliente desconocido.', status=400)
    if request.POST.get('action') != 'approve':
        return _oauth_error_redirect(oauth['redirect_uri'], 'access_denied', oauth['state'], 'Acceso denegado.')
    code = services.create_authorization_code(
        client=client,
        user=request.user,
        redirect_uri=oauth['redirect_uri'],
        code_challenge=oauth['code_challenge'],
        code_challenge_method=oauth['code_challenge_method'],
        resource=oauth.get('resource') or resource_url(),
    )
    del request.session['oauth']
    params = {'code': code, 'state': oauth['state']}
    parsed = urlparse(oauth['redirect_uri'])
    location = urlunparse(parsed._replace(query=urlencode(params)))
    return redirect(location)


def _token_form(request) -> dict[str, str]:
    """Acepta application/x-www-form-urlencoded o application/json."""
    if request.content_type and 'application/json' in request.content_type:
        try:
            body = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return {}
        if isinstance(body, dict):
            return {str(k): '' if v is None else str(v) for k, v in body.items()}
    return {k: request.POST.get(k, '') for k in request.POST}


@method_decorator(csrf_exempt, name='dispatch')
class TokenView(View):
    """POST /oauth/token"""

    def post(self, request):
        form = _token_form(request)
        grant = form.get('grant_type')
        client_id = form.get('client_id')
        if not client_id:
            return JsonResponse({'error': 'invalid_client'}, status=401)
        client = get_client(client_id)
        if not client:
            return JsonResponse({'error': 'invalid_client'}, status=401)

        if grant == 'authorization_code':
            code = form.get('code', '')
            redirect_uri = form.get('redirect_uri', '')
            code_verifier = form.get('code_verifier', '')
            ccm = form.get('code_challenge_method')
            if ccm not in (None, '', 'S256'):
                return JsonResponse({'error': 'invalid_grant', 'error_description': 'PKCE inválido.'}, status=400)
            user = services.exchange_authorization_code(
                client=client, code=code, redirect_uri=redirect_uri, code_verifier=code_verifier,
            )
            if not user:
                return JsonResponse({'error': 'invalid_grant', 'error_description': 'Código o PKCE incorrectos.'}, status=400)
            return JsonResponse(tokens.issue_token_response(client=client, user=user))

        if grant == 'refresh_token':
            raw = form.get('refresh_token', '')
            rotated = tokens.rotate_refresh(raw_refresh=raw, client=client)
            if not rotated:
                return JsonResponse({'error': 'invalid_grant'}, status=400)
            access, refresh, expires_in = rotated
            return JsonResponse({
                'access_token': access,
                'token_type': 'Bearer',
                'expires_in': expires_in,
                'refresh_token': refresh,
                'scope': SCOPE_READ,
            })

        return JsonResponse({'error': 'unsupported_grant_type'}, status=400)

