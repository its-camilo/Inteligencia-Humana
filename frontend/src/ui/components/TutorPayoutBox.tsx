import { useEffect, useId, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { useRepositories } from '@/application/RepositoriesContext';
import { useAction, useAsync } from '@/application/useAsync';
import type { PayoutRequestView, SessionView } from '@/domain/types';
import { EVIDENCE_ACCEPT, PAYOUT_RULES, TUTOR_SHARE_PERCENT, checkEvidenceFiles, checkSummary, isPhoto } from '@/domain/payouts';
import { Button, Notice } from './controls';
import { formatCOP } from '@/ui/lib/format';
import { formatIsoDay } from '@/ui/lib/payouts';
import s from './Payout.module.css';

/**
 * Pago de una tutoría realizada, desde el lado del tutor: pedirlo (descripción y evidencias) o ver en qué va.
 * La solicitud la revisa la administración; el tutor no puede editarla después de enviarla.
 */
export function TutorPayoutBox({ session }: { session: SessionView }) {
  const { payouts } = useRepositories();
  const view = useAsync(() => payouts.tutorView(session.id), [payouts, session.id]);
  const data = view.data;

  if (session.post.price <= 0 || session.status !== 'COMPLETED') return null;
  if (view.error) {
    return <p className={s.box}>No pudimos ver el estado del pago. <button type="button" className={s.link} onClick={view.reload}>Reintentar</button></p>;
  }
  if (!data) return <p className={s.box}>Revisando el pago…</p>;
  if (data.payout) return <PayoutStatusCard payout={data.payout} />;
  if (data.canRequest) return <PayoutRequestForm sessionId={session.id} payingLearners={data.payingLearners} onDone={view.reload} />;
  if (data.payingLearners === 0) return <p className={s.box}>Nadie ha pagado esta tutoría todavía. Podrás pedir tu pago cuando alguien pague.</p>;
  return null;
}

function PayoutStatusCard({ payout: p }: { payout: PayoutRequestView }) {
  return (
    <section className={s.box} data-status={p.status} aria-label="Solicitud de pago">
      <p className={s.status}><strong>Tu pago: {p.statusLabel}</strong></p>
      <p className={s.hint}>
        Monto cobrado a los aprendices: {formatCOP(p.amount)}. Recibes el {TUTOR_SHARE_PERCENT} %: {formatCOP(p.tutorAmount)}.
      </p>
      {p.status === 'PENDING_OPINIONS' ? (
        <p className={s.hint}>Revisaremos tu solicitud cuando dejen su opinión los {p.expectedCount} aprendices que pagaron ({p.receivedCount} ya la dejaron).</p>
      ) : null}
      {p.status === 'REJECTED' ? <Notice tone="error">Motivo: {p.rejectionReason}</Notice> : null}
      {p.status === 'SENT' ? (
        <p>Transferido el {formatIsoDay(p.sentOn!)}. Referencia: <strong>{p.transferReference}</strong>.</p>
      ) : null}
      <p className={s.hint}>Evidencias enviadas: {p.evidences.map((e) => e.originalName).join(', ')}.</p>
    </section>
  );
}

function PayoutRequestForm({ sessionId, payingLearners, onDone }: { sessionId: string; payingLearners: number; onDone(): void }) {
  const { payouts } = useRepositories();
  const send = useAction(payouts.request);
  const [summary, setSummary] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [touched, setTouched] = useState(false);
  const summaryId = useId();
  const fileId = useId();
  const summaryProblem = checkSummary(summary);
  const filesProblem = checkEvidenceFiles(files);

  const pick = (e: ChangeEvent<HTMLInputElement>) => setFiles(Array.from(e.target.files ?? []));
  const drop = (index: number) => setFiles((list) => list.filter((_, i) => i !== index));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (summaryProblem || filesProblem) return;
    const r = await send.run(sessionId, { summary, files });
    if (r.ok) onDone();
  };

  return (
    <form className={s.box} onSubmit={submit} noValidate aria-label="Pedir el pago de la tutoría">
      <p className={s.status}><strong>Pide tu pago</strong></p>
      <p className={s.hint}>
        Describe la práctica y adjunta fotos como evidencia. Cuando los {payingLearners} {payingLearners === 1 ? 'aprendiz que pagó deje' : 'aprendices que pagaron dejen'} su opinión,
        la administración revisa la solicitud y te transfiere el {TUTOR_SHARE_PERCENT} % de lo cobrado.
      </p>
      <div className={s.form}>
        <div className={s.field}>
          <label className={s.label} htmlFor={summaryId}>Qué se hizo en la práctica</label>
          <textarea id={summaryId} className={s.input} rows={4} maxLength={PAYOUT_RULES.summaryMax} value={summary}
            aria-invalid={touched && !!summaryProblem} onChange={(e) => setSummary(e.target.value)} />
          <p className={s.hint}>Entre {PAYOUT_RULES.summaryMin} y {PAYOUT_RULES.summaryMax} caracteres.</p>
          {touched && summaryProblem ? <p role="alert" className={s.alert}>{summaryProblem}</p> : null}
        </div>

        <div className={s.field}>
          <label className={s.label} htmlFor={fileId}>Fotos o PDF de la práctica</label>
          <input id={fileId} className={s.input} type="file" multiple accept={EVIDENCE_ACCEPT} onChange={pick}
            aria-describedby={`${fileId}-hint`} aria-invalid={touched && !!filesProblem} />
          <p id={`${fileId}-hint`} className={s.hint}>
            Hasta {PAYOUT_RULES.maxFiles} archivos. Al menos una foto (JPG, PNG o WEBP, de {PAYOUT_RULES.photoMaxBytes / (1024 * 1024)} MB como máximo)
            y, si quieres, un PDF de hasta {PAYOUT_RULES.documentMaxBytes / (1024 * 1024)} MB.
          </p>
          {touched && filesProblem ? <p role="alert" className={s.alert}>{filesProblem}</p> : null}
        </div>

        {files.length > 0 ? <SelectedFiles files={files} onRemove={drop} /> : null}
      </div>

      {send.error ? <Notice tone="error">{send.error}</Notice> : null}
      <Button type="submit" tone="primary" size="small" disabled={send.pending}>
        {send.pending ? 'Enviando solicitud…' : 'Enviar solicitud de pago'}
      </Button>
    </form>
  );
}

/** Lado de la miniatura en píxeles (el CSS la muestra a 56 px; 112 px se ve nítida en pantallas de alta densidad). */
const THUMB_PX = 112;

/** Lista de archivos elegidos, con miniatura para las fotos. */
function SelectedFiles({ files, onRemove }: { files: File[]; onRemove(index: number): void }) {
  return (
    <ul className={s.list} aria-label="Archivos elegidos">
      {files.map((f, i) => (
        <li key={`${f.name}-${i}`} className={s.file}>
          {isPhoto(f) ? <PhotoThumb file={f} /> : <span className={s.tile} aria-hidden="true">PDF</span>}
          <span>
            <span className={s.name}>{f.name}</span>{' '}
            <span className={s.hint}>{Math.max(1, Math.round(f.size / 1024))} KB</span>
          </span>
          <button type="button" className={s.link} onClick={() => onRemove(i)} aria-label={`Quitar ${f.name}`}>Quitar</button>
        </li>
      ))}
    </ul>
  );
}

/**
 * Vista previa de una foto elegida. Se dibuja en un canvas con createImageBitmap, así que el archivo nunca llega
 * a un atributo `src` ni a una URL de objeto (CodeQL js/xss-through-dom). Solo se llama para archivos que ya
 * pasaron la lista blanca `isPhoto`; si el navegador no puede decodificarlo, se muestra la etiqueta «Foto».
 */
function PhotoThumb({ file }: { file: File }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    setFailed(false);
    const draw = async () => {
      const bitmap = await createImageBitmap(file);
      try {
        const ctx = canvasRef.current?.getContext('2d');
        if (!ctx || !current) return;
        // Recorte centrado que cubre todo el cuadro, como object-fit: cover.
        const scale = Math.max(THUMB_PX / bitmap.width, THUMB_PX / bitmap.height);
        const w = bitmap.width * scale;
        const h = bitmap.height * scale;
        ctx.drawImage(bitmap, (THUMB_PX - w) / 2, (THUMB_PX - h) / 2, w, h);
      } finally {
        bitmap.close();
      }
    };
    draw().catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [file]);

  if (failed) return <span className={s.tile} aria-hidden="true">Foto</span>;
  return <canvas ref={canvasRef} className={s.thumb} width={THUMB_PX} height={THUMB_PX} aria-hidden="true" />;
}
