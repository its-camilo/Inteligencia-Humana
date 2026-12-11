"""Renderizado HTML de correos con plantillas Django."""
from django.template.loader import render_to_string
from django.utils.html import escape

from . import email_brand


def _brand_context(**extra) -> dict:
    c = {**email_brand.COLORS, 'font_stack': email_brand.FONT_STACK, 'logo_url': email_brand.LOGO_URL}
    c.update(extra)
    tone_key = extra.get('tone', 'scheduled')
    if tone_key not in email_brand.TONE:
        tone_key = 'scheduled'
    c['tone_slug'] = tone_key
    c['tone_color'] = email_brand.TONE[tone_key]
    c['wall'] = email_brand.COLORS['wall']
    c['paper'] = email_brand.COLORS['paper']
    c['ink'] = email_brand.COLORS['ink']
    c['ink_soft'] = email_brand.COLORS['ink_soft']
    c['pen'] = email_brand.COLORS['pen']
    c['line'] = email_brand.COLORS['line']
    return c


def render_transactional(
    *,
    greeting: str,
    headline_title: str,
    headline_lead: str = '',
    tone: str,
    rows: list[dict[str, str]],
    preheader: str = '',
    extra_paragraphs: list[str] | None = None,
    cta_url: str = '',
    cta_label: str = 'Ver mis tutorías',
) -> str:
    """Genera HTML con estilos inline vía plantilla base."""
    ctx = _brand_context(
        greeting=escape(greeting),
        headline_title=escape(headline_title),
        headline_lead=escape(headline_lead),
        tone=tone,
        preheader=escape(preheader or headline_lead or headline_title),
        rows=[{'label': escape(r['label']), 'value': escape(r['value'])} for r in rows],
        extra_paragraphs=[escape(p) for p in (extra_paragraphs or [])],
        cta_url=cta_url,
        cta_label=escape(cta_label),
    )
    return render_to_string('emails/base.html', ctx)