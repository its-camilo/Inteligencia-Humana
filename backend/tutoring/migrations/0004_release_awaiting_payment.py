"""Quita el apartado de cupo: las reservas que esperaban pago se liberan sin confirmarse.

Antes, al tomar un cupo con precio, el cupo quedaba en AWAITING_PAYMENT con un plazo de 30 minutos.
Ahora el cupo solo se confirma cuando Wompi aprueba el pago. Por eso, para cada reserva legada:

- Oferta: la postulación pasa a RELEASED (no ocupa cupo). Un pago pendiente de esa persona deja de
  apuntar a la postulación y a la publicación, así que si Wompi lo aprueba después se confirma con las
  reglas nuevas (revisando cupo y horario en ese momento), o se devuelve.
- Solicitud (abierta o directa): el tutor vuelve a PENDING. Sigue siendo quien la pidió o quien aceptó,
  y el pago pendiente se queda unido a esa postulación.

No se crea ni se agenda ninguna tutoría. Es idempotente: al terminar no quedan reservas AWAITING_PAYMENT.
No hay reversa: restaurar un cupo apartado no tendría sentido sin el plazo que se eliminó.
"""
from django.db import migrations, models

AWAITING, PENDING, RELEASED = 'AWAITING_PAYMENT', 'PENDING', 'RELEASED'
OFFER = 'OFFER'


def release_legacy_holds(apps, schema_editor):
    Post = apps.get_model('tutoring', 'Post')
    Response = apps.get_model('tutoring', 'PostResponse')
    Payment = apps.get_model('payments', 'Payment')

    # Pagos anteriores a la columna `post`: se les pone la publicación de su tutoría o de su postulación.
    for payment in Payment.objects.filter(post__isnull=True).select_related('session', 'response'):
        if payment.session_id is not None:
            payment.post_id = payment.session.post_id
        elif payment.response_id is not None:
            payment.post_id = payment.response.post_id
        else:
            continue
        payment.save(update_fields=['post'])

    for response in Response.objects.select_related('post').filter(status=AWAITING):
        post = Post.objects.get(pk=response.post_id)
        if post.type == OFFER:
            Payment.objects.filter(response_id=response.pk, session__isnull=True).update(response=None)
            response.status = RELEASED
        else:
            response.status = PENDING
        response.payment_due_at = None
        response.responded_at = None if response.status == PENDING else response.responded_at
        response.save(update_fields=['status', 'payment_due_at', 'responded_at'])


class Migration(migrations.Migration):

    dependencies = [
        ('tutoring', '0003_reservations_awaiting_payment'),
        ('payments', '0007_payment_post'),
    ]

    operations = [
        migrations.RunPython(release_legacy_holds, migrations.RunPython.noop),
        migrations.RemoveField(model_name='postresponse', name='payment_due_at'),
        migrations.AlterField(
            model_name='postresponse',
            name='status',
            field=models.CharField(choices=[('PENDING', 'Pendiente'), ('ACCEPTED', 'Aceptada'),
                                            ('REJECTED', 'No elegida'), ('WITHDRAWN', 'Retirada'),
                                            ('RELEASED', 'Liberada')], default='PENDING', max_length=16),
        ),
    ]
