"""Antes de impedir dos cobros vigentes por persona y tutoría, deja por reembolsar los repetidos que ya existan.

Se conserva el primer pago aprobado; los demás pasan a "por reembolsar" y aparecen en el panel de reembolsos.
"""
from django.db import migrations


def flag_duplicates(apps, schema_editor):
    Payment = apps.get_model('payments', 'Payment')
    seen = set()
    for p in Payment.objects.filter(status='APPROVED', refund_status='NONE').order_by('paid_at', 'id'):
        key = (p.session_id, p.payer_id)
        if key in seen:
            Payment.objects.filter(pk=p.pk).update(refund_status='PENDING')
        seen.add(key)


class Migration(migrations.Migration):
    dependencies = [('payments', '0001_initial')]
    operations = [migrations.RunPython(flag_duplicates, migrations.RunPython.noop)]
