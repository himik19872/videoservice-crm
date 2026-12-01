"""
Напоминания о регламентных сроках заявок.

Логика: раз в N минут ищем активные заявки, срок по которым истекает
в ближайший час (или уже истёк, а напоминания не было), и отправляем
push диспетчерам + назначенному мастеру. Отметка об отправке хранится
в Order.sla_reminder_sent_at — повторно по одной заявке не шлём.
"""

from datetime import timedelta

from django.utils import timezone

from . import sla as sla_module

DISPATCHER_ROLES = ('admin', 'dispatcher', 'supervisor', 'chief_engineer')

REMINDER_WINDOW_MINUTES = 60


def _due_label(order):
    return timezone.localtime(order.sla_due_at).strftime('%d.%m %H:%M')


def send_sla_reminders(window_minutes=REMINDER_WINDOW_MINUTES, limit=200):
    """
    Отправляет напоминания по заявкам, у которых срок истекает в ближайшее окно.
    Возвращает статистику: {'checked', 'sent', 'recipients'}.
    """
    from .models import Order, UserProfile
    from .views import send_push_notification

    now = timezone.now()
    horizon = now + timedelta(minutes=window_minutes)
    cfg = sla_module.get_config()

    orders = list(
        Order.objects.filter(
            status__in=sla_module.ACTIVE_STATUSES,
            sla_due_at__isnull=False,
            sla_due_at__lte=horizon,
            sla_reminder_sent_at__isnull=True,
        ).select_related('master')[:limit]
    )

    stats = {'checked': len(orders), 'sent': 0, 'recipients': 0}
    if not orders:
        return stats

    # Кому шлём: диспетчеры и руководители
    staff_ids = list(
        UserProfile.objects.filter(role__in=DISPATCHER_ROLES, user__is_active=True)
        .values_list('user_id', flat=True)
    )

    for order in orders:
        if order.sla_due_at > now:
            left_hours = round(sla_module.working_hours_between(now, order.sla_due_at, cfg), 1)
            title = f'⏰ Срок по заявке #{order.number}'
            body = (
                f'Осталось {left_hours} раб. ч (до {_due_label(order)})'
                f'\n{order.address or ""}'
            )
        else:
            late_hours = round(sla_module.working_hours_between(order.sla_due_at, now, cfg), 1)
            title = f'⚠️ Заявка #{order.number} просрочена'
            body = (
                f'Просрочка {late_hours} раб. ч (срок был {_due_label(order)})'
                f'\n{order.address or ""}'
            )

        if order.master_id:
            body += f'\nМастер: {order.master}'

        recipients = set(staff_ids)
        if order.master_id and order.master.user_id:
            recipients.add(order.master.user_id)

        payload = {'type': 'sla', 'order_id': order.id, 'number': order.number}
        for user_id in recipients:
            try:
                send_push_notification(user_id, title, body, payload)
                stats['recipients'] += 1
            except Exception as e:  # одно уведомление не должно ломать остальные
                print(f'[SLA reminder] ошибка отправки user={user_id}: {e}')

        Order.objects.filter(pk=order.pk).update(sla_reminder_sent_at=now)
        stats['sent'] += 1

    return stats
