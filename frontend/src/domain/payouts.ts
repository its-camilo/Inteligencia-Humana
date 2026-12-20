/**
 * Reglas del pago manual a tutores que el front valida antes de enviar. Son las mismas del backend
 * (backend/payments/evidence.py y payouts.py): el servidor siempre decide, esto solo evita viajes inútiles.
 * Sin dependencias: lo usan la interfaz, el adaptador en memoria y los tests.
 */

export const PAYOUT_RULES = {
  summaryMin: 20,
  summaryMax: 1000,
  maxFiles: 8,
  photoMaxBytes: 5 * 1024 * 1024,
  documentMaxBytes: 10 * 1024 * 1024,
  reasonMin: 10,
  reasonMax: 300,
  referenceMin: 3,
  referenceMax: 80,
} as const;

/** Reparto de lo cobrado: el tutor recibe este porcentaje. Espejo de backend/payments/models.py (TUTOR_SHARE_PERCENT). */
export const TUTOR_SHARE_PERCENT = 70;

/** Lo que recibe el tutor de `collected` pesos cobrados, redondeado hacia abajo a pesos enteros. */
export const tutorShare = (collected: number): number => Math.floor((collected * TUTOR_SHARE_PERCENT) / 100);

export const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp'] as const;
export const PDF_TYPE = 'application/pdf';
/** Valor del atributo `accept` del selector de archivos. */
export const EVIDENCE_ACCEPT = '.jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf';

/** Lo que basta de un archivo para validarlo. Un `File` del navegador lo cumple. */
export interface EvidenceFile {
  name: string;
  size: number;
  type: string;
}

export const isPhoto = (file: EvidenceFile): boolean => (PHOTO_TYPES as readonly string[]).includes(file.type);

/** Primer problema de la lista de archivos, o null si está bien. El servidor revisa además la firma real del archivo. */
export function checkEvidenceFiles(files: EvidenceFile[]): string | null {
  if (files.length === 0) return 'Adjunta al menos una foto de la práctica.';
  if (files.length > PAYOUT_RULES.maxFiles) return `Puedes adjuntar hasta ${PAYOUT_RULES.maxFiles} archivos.`;
  for (const file of files) {
    if (!isPhoto(file) && file.type !== PDF_TYPE) return `«${file.name}» no es una foto JPG, PNG o WEBP, ni un PDF.`;
    if (file.size === 0) return `«${file.name}» está vacío.`;
    const limitMb = (isPhoto(file) ? PAYOUT_RULES.photoMaxBytes : PAYOUT_RULES.documentMaxBytes) / (1024 * 1024);
    if (file.size > limitMb * 1024 * 1024) return `«${file.name}» pesa más de ${limitMb} MB.`;
  }
  if (!files.some(isPhoto)) return 'Adjunta al menos una foto de la práctica (JPG, PNG o WEBP).';
  return null;
}

export function checkSummary(text: string): string | null {
  const n = text.trim().length;
  if (n < PAYOUT_RULES.summaryMin) return `Describe la práctica con al menos ${PAYOUT_RULES.summaryMin} caracteres.`;
  if (n > PAYOUT_RULES.summaryMax) return `La descripción puede tener hasta ${PAYOUT_RULES.summaryMax} caracteres.`;
  return null;
}

export function checkRejectReason(text: string): string | null {
  const n = text.trim().length;
  if (n < PAYOUT_RULES.reasonMin) return `Escribe el motivo del rechazo (mínimo ${PAYOUT_RULES.reasonMin} caracteres).`;
  if (n > PAYOUT_RULES.reasonMax) return `El motivo puede tener hasta ${PAYOUT_RULES.reasonMax} caracteres.`;
  return null;
}

export function checkReference(reference: string): string | null {
  const n = reference.trim().length;
  if (n < PAYOUT_RULES.referenceMin || n > PAYOUT_RULES.referenceMax) {
    return `Escribe la referencia de la transferencia (${PAYOUT_RULES.referenceMin} a ${PAYOUT_RULES.referenceMax} caracteres).`;
  }
  return null;
}

/** `sentOn` es AAAA-MM-DD; `today` es la fecha local del administrador en el mismo formato. */
export function checkSentOn(sentOn: string, today: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(sentOn)) return 'Indica la fecha en que se envió el pago.';
  if (sentOn > today) return 'La fecha de envío no puede ser futura.';
  return null;
}

export function checkTransfer(sentOn: string, reference: string, today: string): string | null {
  return checkReference(reference) ?? checkSentOn(sentOn, today);
}

/** Fecha local en formato AAAA-MM-DD (la del navegador, no la de UTC). */
export function localIsoDay(d: Date = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
