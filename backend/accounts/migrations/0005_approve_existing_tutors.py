from django.db import migrations


def approve_existing(apps, schema_editor):
    """Los perfiles que ya existían se aprueban: no se les quita lo que ya tenían publicado."""
    TutorProfile = apps.get_model('accounts', 'TutorProfile')
    TutorProfile.objects.filter(approval_status='PENDING').update(approval_status='APPROVED')


class Migration(migrations.Migration):
    dependencies = [('accounts', '0004_admin_local_tutor_approval_audit')]
    # Al volver atrás no hay nada que deshacer: el estado simplemente deja de existir.
    operations = [migrations.RunPython(approve_existing, migrations.RunPython.noop)]
