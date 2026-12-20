import { test } from 'node:test';
import assert from 'node:assert/strict';
import { checkEvidenceFiles, checkRejectReason, checkSentOn, checkSummary, checkTransfer, isPhoto, localIsoDay, PAYOUT_RULES, TUTOR_SHARE_PERCENT, tutorShare } from './payouts.ts';

test('el tutor recibe el 70 % de lo cobrado, redondeado hacia abajo a pesos', () => {
  assert.equal(TUTOR_SHARE_PERCENT, 70);
  assert.equal(tutorShare(20000), 14000);
  assert.equal(tutorShare(50000), 35000);
  assert.equal(tutorShare(15000), 10500);
  assert.equal(tutorShare(14999), 10499); // 10.499,3
  assert.equal(tutorShare(15001), 10500); // 10.500,7
});

const photo = (size = 1000, name = 'practica.jpg') => ({ name, size, type: 'image/jpeg' });
const pdf = (size = 1000) => ({ name: 'guia.pdf', size, type: 'application/pdf' });
const MB = 1024 * 1024;

test('evidencias: al menos una foto, hasta 8 archivos, tipos y tamaños', () => {
  assert.equal(checkEvidenceFiles([photo()]), null);
  assert.equal(checkEvidenceFiles([pdf()]), 'Adjunta al menos una foto de la práctica (JPG, PNG o WEBP).');
  assert.match(checkEvidenceFiles([]) ?? '', /al menos una foto/);
  assert.match(checkEvidenceFiles(Array.from({ length: 9 }, () => photo())) ?? '', /hasta 8/);
  assert.equal(checkEvidenceFiles(Array.from({ length: PAYOUT_RULES.maxFiles }, () => photo())), null);
  assert.match(checkEvidenceFiles([{ name: 'virus.exe', size: 10, type: 'application/x-msdownload' }]) ?? '', /no es una foto/);
  assert.match(checkEvidenceFiles([photo(0)]) ?? '', /vacío/);
  assert.match(checkEvidenceFiles([photo(6 * MB)]) ?? '', /5 MB/);
  assert.match(checkEvidenceFiles([photo(), pdf(11 * MB)]) ?? '', /10 MB/);
  assert.equal(checkEvidenceFiles([photo(), pdf(9 * MB)]), null);
});

test('resumen de la práctica: entre 20 y 1000 caracteres, sin contar espacios de los extremos', () => {
  assert.match(checkSummary('muy corto') ?? '', /al menos 20/);
  assert.equal(checkSummary('   Repasamos derivadas con ejercicios.   '), null);
  assert.match(checkSummary('x'.repeat(1001)) ?? '', /hasta 1000/);
});

test('motivo de rechazo: entre 10 y 300 caracteres', () => {
  assert.match(checkRejectReason('corto') ?? '', /mínimo 10/);
  assert.equal(checkRejectReason('Faltan las fotos de la práctica.'), null);
  assert.match(checkRejectReason('x'.repeat(301)) ?? '', /hasta 300/);
});

test('transferencia: referencia obligatoria y fecha que no sea futura', () => {
  assert.match(checkTransfer('2026-12-09', 'ab', '2026-12-09') ?? '', /referencia/);
  assert.match(checkTransfer('', 'PSE-1', '2026-12-09') ?? '', /fecha/);
  assert.match(checkTransfer('2026-12-10', 'PSE-1', '2026-12-09') ?? '', /no puede ser futura/);
  assert.equal(checkTransfer('2026-12-09', 'PSE-55421', '2026-12-09'), null);
});

test('fecha de envío: AAAA-MM-DD válida y no futura', () => {
  assert.equal(checkSentOn('2026-12-09', '2026-12-09'), null);
  assert.match(checkSentOn('09/12/2026', '2026-12-09') ?? '', /Indica la fecha/);
  assert.match(checkSentOn('2026-12-10', '2026-12-09') ?? '', /futura/);
});

test('fecha local: formato AAAA-MM-DD con ceros a la izquierda', () => {
  assert.equal(localIsoDay(new Date(2026, 0, 5, 23, 30)), '2026-01-05');
});

test('fotos: solo JPG, PNG y WEBP pasan la lista blanca (SVG, GIF, HTML y PDF no)', () => {
  for (const type of ['image/jpeg', 'image/png', 'image/webp']) {
    assert.equal(isPhoto({ name: 'practica.bin', size: 10, type }), true, type);
  }
  for (const type of ['image/svg+xml', 'image/gif', 'text/html', 'application/pdf', 'application/octet-stream', '']) {
    assert.equal(isPhoto({ name: 'practica.png', size: 10, type }), false, type);
  }
  // Un SVG renombrado a .png conserva su tipo real: se rechaza como documento no permitido.
  assert.match(checkEvidenceFiles([{ name: 'practica.png', size: 10, type: 'image/svg+xml' }]) ?? '', /no es una foto/);
});
