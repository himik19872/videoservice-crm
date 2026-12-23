from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0114_workshift_auto_closed'),
    ]

    operations = [
        migrations.AddField(
            model_name='master',
            name='work_days',
            field=models.CharField(
                blank=True, default='', max_length=20,
                help_text='Например: 1,2,3,4,5. Пусто — по графику из настроек',
                verbose_name='Рабочие дни мастера (1=Пн … 7=Вс)',
            ),
        ),
        migrations.AddField(
            model_name='master',
            name='work_start',
            field=models.CharField(blank=True, default='', max_length=5, verbose_name='Начало работы мастера (ЧЧ:ММ)'),
        ),
        migrations.AddField(
            model_name='master',
            name='work_end',
            field=models.CharField(blank=True, default='', max_length=5, verbose_name='Конец работы мастера (ЧЧ:ММ)'),
        ),
    ]
