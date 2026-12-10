"""Convierte las tutorías programadas sin pago en reservas que esperan pago (plazo de 30 min).

Origen: hasta el commit "Pago obligatorio para confirmar el cupo" se podía agendar una tutoría con precio
sin cobrar. Esas tutorías siguen como programadas, con calendario, chat y reprogramación, sin que nadie
haya pagado.

Qué hace, por cada tutoría programada, futura y con precio:
- Solo toca a los aprendices reales (cuentas que no son demo) que no tienen un pago aprobado vigente.
- Su cupo pasa a AWAITING_PAYMENT con plazo de 30 min desde la conversión (o hasta el inicio, si es antes).
  Desde ahí sigue el flujo normal: se paga desde "Pendientes de pago" o se libera al vencer.
- Quita a ese aprendiz de la tutoría. Si era una clase de varias personas, quienes ya pagaron conservan
  su tutoría. Si no queda ningún aprendiz, la tutoría pasa a CANCELLED sin participantes.
- Un pago pendiente de ese aprendiz en Wompi se une a su reserva, para que, si se aprueba, confirme el cupo.

Qué no toca:
- Tutorías pasadas, realizadas, canceladas o con precio 0.
- Datos demo y sintéticos: cuentas `demo.*`, publicaciones de autores demo y publicaciones sembradas de Camilo.

Es idempotente: después de correrla, esas tutorías ya no cumplen la condición, así que una segunda corrida
no cambia nada. No hay reversa automática: deshacerla exigiría reconstruir cada cupo, así que la reversa no
hace nada.

La lógica va aquí y no en `tutoring.services`: una migración debe seguir valiendo aunque el código de la app
cambie después. Por eso usa los modelos históricos (`apps.get_model`).
"""
from datetime import timedelta

from django.db import migrations, transaction
from django.utils import timezone

from tutoring.demo_data import CAMILO_SEED_TITLES

HOLD = timedelta(minutes=30)  # igual que tutoring.services.RESERVATION_TTL
DEMO_PREFIX = 'demo.'
SCHEDULED, CANCELLED = 'SCHEDULED', 'CANCELLED'
OFFER, REQUEST = 'OFFER', 'REQUEST'
LEARNER, TUTOR = 'LEARNER', 'TUTOR'
ACCEPTED, AWAITING, PENDING = 'ACCEPTED', 'AWAITING_PAYMENT', 'PENDING'
OPEN, FULL = 'OPEN', 'FULL'
APPROVED, REFUND_NONE = 'APPROVED', 'NONE'


def _is_real(account) -> bool:
    return not account.email.lower().startswith(DEMO_PREFIX)


def _has_live_payment(Payment, session, account_id) -> bool:
    return Payment.objects.filter(session=session, payer_id=account_id, status=APPROVED,
                                  refund_status=REFUND_NONE).exists()


def _hold_response(Response, post, responder_id, now):
    """La postulación aceptada de esa persona, puesta en espera de pago. Si no existe, se crea."""
    response = Response.objects.filter(post=post, responder_id=responder_id, status=ACCEPTED).first()
    due = min(now + HOLD, post.starts_at)
    if response is None:
        return Response.objects.create(post=post, responder_id=responder_id, status=AWAITING,
                                       payment_due_at=due, responded_at=now)
    response.status = AWAITING
    response.payment_due_at = due
    response.responded_at = now
    response.save(update_fields=['status', 'payment_due_at', 'responded_at'])
    return response


def convert_unpaid_sessions(apps, now=None) -> int:
    """Devuelve cuántos aprendices pasaron a reserva. Recibe `apps` para poder llamarla desde pruebas."""
    now = now or timezone.now()
    Account = apps.get_model('accounts', 'Account')
    Post = apps.get_model('tutoring', 'Post')
    Session = apps.get_model('tutoring', 'TutoringSession')
    Participant = apps.get_model('tutoring', 'SessionParticipant')
    Response = apps.get_model('tutoring', 'PostResponse')
    Payment = apps.get_model('payments', 'Payment')

    candidates = list(Session.objects.filter(status=SCHEDULED, post__price__gt=0, post__starts_at__gt=now)
                      .values_list('pk', flat=True))
    converted = 0
    for session_id in candidates:
        with transaction.atomic():
            # Orden de bloqueo igual que en la app: primero la publicación, luego la tutoría.
            session = Session.objects.get(pk=session_id)
            post = Post.objects.select_for_update().get(pk=session.post_id)
            session = Session.objects.select_for_update().get(pk=session_id)
            if session.status != SCHEDULED or post.starts_at <= now:
                continue  # ya convertida o ya en curso: no se vuelve a tocar
            author = Account.objects.get(pk=post.author_id)
            if author.email.lower().startswith(DEMO_PREFIX) or post.title in CAMILO_SEED_TITLES:
                continue  # datos sintéticos

            participants = list(Participant.objects.filter(session=session).select_related('account'))
            tutor = next((p for p in participants if p.role == TUTOR), None)
            unpaid = [p for p in participants if p.role == LEARNER and _is_real(p.account)
                      and not _has_live_payment(Payment, session, p.account_id)]
            if not unpaid:
                continue
            if post.type == REQUEST and tutor is None:
                continue  # dato incompleto: no hay a quién devolverle la reserva; se deja como está

            for learner in unpaid:
                # En una oferta la postulación es de quien aprende; en una solicitud, de quien enseña.
                responder_id = learner.account_id if post.type == OFFER else tutor.account_id
                response = _hold_response(Response, post, responder_id, now)
                # Un pago que quedó pendiente en Wompi pasa a la reserva: si se aprueba, confirma el cupo.
                Payment.objects.filter(session=session, payer_id=learner.account_id, status=PENDING).update(
                    session=None, response=response)
                Participant.objects.filter(pk=learner.pk).delete()
                converted += 1

            if not Participant.objects.filter(session=session, role=LEARNER).exists():
                Participant.objects.filter(session=session).delete()
                Session.objects.filter(pk=session.pk).update(status=CANCELLED)
            if post.status == FULL:
                post.status = OPEN  # el cupo lo ocupan reservas que se liberan solas al vencer
                post.save(update_fields=['status'])
    return converted


def forwards(apps, schema_editor):
    convert_unpaid_sessions(apps)


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0008_alter_adminauditlog_action'),
        ('tutoring', '0003_reservations_awaiting_payment'),
        ('payments', '0005_payment_reservation'),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
