from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0112_cash_handover'),
    ]

    operations = [
        migrations.AddField(
            model_name='workshift',
            name='odometer_start',
            field=models.FloatField(blank=True, null=True, verbose_name='Одометр на старте, км'),
        ),
        migrations.AddField(
            model_name='workshift',
            name='odometer_end',
            field=models.FloatField(blank=True, null=True, verbose_name='Одометр на финише, км'),
        ),
        migrations.AddField(
            model_name='workshift',
            name='odometer_km',
            field=models.FloatField(default=0, verbose_name='Пробег по одометру, км'),
        ),
        migrations.AddField(
            model_name='workshift',
            name='gps_km',
            field=models.FloatField(default=0, verbose_name='Пробег по GPS, км'),
        ),
        migrations.AddField(
            model_name='workshift',
            name='orders_postponed',
            field=models.PositiveIntegerField(default=0, verbose_name='Перенесено заявок'),
        ),
        migrations.AddField(
            model_name='workshift',
            name='orders_not_done',
            field=models.PositiveIntegerField(default=0, verbose_name='Не выполнено заявок'),
        ),
    ]
