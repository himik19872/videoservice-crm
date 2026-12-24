from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0119_master_has_vehicle'),
    ]

    operations = [
        migrations.AddField(
            model_name='client',
            name='erc_debt_paid_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Долг ЕРЦ отмечен оплаченным'),
        ),
        migrations.AddField(
            model_name='client',
            name='erc_debt_paid_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='erc_debt_paid_marks', to='auth.user', verbose_name='Кто отметил оплату долга'),
        ),
        migrations.AddField(
            model_name='client',
            name='erc_debt_paid_amount',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, verbose_name='Сумма оплаченного долга'),
        ),
        migrations.AddField(
            model_name='client',
            name='erc_debt_paid_comment',
            field=models.TextField(blank=True, default='', verbose_name='Комментарий об оплате долга'),
        ),
        migrations.CreateModel(
            name='EntranceSystem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('system_type', models.CharField(choices=[('intercom', 'Домофон'), ('cctv', 'Видеонаблюдение'), ('access_control', 'СКУД'), ('dispatch', 'Диспетчеризация'), ('auskue', 'АУСКУЭ'), ('gate', 'Ворота'), ('barrier', 'Шлагбаум'), ('fire_alarm', 'Пожарная сигнализация'), ('elevator_dispatch', 'Диспетчеризация лифтов'), ('other', 'Другое')], max_length=30, verbose_name='Тип системы')),
                ('monthly_amount', models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name='Сумма в месяц с подъезда')),
                ('notes', models.TextField(blank=True, default='', verbose_name='Примечания')),
                ('is_active', models.BooleanField(default=True, verbose_name='Активна')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Создана')),
                ('entrance', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='systems', to='main.buildingentrance', verbose_name='Подъезд')),
                ('tariff', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to='main.tariff', verbose_name='Тариф')),
            ],
            options={
                'verbose_name': 'Система подъезда',
                'verbose_name_plural': 'Системы подъездов',
                'ordering': ['entrance', 'system_type'],
                'unique_together': {('entrance', 'system_type')},
            },
        ),
    ]
