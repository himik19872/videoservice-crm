from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0118_masterfuelrecord'),
    ]

    operations = [
        migrations.AddField(
            model_name='master',
            name='has_vehicle',
            field=models.BooleanField(
                default=True,
                help_text='Выключено — топливо не оплачивается, одометр в смене не требуется',
                verbose_name='Есть автомобиль',
            ),
        ),
    ]
