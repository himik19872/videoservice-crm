"""
Регламентные сроки заявок (SLA) + автор заявки.

Добавляет:
  • Order.created_by   — кто создал заявку (заполняется из истории)
  • Order.sla_due_at   — срок по регламенту (считается от даты создания)
  • SystemSettings.workday_start/workday_end/workdays/sla_*_hours

Заполнение существующих данных:
  • created_by — из первой записи истории с пустым old_status;
  • sla_due_at — пересчёт по рабочему графику (Пн–Сб 09:00–18:00).
"""

from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def _parse_time(value, fallback):
    try:
        parts = str(value).split(':')
        return time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except (ValueError, IndexError, TypeError):
        return fallback


def _parse_days(value):
    days = set()
    for part in str(value or '').split(','):
        part = part.strip()
        if part.isdigit() and 1 <= int(part) <= 7:
            days.add(int(part) - 1)
    return days or {0, 1, 2, 3, 4, 5}


def _add_working_hours(start_moment, hours, start, end, workdays):
    """Прибавляет рабочие часы, пропуская ночь и нерабочие дни."""
    from django.utils import timezone

    def next_start(moment):
        local = timezone.localtime(moment)
        for offset in range(0, 400):
            day = (local + timedelta(days=offset)).date()
            if day.weekday() not in workdays:
                continue
            day_begin = timezone.make_aware(datetime.combine(day, start))
            day_end = timezone.make_aware(datetime.combine(day, end))
            candidate = max(day_begin, local) if offset == 0 else day_begin
            if candidate < day_end:
                return candidate
        return local

    current = next_start(start_moment)
    remaining = float(hours)
    guard = 0
    while remaining > 0 and guard < 4000:
        guard += 1
        day_end = timezone.make_aware(datetime.combine(current.date(), end))
        available = (day_end - current).total_seconds() / 3600.0
        if available <= 0:
            current = next_start(day_end + timedelta(minutes=1))
            continue
        if available >= remaining:
            return current + timedelta(hours=remaining)
        remaining -= available
        current = next_start(day_end + timedelta(minutes=1))
    return current


def fill_sla_and_author(apps, schema_editor):
    Order = apps.get_model('main', 'Order')
    OrderHistory = apps.get_model('main', 'OrderHistory')
    SystemSettings = apps.get_model('main', 'SystemSettings')

    cfg = SystemSettings.objects.first()
    start = _parse_time(getattr(cfg, 'workday_start', '09:00'), time(9, 0)) if cfg else time(9, 0)
    end = _parse_time(getattr(cfg, 'workday_end', '18:00'), time(18, 0)) if cfg else time(18, 0)
    workdays = _parse_days(getattr(cfg, 'workdays', '1,2,3,4,5,6') if cfg else '1,2,3,4,5,6')
    hours_map = {
        'urgent': getattr(cfg, 'sla_urgent_hours', 4) if cfg else 4,
        'high': getattr(cfg, 'sla_high_hours', 9) if cfg else 9,
        'medium': getattr(cfg, 'sla_medium_hours', 27) if cfg else 27,
        'low': getattr(cfg, 'sla_low_hours', 63) if cfg else 63,
    }
    if end <= start:
        start, end = time(9, 0), time(18, 0)

    for order in Order.objects.all().iterator():
        update = {}

        # Автор заявки — из первой записи истории (создание)
        first = OrderHistory.objects.filter(order_id=order.pk, old_status='').order_by('changed_at').first()
        if first and first.changed_by_id:
            update['created_by_id'] = first.changed_by_id

        # Регламентный срок
        if order.created_at:
            hours = hours_map.get(order.priority or 'medium', hours_map['medium'])
            update['sla_due_at'] = _add_working_hours(order.created_at, hours, start, end, workdays)

        if update:
            Order.objects.filter(pk=order.pk).update(**update)


def drop_sla_and_author(apps, schema_editor):
    Order = apps.get_model('main', 'Order')
    Order.objects.update(created_by=None, sla_due_at=None)


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main', '0095_userprofile_photo'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='created_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='created_orders', to=settings.AUTH_USER_MODEL,
                                    verbose_name='Создал заявку'),
        ),
        migrations.AddField(
            model_name='order',
            name='sla_due_at',
            field=models.DateTimeField(blank=True, db_index=True, null=True, verbose_name='Срок по регламенту'),
        ),
        migrations.AddField(
            model_name='systemsettings',
            name='workday_start',
            field=models.CharField(blank=True, default='09:00', max_length=5, verbose_name='Начало рабочего дня'),
        ),
        migrations.AddField(
            model_name='systemsettings',
            name='workday_end',
            field=models.CharField(blank=True, default='18:00', max_length=5, verbose_name='Конец рабочего дня'),
        ),
        migrations.AddField(
            model_name='systemsettings',
            name='workdays',
            field=models.CharField(blank=True, default='1,2,3,4,5,6', max_length=20,
                                   verbose_name='Рабочие дни (1=Пн … 7=Вс)'),
        ),
        migrations.AddField(
            model_name='systemsettings',
            name='sla_urgent_hours',
            field=models.PositiveIntegerField(default=4, verbose_name='Срочный, раб. часов'),
        ),
        migrations.AddField(
            model_name='systemsettings',
            name='sla_high_hours',
            field=models.PositiveIntegerField(default=9, verbose_name='Высокий, раб. часов'),
        ),
        migrations.AddField(
            model_name='systemsettings',
            name='sla_medium_hours',
            field=models.PositiveIntegerField(default=27, verbose_name='Средний, раб. часов'),
        ),
        migrations.AddField(
            model_name='systemsettings',
            name='sla_low_hours',
            field=models.PositiveIntegerField(default=63, verbose_name='Низкий, раб. часов'),
        ),
        migrations.RunPython(fill_sla_and_author, drop_sla_and_author),
    ]
