"""
Миграция: причина просрочки + отметка об отправленном напоминании о сроке.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0096_order_sla_and_created_by'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='late_reason',
            field=models.TextField(blank=True, default='', verbose_name='Причина просрочки'),
        ),
        migrations.AddField(
            model_name='order',
            name='sla_reminder_sent_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Напоминание о сроке отправлено'),
        ),
    ]
