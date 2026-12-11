from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('tutoring', '0005_cancelled_at'),
    ]

    operations = [
        migrations.AddField(
            model_name='tutoringsession',
            name='cancelled_by',
            field=models.ForeignKey(blank=True, help_text='Quién canceló la tutoría (si se sabe).',
                                    null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='+', to=settings.AUTH_USER_MODEL),
        ),
    ]