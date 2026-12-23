from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main', '0116_master_mileage_all_time'),
    ]

    operations = [
        migrations.CreateModel(
            name='MCContract',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=300, verbose_name='Предмет договора')),
                ('service_type', models.CharField(
                    choices=[('intercom', 'Домофон'), ('video', 'Видеонаблюдение'),
                             ('gate', 'Автоматика (ворота/шлагбаум)'), ('other', 'Другое')],
                    default='intercom', max_length=20, verbose_name='Услуга')),
                ('number', models.CharField(blank=True, max_length=100, verbose_name='Номер договора')),
                ('signed_at', models.DateField(blank=True, null=True, verbose_name='Дата договора')),
                ('monthly_amount', models.DecimalField(decimal_places=2, default=0, max_digits=12, verbose_name='Начисление в месяц (₽)')),
                ('file', models.FileField(blank=True, null=True, upload_to='mc_contracts/', verbose_name='Скан договора')),
                ('notes', models.TextField(blank=True, verbose_name='Примечания')),
                ('is_active', models.BooleanField(default=True, verbose_name='Действует')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Создан')),
                ('management_company', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name='contracts',
                    to='main.managementcompany', verbose_name='УК / ТСЖ')),
            ],
            options={
                'verbose_name': 'Договор УК',
                'verbose_name_plural': 'Договоры УК',
                'ordering': ['-is_active', 'title'],
            },
        ),
        migrations.AddField(
            model_name='mcpayment',
            name='contract',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='payments', to='main.mccontract', verbose_name='Договор'),
        ),
        migrations.AddField(
            model_name='mcpayment',
            name='paid_at',
            field=models.DateField(blank=True, null=True, verbose_name='Дата оплаты'),
        ),
        migrations.AddField(
            model_name='mcpayment',
            name='payment_method',
            field=models.CharField(
                choices=[('bank', 'Банковский перевод'), ('cash', 'Наличные'), ('other', 'Другое')],
                default='bank', max_length=20, verbose_name='Способ оплаты'),
        ),
        migrations.AddField(
            model_name='mcpayment',
            name='document_number',
            field=models.CharField(blank=True, max_length=100, verbose_name='№ платёжного поручения'),
        ),
        migrations.AddField(
            model_name='mcpayment',
            name='created_by',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='mc_payments_created', to=settings.AUTH_USER_MODEL,
                verbose_name='Внёс'),
        ),
        migrations.AlterUniqueTogether(
            name='mcpayment',
            unique_together=set(),
        ),
    ]
