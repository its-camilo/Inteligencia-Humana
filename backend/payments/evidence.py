"""Validación de las evidencias que sube el tutor al pedir su pago.

El tipo se decide por los primeros bytes del archivo (firma), no por el nombre ni por el `Content-Type`
que manda el navegador. La extensión tiene que coincidir con esa firma. No se decodifica la imagen:
no hay Pillow en el proyecto, así que una foto corrupta pasa si su encabezado es válido.
"""
import os
import re

from config.errors import DomainError

from .models import PayoutEvidence

MAX_FILES = 8
MIN_PHOTOS = 1
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_NAME = 120
SUMMARY_MIN, SUMMARY_MAX = 20, 1000

# extensión → tipo MIME que debe coincidir con la firma del archivo.
EXTENSIONS = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp',
              '.pdf': 'application/pdf'}
PHOTO_TYPES = {'image/jpeg', 'image/png', 'image/webp'}


def sniff(head: bytes) -> str | None:
    """Tipo MIME según la firma de los primeros bytes, o None si no es un tipo aceptado."""
    if head.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image/webp'
    if head.startswith(b'%PDF-'):
        return 'application/pdf'
    return None


def safe_name(name: str) -> str:
    """Nombre original sin rutas ni caracteres raros, solo para mostrarlo al administrador."""
    base = os.path.basename((name or '').replace('\\', '/')) or 'archivo'
    return re.sub(r'[^\w.\- ()]', '_', base)[:MAX_NAME]


def validate_upload(upload) -> tuple[str, str]:
    """Devuelve (tipo de evidencia, tipo MIME). Lanza DomainError si el archivo no sirve."""
    name = safe_name(upload.name)
    ext = os.path.splitext(name)[1].lower()
    size = upload.size or 0
    if size == 0:
        raise DomainError('FILE_EMPTY', f'El archivo «{name}» está vacío.')
    head = upload.read(12)
    upload.seek(0)
    found = sniff(head)
    if found is None or EXTENSIONS.get(ext) != found:
        raise DomainError('FILE_TYPE', f'«{name}» no es una foto JPG, PNG o WEBP, ni un PDF.')
    is_photo = found in PHOTO_TYPES
    limit = MAX_PHOTO_BYTES if is_photo else MAX_DOCUMENT_BYTES
    if size > limit:
        mb = limit // (1024 * 1024)
        raise DomainError('FILE_TOO_LARGE', f'«{name}» pesa más de {mb} MB.')
    return (PayoutEvidence.Kind.PHOTO if is_photo else PayoutEvidence.Kind.DOCUMENT), found


def validate_files(files: list) -> list[tuple]:
    """Revisa la lista completa: cantidad, tipo y tamaño de cada archivo, y al menos una foto."""
    if not files:
        raise DomainError('EVIDENCE_REQUIRED', 'Adjunta al menos una foto de la práctica.')
    if len(files) > MAX_FILES:
        raise DomainError('TOO_MANY_FILES', f'Puedes adjuntar hasta {MAX_FILES} archivos.')
    checked = [(f, *validate_upload(f)) for f in files]
    if not any(kind == PayoutEvidence.Kind.PHOTO for _, kind, _ in checked):
        raise DomainError('PHOTO_REQUIRED', 'Adjunta al menos una foto de la práctica (JPG, PNG o WEBP).')
    return checked


def validate_summary(summary) -> str:
    text = (summary or '').strip() if isinstance(summary, str) else ''
    if len(text) < SUMMARY_MIN:
        raise DomainError('SUMMARY_TOO_SHORT', f'Describe la práctica con al menos {SUMMARY_MIN} caracteres.')
    if len(text) > SUMMARY_MAX:
        raise DomainError('SUMMARY_TOO_LONG', f'La descripción puede tener hasta {SUMMARY_MAX} caracteres.')
    return text
