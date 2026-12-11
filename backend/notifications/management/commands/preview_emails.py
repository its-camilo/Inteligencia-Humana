"""Escribe vistas previas HTML de todos los correos automáticos.

Uso:
  python manage.py preview_emails
  python manage.py preview_emails --output-dir /ruta/salida
"""
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from config import testing
from notifications import messages
from notifications.models import Notification
from payments import payout_messages
from payments.models import PayoutRequest
from tutoring.models import Post

K = Notification.Kind
P = PayoutRequest.Status


class Command(BaseCommand):
    help = 'Genera archivos HTML de vista previa para cada tipo de correo automático.'

    def add_arguments(self, parser):
        parser.add_argument('--output-dir', default='email-previews',
                            help='Carpeta de salida (relativa al directorio backend o absoluta).')

    def handle(self, *args, **options):
        base = Path(options['output_dir'])
        if not base.is_absolute():
            base = Path(settings.BASE_DIR) / base
        base.mkdir(parents=True, exist_ok=True)
        written: list[str] = []

        tutor = testing.tutor('preview.tutor@unal.edu.co', name='Camilo Tutor')
        learner = testing.account('preview.learner@unal.edu.co', 'Camilo Aprendiz')
        session = testing.scheduled_session(tutor, learner, days=2, hour=16)
        post = session.post
        post.title = 'Cálculo integral'
        post.save(update_fields=['title'])

        for kind in (K.CONFIRMATION, K.REMINDER_24H, K.REMINDER_1H, K.CANCELLED, K.RESCHEDULED):
            n = Notification.objects.filter(session=session, kind=kind, recipient=learner).first()
            payload: dict = {}
            if kind == K.RESCHEDULED:
                old = post.starts_at
                payload = {'old_starts_at': (old - timedelta(hours=2)).isoformat(),
                           'old_ends_at': (old - timedelta(hours=1)).isoformat()}
            if n is None:
                n = Notification(session=session, kind=kind, recipient=learner, to_email=learner.email,
                                 starts_at=post.starts_at, send_at=timezone.now(), payload=payload)
            elif payload:
                n.payload = payload
            _, text, html = messages.render(n)
            slug = kind.lower()
            (base / f'tutoring-{slug}.txt').write_text(text, encoding='utf-8')
            (base / f'tutoring-{slug}.html').write_text(html, encoding='utf-8')
            written.extend([f'tutoring-{slug}.txt', f'tutoring-{slug}.html'])

        from tutoring import services as tutoring_services

        in_person_post = testing.offer(tutor, days=5, modality=Post.Modality.IN_PERSON, place='Biblioteca Central, sala 2')
        in_person_post.title = 'Física I'
        in_person_post.save(update_fields=['title'])
        tutoring_services.respond(learner, in_person_post.pk, '')
        group = in_person_post.sessions.get()
        n_place = Notification(session=group, kind=K.CONFIRMATION, recipient=learner, to_email=learner.email,
                               starts_at=in_person_post.starts_at, send_at=timezone.now())
        _, text_p, html_p = messages.render(n_place)
        (base / 'tutoring-in-person.txt').write_text(text_p, encoding='utf-8')
        (base / 'tutoring-in-person.html').write_text(html_p, encoding='utf-8')
        written.extend(['tutoring-in-person.txt', 'tutoring-in-person.html'])

        payout_session = session
        base_payout = PayoutRequest(session=payout_session, tutor=tutor, amount=50000, status=P.SENT,
                                    transfer_reference='NEQUI-0001', sent_on=timezone.now().date(),
                                    rejection_reason='')
        for status in (P.PENDING_OPINIONS, P.IN_REVIEW, P.APPROVED, P.REJECTED, P.SENT):
            payout = base_payout
            if status == P.REJECTED:
                payout = PayoutRequest(session=payout_session, tutor=tutor, amount=50000, status=status,
                                       rejection_reason='Las fotos no muestran la práctica.')
            msg = payout_messages.for_tutor(payout, status, pending_opinions=2 if status == P.PENDING_OPINIONS else 0)
            slug = status.lower()
            (base / f'payout-{slug}.txt').write_text(msg.text, encoding='utf-8')
            (base / f'payout-{slug}.html').write_text(msg.html, encoding='utf-8')
            written.extend([f'payout-{slug}.txt', f'payout-{slug}.html'])

        op_msg = payout_messages.opinion_request(base_payout, learner)
        (base / 'payout-opinion-request.txt').write_text(op_msg.text, encoding='utf-8')
        (base / 'payout-opinion-request.html').write_text(op_msg.html, encoding='utf-8')
        written.extend(['payout-opinion-request.txt', 'payout-opinion-request.html'])

        self.stdout.write(self.style.SUCCESS(f'Vistas previas en {base} ({len(written)} archivos):'))
        for name in sorted(written):
            self.stdout.write(f'  {name}')