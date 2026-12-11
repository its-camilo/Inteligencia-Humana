"""Tests del servidor MCP (tools de solo lectura, sin token)."""
from __future__ import annotations

import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault('MCP_OAUTH_ISSUER', 'http://127.0.0.1:8000')
os.environ.setdefault('MCP_RESOURCE_URL', 'http://127.0.0.1:8000/mcp')

from mcp.server.fastmcp.exceptions import ToolError

from mcp_server.server import create_server


class McpToolsTests(unittest.IsolatedAsyncioTestCase):
    def test_only_read_tools_registered(self):
        mcp = create_server()
        tools = mcp._tool_manager.list_tools()
        self.assertGreaterEqual(len(tools), 8)
        names = {t.name for t in tools}
        self.assertIn('quien_soy', names)
        forbidden = ('crear', 'cancelar', 'post', 'write', 'eliminar', 'pagar')
        for name in names:
            lowered = name.lower()
            for bad in forbidden:
                self.assertNotIn(bad, lowered)

    async def test_quien_soy_maps_institutional_email(self):
        mcp = create_server()
        tool = mcp._tool_manager.get_tool('quien_soy')
        assert tool is not None
        mock_client = unittest.mock.MagicMock()
        mock_client.get = AsyncMock(
            return_value={
                'id': '1',
                'institutional_email': 'a@unal.edu.co',
                'full_name': 'Ana',
                'faculty': 'Ingeniería',
                'active_role': 'LEARNER',
            }
        )
        with patch('mcp_server.server._client', return_value=mock_client):
            result = await tool.run({})
        self.assertIn('a@unal.edu.co', result)

    async def test_quien_soy_without_token_raises(self):
        mcp = create_server()
        tool = mcp._tool_manager.get_tool('quien_soy')
        assert tool is not None
        with self.assertRaises(ToolError):
            await tool.run({})

    async def test_listar_materias_mocked(self):
        mcp = create_server()
        tool = mcp._tool_manager.get_tool('listar_materias')
        assert tool is not None
        with patch('mcp_server.api_client.ApiClient.get', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = [{'id': 1, 'name': 'Cálculo', 'category': {'name': 'Matemáticas'}}]
            result = await tool.run({})
        self.assertIn('Cálculo', result)


class McpAuthHttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_endpoint_401_without_bearer(self):
        from httpx import ASGITransport, AsyncClient

        app = create_server().streamable_http_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url='http://test') as client:
            response = await client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}})
        self.assertEqual(response.status_code, 401)
        www = response.headers.get('www-authenticate', '')
        self.assertIn('resource_metadata=', www.lower())
        self.assertIn('bearer', www.lower())


if __name__ == '__main__':
    unittest.main()