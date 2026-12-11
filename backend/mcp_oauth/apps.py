from django.apps import AppConfig


class McpOauthConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'mcp_oauth'
    verbose_name = 'OAuth MCP (solo lectura)'