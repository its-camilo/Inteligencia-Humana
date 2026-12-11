"""Paleta y URLs de marca para correos HTML (alineada con frontend/src/ui/styles/tokens.css)."""
from django.conf import settings

APP_BASE = (getattr(settings, 'APP_URL', '') or 'https://inteligencia-humana-phi.vercel.app').rstrip('/')
LOGO_URL = f'{APP_BASE}/favicon.svg'

# Colores de marca (mismos hex que tokens.css)
COLORS = {
    'wall': '#ebf1f6',
    'paper': '#ffffff',
    'ink': '#151a4d',
    'ink_soft': '#4a5273',
    'pen': '#1f4fa8',
    'pen_strong': '#173c82',
    'accent': '#3fb3d4',
    'accent_soft': '#dff2f8',
    'highlight': '#f6c03e',
    'alert': '#c8372d',
    'ok': '#1f7a4d',
    'line': '#c7cbd6',
}

# Acento del título según tipo de aviso
TONE = {
    'scheduled': COLORS['ok'],
    'reminder': COLORS['accent'],
    'cancelled': COLORS['alert'],
    'rescheduled': COLORS['pen'],
    'payment': COLORS['pen'],
    'payment_ok': COLORS['ok'],
    'payment_rejected': COLORS['alert'],
    'payment_sent': COLORS['ok'],
    'opinion': COLORS['pen'],
}

FONT_STACK = 'system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif'