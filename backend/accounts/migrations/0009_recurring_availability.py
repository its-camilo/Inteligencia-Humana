"""Disponibilidad recurrente: de fecha concreta a día de la semana + hora.

Cada franja existente se convierte a su equivalente semanal (día y horas en hora de Bogotá).
Franjas repetidas en el mismo día y hora se fusionan. Una franja que cruza medianoche se
recorta hasta las 23:59, porque una franja semanal no puede cruzar el día.

No tiene retorno automático: la fecha concreta de cada franja se pierde al convertirla.
"""
from django.db import migrations, models
from django.db.models import Q, F
from django.utils import timezone


def to_weekly(apps, schema_editor):
    AvailabilitySlot = apps.get_model('accounts', 'AvailabilitySlot')
    seen = set()
    duplicates = []
    for slot in AvailabilitySlot.objects.order_by('id'):
        start = timezone.localtime(slot.starts_at)
        end = timezone.localtime(slot.ends_at)
        slot.weekday = start.weekday()
        slot.start_time = start.time()
        slot.end_time = end.time() if end.date() == start.date() else start.time().replace(hour=23, minute=59)
        if slot.end_time <= slot.start_time:
            slot.end_time = start.time().replace(hour=23, minute=59)
        key = (slot.tutor_profile_id, slot.weekday, slot.start_time, slot.end_time)
        if key in seen:
            duplicates.append(slot.pk)
            continue
        seen.add(key)
        slot.save(update_fields=['weekday', 'start_time', 'end_time'])
    AvailabilitySlot.objects.filter(pk__in=duplicates).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0008_alter_adminauditlog_action'),
    ]

    operations = [
        migrations.RemoveConstraint(model_name='availabilityslot', name='slot_end_after_start'),
        migrations.AddField(
            model_name='availabilityslot', name='weekday',
            field=models.PositiveSmallIntegerField(
                blank=True, null=True,
                choices=[(0, 'Lunes'), (1, 'Martes'), (2, 'Miércoles'), (3, 'Jueves'), (4, 'Viernes'),
                         (5, 'Sábado'), (6, 'Domingo')],
                help_text='0 = lunes ... 6 = domingo. Vacío = todos los días.')),
        migrations.AddField(model_name='availabilityslot', name='start_time',
                            field=models.TimeField(null=True)),
        migrations.AddField(model_name='availabilityslot', name='end_time',
                            field=models.TimeField(null=True)),
        migrations.RunPython(to_weekly, migrations.RunPython.noop),
        migrations.RemoveField(model_name='availabilityslot', name='starts_at'),
        migrations.RemoveField(model_name='availabilityslot', name='ends_at'),
        migrations.AlterField(model_name='availabilityslot', name='start_time',
                              field=models.TimeField()),
        migrations.AlterField(model_name='availabilityslot', name='end_time',
                              field=models.TimeField()),
        migrations.AlterModelOptions(
            name='availabilityslot',
            options={'ordering': ['weekday', 'start_time'],
                     'verbose_name': 'franja de disponibilidad',
                     'verbose_name_plural': 'franjas de disponibilidad'}),
        migrations.AddConstraint(
            model_name='availabilityslot',
            constraint=models.CheckConstraint(condition=Q(end_time__gt=F('start_time')),
                                              name='slot_end_after_start')),
    ]
