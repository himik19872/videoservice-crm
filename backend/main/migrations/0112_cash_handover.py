"""
Миграция: сдача кассы — кассир передаёт наличные генеральному директору (РКО).
"""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main', '0111_cash_register'),
    ]

    operations = [
        migrations.CreateModel(
            name='CashHandover',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.CharField(max_length=40, unique=True, verbose_name='Номер РКО')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='Сумма')),
                ('recipient_name', models.CharField(blank=True, max_length=255, verbose_name='Кому выдано')),
                ('basis', models.CharField(blank=True, max_length=500, verbose_name='Основание')),
                ('notes', models.TextField(blank=True, verbose_name='Примечания')),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Дата')),
                ('handed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                related_name='cash_handovers', to=settings.AUTH_USER_MODEL,
                                                verbose_name='Сдал (кассир)')),
                ('received_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name='cash_received_handovers', to=settings.AUTH_USER_MODEL,
                                                  verbose_name='Получатель')),
            ],
            options={
                'verbose_name': 'Сдача кассы',
                'verbose_name_plural': 'Сдачи кассы',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddField(
            model_name='cashreceipt',
            name='handover',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='receipts', to='main.cashhandover',
                                    verbose_name='Сдача кассы'),
        ),
    ]
