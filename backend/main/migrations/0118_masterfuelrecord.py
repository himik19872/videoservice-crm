from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main', '0117_mccontracts'),
    ]

    operations = [
        migrations.CreateModel(
            name='MasterFuelRecord',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('filled_at', models.DateField(db_index=True, verbose_name='Дата заправки')),
                ('liters', models.DecimalField(decimal_places=2, max_digits=8, verbose_name='Литров')),
                ('fuel_type', models.CharField(choices=[('ai92', 'Бензин АИ-92'), ('ai95', 'Бензин АИ-95'), ('ai98', 'Бензин АИ-98'), ('dt', 'Дизель'), ('gas', 'Газ'), ('electric', 'Электро')], default='ai95', max_length=10, verbose_name='Тип топлива')),
                ('price_per_liter', models.DecimalField(decimal_places=2, default=0, max_digits=8, verbose_name='Цена за литр (₽)')),
                ('total_cost', models.DecimalField(decimal_places=2, default=0, max_digits=12, verbose_name='Сумма (₽)')),
                ('odometer', models.PositiveIntegerField(blank=True, null=True, verbose_name='Показание одометра (км)')),
                ('station', models.CharField(blank=True, default='', max_length=200, verbose_name='АЗС')),
                ('notes', models.TextField(blank=True, default='', verbose_name='Примечание')),
                ('source', models.CharField(choices=[('web', 'Веб-интерфейс'), ('app', 'Приложение мастера')], default='web', max_length=10, verbose_name='Источник')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Создана')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='fuel_records_created', to=settings.AUTH_USER_MODEL, verbose_name='Внёс')),
                ('master', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='fuel_records', to='main.master', verbose_name='Мастер')),
            ],
            options={
                'verbose_name': 'Заправка мастера',
                'verbose_name_plural': 'Заправки мастеров',
                'ordering': ['-filled_at', '-id'],
            },
        ),
    ]
