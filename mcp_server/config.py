"""Configuración del servidor MCP (variables de entorno)."""
from __future__ import annotations

import os

IH_API_BASE_URL = os.environ.get('IH_API_BASE_URL', 'http://api:8000').rstrip('/')
MCP_OAUTH_ISSUER = os.environ.get('MCP_OAUTH_ISSUER', '').rstrip('/')
MCP_RESOURCE_URL = os.environ.get('MCP_RESOURCE_URL', '').rstrip('/')
MCP_HOST = os.environ.get('MCP_HOST', '0.0.0.0')
MCP_PORT = int(os.environ.get('MCP_PORT', '8080'))
DEFAULT_PAGE_LIMIT = int(os.environ.get('MCP_DEFAULT_LIMIT', '25'))
MAX_PAGE_LIMIT = int(os.environ.get('MCP_MAX_LIMIT', '50'))