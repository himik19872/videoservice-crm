"""
Миграция: отметка об отправленной эскалации по просроченной заявке.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0097_order_late_reason'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='sla_escalated_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Эскалация отправлена'),
        ),
    ]
