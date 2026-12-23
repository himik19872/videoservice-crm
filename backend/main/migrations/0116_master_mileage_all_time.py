from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0115_master_work_schedule'),
    ]

    operations = [
        migrations.AddField(
            model_name='master',
            name='mileage_all_time',
            field=models.BooleanField(
                default=False,
                help_text='Включено — топливо считается по всему пробегу за день, выключено — только в рабочее время',
                verbose_name='Топливо от дома до дома (пробег за всё время)',
            ),
        ),
    ]
