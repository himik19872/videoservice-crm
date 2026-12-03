"""
Миграция: комментарий по клиенту + история его изменений.
"""

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main', '0100_cleanup_audit_log'),
    ]

    operations = [
        migrations.AddField(
            model_name='client',
            name='comment',
            field=models.TextField(blank=True, default='', verbose_name='Комментарий'),
        ),
        migrations.CreateModel(
            name='ClientCommentHistory',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('old_text', models.TextField(blank=True, default='', verbose_name='Было')),
                ('new_text', models.TextField(blank=True, default='', verbose_name='Стало')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Когда')),
                ('client', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name='comment_history',
                                             to='main.client', verbose_name='Клиент')),
                ('changed_by', models.ForeignKey(blank=True, null=True,
                                                 on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name='client_comment_changes',
                                                 to=settings.AUTH_USER_MODEL, verbose_name='Изменил')),
            ],
            options={
                'verbose_name': 'История комментария клиента',
                'verbose_name_plural': 'История комментариев клиентов',
                'ordering': ['-created_at'],
            },
        ),
    ]
