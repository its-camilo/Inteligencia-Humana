import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Un pago apunta a su publicación desde el inicio: el cupo ya no se aparta antes de pagar."""

    dependencies = [
        ('tutoring', '0003_reservations_awaiting_payment'),
        ('payments', '0006_convert_unpaid_legacy_sessions'),
    ]

    operations = [
        migrations.AddField(
            model_name='payment',
            name='post',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name='payments', to='tutoring.post'),
        ),
        migrations.AddIndex(
            model_name='payment',
            index=models.Index(fields=['post', 'payer'], name='payments_pa_post_id_126349_idx'),
        ),
    ]
