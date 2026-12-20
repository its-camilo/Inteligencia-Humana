from django.db import migrations, models
from django.db.models import F


def copy_legacy_amounts(apps, schema_editor):
    """Solicitudes anteriores al reparto 70/30: el tutor recibe lo cobrado completo, como se acordó al pedirlas."""
    PayoutRequest = apps.get_model('payments', 'PayoutRequest')
    PayoutRequest.objects.update(tutor_amount=F('amount'))


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0008_payoutrequest_wompi_dispersion'),
    ]

    operations = [
        migrations.AddField(
            model_name='payoutrequest',
            name='tutor_amount',
            field=models.PositiveIntegerField(
                default=0,
                help_text='Pesos COP que recibe el tutor: 70 % de lo cobrado, redondeado hacia abajo.'),
            preserve_default=False,
        ),
        migrations.RunPython(copy_legacy_amounts, migrations.RunPython.noop),
    ]
