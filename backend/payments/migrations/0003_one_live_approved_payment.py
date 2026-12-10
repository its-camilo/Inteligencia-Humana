from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('payments', '0002_flag_duplicate_approved_payments')]
    operations = [
        migrations.AddConstraint(
            model_name='payment',
            constraint=models.UniqueConstraint(
                condition=models.Q(('refund_status', 'NONE'), ('status', 'APPROVED')),
                fields=('session', 'payer'), name='one_live_approved_payment'),
        ),
    ]
