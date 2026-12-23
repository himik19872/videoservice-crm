from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0113_workshift_odometer'),
    ]

    operations = [
        migrations.AddField(
            model_name='workshift',
            name='auto_closed',
            field=models.BooleanField(default=False, verbose_name='Закрыта автоматически'),
        ),
        migrations.AddField(
            model_name='workshift',
            name='auto_closed_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Когда закрыта автоматически'),
        ),
        migrations.AddField(
            model_name='userprofile',
            name='last_shift_reminder_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Напоминание об открытии смены отправлено'),
        ),
    ]
