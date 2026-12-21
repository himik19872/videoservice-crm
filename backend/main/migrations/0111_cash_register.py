"""
Миграция: касса — приходные кассовые ордера (ПКО) и подтверждение поступлений.

* CashReceipt — приходный кассовый ордер
* Payment: cashier_confirmed / cashier_confirmed_at / cashier_confirmed_by / receipt
* MasterCashDebt: payment / receipt

Существующие оплаты помечаются как уже подтверждённые кассиром,
чтобы не засорять очередь кассы историческими данными.
"""

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def mark_old_payments_confirmed(apps, schema_editor):
    Payment = apps.get_model('main', 'Payment')
    Payment.objects.all().update(cashier_confirmed=True)


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main', '0110_buildingduplicateignore'),
    ]

    operations = [
        migrations.CreateModel(
            name='CashReceipt',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.CharField(max_length=40, unique=True, verbose_name='Номер')),
                ('kind', models.CharField(choices=[('cash_master', 'Принято от мастера (наличные)'),
                                                   ('card', 'Поступление на карту / счёт'),
                                                   ('other', 'Прочее поступление')],
                                          default='cash_master', max_length=20, verbose_name='Вид')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='Сумма')),
                ('payer_name', models.CharField(blank=True, max_length=255, verbose_name='От кого принято')),
                ('basis', models.CharField(blank=True, max_length=500, verbose_name='Основание')),
                ('notes', models.TextField(blank=True, verbose_name='Примечания')),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Дата')),
                ('master', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                             related_name='cash_receipts', to='main.master',
                                             verbose_name='Мастер')),
                ('received_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name='cash_receipts', to=settings.AUTH_USER_MODEL,
                                                  verbose_name='Принял (кассир)')),
            ],
            options={
                'verbose_name': 'Приходный кассовый ордер',
                'verbose_name_plural': 'Приходные кассовые ордера',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddField(
            model_name='payment',
            name='cashier_confirmed',
            field=models.BooleanField(default=False, verbose_name='Подтверждено кассиром'),
        ),
        migrations.AddField(
            model_name='payment',
            name='cashier_confirmed_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Дата подтверждения кассиром'),
        ),
        migrations.AddField(
            model_name='payment',
            name='cashier_confirmed_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='confirmed_payments', to=settings.AUTH_USER_MODEL,
                                    verbose_name='Подтвердил кассир'),
        ),
        migrations.AddField(
            model_name='payment',
            name='receipt',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='payments', to='main.cashreceipt',
                                    verbose_name='Приходный ордер'),
        ),
        migrations.AddField(
            model_name='mastercashdebt',
            name='payment',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='cash_debts', to='main.payment',
                                    verbose_name='Платёж'),
        ),
        migrations.AddField(
            model_name='mastercashdebt',
            name='receipt',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='cash_debts', to='main.cashreceipt',
                                    verbose_name='Приходный ордер'),
        ),
        migrations.RunPython(mark_old_payments_confirmed, migrations.RunPython.noop),
    ]
