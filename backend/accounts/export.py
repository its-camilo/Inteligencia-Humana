"""Exportación de los datos propios de una cuenta (issue #93, punto 5; Ley 1581 de 2012, derecho de acceso).

Incluye lo que la persona puede pedir como suyo: su perfil, su perfil de tutor, sus tutorías (con el nombre de
la contraparte, sin correo ni teléfono de nadie más), sus pagos, sus solicitudes de pago como tutor y sus
reseñas (escritas y recibidas, sin el nombre de quien escribió una reseña recibida).

Formatos:
- JSON: un objeto con una clave por sección.
- CSV: una sola hoja con bloques. Cada bloque empieza con una línea `[Nombre de la sección]`, sigue la fila de
  encabezados y termina con una línea vacía. Va en UTF-8 con BOM para que Excel lo abra bien.

Lo que devuelve la cuenta desactivada no aplica: no puede entrar a descargarlo (ver accounts/services.py).
"""
import csv
import io
import json
from datetime import datetime

from django.utils import timezone

from payments.models import Payment, PayoutRequest
from reviews.models import Review
from tutoring.models import SessionParticipant

from .models import Account

CSV_BOM = '\ufeff'

# Clave del JSON y título del bloque en el CSV.
SECTIONS = (
    ('tutorias', 'Tutorías'),
    ('pagos', 'Pagos'),
    ('solicitudes_de_pago', 'Solicitudes de pago'),
    ('resenas_escritas', 'Reseñas escritas'),
    ('resenas_recibidas', 'Reseñas recibidas'),
)


def _iso(dt: datetime | None) -> str | None:
    return timezone.localtime(dt).isoformat() if dt else None


def _account_section(account: Account) -> dict:
    return {
        'id': account.pk,
        'correo_institucional': account.email,
        'nombre_completo': account.full_name,
        'facultad': account.faculty,
        'programa': account.program,
        'semestre': account.semester,
        'telefono': account.phone,
        'rol_activo': account.get_active_role_display(),
        'categorias_de_interes': sorted(c.name for c in account.interest_categories.all()),
        'cuenta_creada': _iso(account.date_joined),
        'consentimiento_de_datos': _iso(account.data_consent_at),
    }


def _tutor_section(account: Account) -> dict | None:
    profile = getattr(account, 'tutor_profile', None)
    if profile is None:
        return None
    return {
        'estado_de_revision': profile.get_approval_status_display(),
        'motivo_de_revision': profile.review_note,
        'biografia': profile.bio,
        'activo': profile.active,
        'materias': sorted(s.name for s in profile.subjects.all()),
    }


def _sessions(account: Account) -> list[dict]:
    rows = []
    mine = (SessionParticipant.objects.filter(account=account)
            .select_related('session__post__subject').order_by('session__post__starts_at', 'session_id'))
    for part in mine:
        session = part.session
        post = session.post
        others = SessionParticipant.objects.filter(session=session).exclude(account=account).select_related('account')
        rows.append({
            'tutoria_id': session.pk,
            'titulo': post.title,
            'materia': post.subject.name,
            'modalidad': post.get_modality_display(),
            'precio_cop': post.price,
            'comienza': _iso(post.starts_at),
            'termina': _iso(post.ends_at),
            'estado': session.get_status_display(),
            'mi_rol': part.get_role_display(),
            'contraparte': ', '.join(o.account.full_name for o in others),
            'cancelada_el': _iso(session.cancelled_at),
        })
    return rows


def _payments(account: Account) -> list[dict]:
    return [{
        'pago_id': p.pk,
        'referencia': p.reference,
        'tutoria_id': p.session_id,
        'monto_cop': p.amount,
        'estado': p.get_status_display(),
        'reembolso': p.get_refund_status_display(),
        'creado': _iso(p.created_at),
        'pagado': _iso(p.paid_at),
        'reembolsado': _iso(p.refunded_at),
    } for p in Payment.objects.filter(payer=account).order_by('id')]


def _payouts(account: Account) -> list[dict]:
    return [{
        'solicitud_id': r.pk,
        'tutoria_id': r.session_id,
        'monto_cop': r.amount,
        'estado': r.get_status_display(),
        'fecha_de_envio': r.sent_on.isoformat() if r.sent_on else None,
        'creada': _iso(r.created_at),
    } for r in PayoutRequest.objects.filter(tutor=account).order_by('id')]


def _reviews_written(account: Account) -> list[dict]:
    return [{
        'tutoria_id': r.session_id,
        'tutor': r.tutor.full_name,
        'calificacion': r.rating,
        'comentario': r.comment,
        'estado': r.get_status_display(),
        'creada': _iso(r.created_at),
    } for r in Review.objects.filter(reviewer=account).select_related('tutor').order_by('id')]


def _reviews_received(account: Account) -> list[dict]:
    return [{
        'tutoria_id': r.session_id,
        'calificacion': r.rating,
        'comentario': r.comment,
        'estado': r.get_status_display(),
        'creada': _iso(r.created_at),
    } for r in Review.objects.filter(tutor=account).order_by('id')]


def build(account: Account) -> dict:
    return {
        'exportado_el': _iso(timezone.now()),
        'cuenta': _account_section(account),
        'perfil_tutor': _tutor_section(account),
        'tutorias': _sessions(account),
        'pagos': _payments(account),
        'solicitudes_de_pago': _payouts(account),
        'resenas_escritas': _reviews_written(account),
        'resenas_recibidas': _reviews_received(account),
    }


def to_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def to_csv(data: dict) -> str:
    out = io.StringIO()
    out.write(CSV_BOM)
    writer = csv.writer(out)

    def block(title: str, rows: list[dict]) -> None:
        writer.writerow([f'[{title}]'])
        if not rows:
            writer.writerow(['(sin registros)'])
        else:
            headers = list(rows[0].keys())
            writer.writerow(headers)
            for row in rows:
                writer.writerow([_cell(row.get(h)) for h in headers])
        writer.writerow([])

    account = data['cuenta']
    block('Cuenta', [{'campo': k, 'valor': v} for k, v in account.items()])
    if data['perfil_tutor'] is not None:
        block('Perfil de tutor', [{'campo': k, 'valor': v} for k, v in data['perfil_tutor'].items()])
    for key, title in SECTIONS:
        block(title, data[key])
    return out.getvalue()


def _cell(value) -> str:
    if value is None:
        return ''
    if isinstance(value, list):
        return '; '.join(str(v) for v in value)
    return str(value)
