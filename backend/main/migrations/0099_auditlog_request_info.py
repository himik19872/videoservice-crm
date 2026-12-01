"""
Миграция: в журнал аудита добавлены URL, HTTP-метод и браузер клиента.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0098_order_sla_escalated'),
    ]

    operations = [
        migrations.AddField(
            model_name='auditlog',
            name='path',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='URL запроса'),
        ),
        migrations.AddField(
            model_name='auditlog',
            name='method',
            field=models.CharField(blank=True, default='', max_length=10, verbose_name='HTTP-метод'),
        ),
        migrations.AddField(
            model_name='auditlog',
            name='user_agent',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='Браузер/клиент'),
        ),
    ]
