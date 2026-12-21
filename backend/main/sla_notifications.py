"""
Напоминания о регламентных сроках заявок и эскалация просрочек.

Шаг 1 — напоминание (Order.sla_reminder_sent_at):
    за час до срока и при переходе в просрочку — push диспетчерам и мастеру.

Шаг 2 — эскалация (Order.sla_escalated_at): уведомление начальнику сервисной
службы и директорам, если:
    • просрочка более 24 часов (календарных);
    • у мастера это уже не первая просроченная заявка (2 и больше).
"""

from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from . import sla as sla_module

DISPATCHER_ROLES = ('admin', 'dispatcher', 'supervisor', 'chief_engineer')
# Кому уходит эскалация — руководители
ESCALATION_ROLES = ('supervisor', 'chief_engineer', 'tech_director',
                    'executive_director', 'general_director')

REMINDER_WINDOW_MINUTES = 60
ESCALATION_AFTER = timedelta(hours=24)   # просрочка дольше суток
REPEAT_THRESHOLD = 2                      # просрочек у мастера — «повторная»
CONTROL_REMIND_AFTER = timedelta(days=3)  # заявка «на контроле» дольше 3 дней
CONTROL_REMIND_EVERY = timedelta(hours=24)  # не чаще раза в сутки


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
        ).exclude(is_on_control=True).select_related('master')[:limit]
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


def send_escalations(limit=200):
    """
    Эскалация просрочек руководителям: просрочка > 24 ч или повторная у мастера.
    Возвращает статистику: {'checked', 'escalated', 'recipients'}.
    """
    from .models import Order, UserProfile
    from .views import send_push_notification

    now = timezone.now()
    cfg = sla_module.get_config()

    overdue_qs = Order.objects.filter(
        status__in=sla_module.ACTIVE_STATUSES,
        sla_due_at__isnull=False,
        sla_due_at__lt=now,
        sla_escalated_at__isnull=True,
    ).exclude(is_on_control=True).select_related('master')

    orders = list(overdue_qs[:limit])
    stats = {'checked': len(orders), 'escalated': 0, 'recipients': 0}
    if not orders:
        return stats

    # Сколько всего просрочено у каждого мастера (для «повторной»)
    per_master = {
        row['master_id']: row['c']
        for row in Order.objects.filter(
            status__in=sla_module.ACTIVE_STATUSES,
            sla_due_at__isnull=False,
            sla_due_at__lt=now,
            master__isnull=False,
        ).exclude(is_on_control=True).values('master_id').annotate(c=Count('id'))
    }

    escalation_ids = list(
        UserProfile.objects.filter(role__in=ESCALATION_ROLES, user__is_active=True)
        .values_list('user_id', flat=True)
    )
    if not escalation_ids:
        # Не настроены роли — эскалацию отправляем администраторам
        escalation_ids = list(
            UserProfile.objects.filter(role='admin', user__is_active=True)
            .values_list('user_id', flat=True)
        )

    for order in orders:
        reasons = []
        if now - order.sla_due_at >= ESCALATION_AFTER:
            reasons.append('просрочка более суток')
        master_late = per_master.get(order.master_id, 0)
        if master_late >= REPEAT_THRESHOLD:
            reasons.append(f'повторная просрочка ({master_late} заявок у мастера)')

        if not reasons:
            continue

        late_hours = round(sla_module.working_hours_between(order.sla_due_at, now, cfg), 1)
        title = f'🚨 Эскалация: заявка #{order.number}'
        body = (
            f'{reasons[0].capitalize()}, просрочка {late_hours} раб. ч'
            f'\nСрок был {_due_label(order)}'
            f'\n{order.address or ""}'
        )
        if order.master_id:
            body += f'\nМастер: {order.master}'

        payload = {'type': 'sla_escalation', 'order_id': order.id, 'number': order.number}
        for user_id in escalation_ids:
            try:
                send_push_notification(user_id, title, body, payload)
                stats['recipients'] += 1
            except Exception as e:
                print(f'[SLA escalation] ошибка отправки user={user_id}: {e}')

        Order.objects.filter(pk=order.pk).update(sla_escalated_at=now)
        stats['escalated'] += 1

    return stats


def send_control_reminders(days=None, limit=200):
    """Напоминает контролирующему, что заявка висит на контроле слишком долго.

    Заявки на контроле не считаются просроченными по SLA, поэтому нужен
    отдельный механизм: если заявка «на контроле» дольше `days` дней —
    раз в сутки напоминаем тому, кто её контролирует.
    """
    from .models import Order
    from .views import send_push_notification

    threshold = timezone.now() - (days or CONTROL_REMIND_AFTER)
    orders = list(
        Order.objects.filter(
            is_on_control=True,
            control_at__isnull=False,
            control_at__lte=threshold,
        ).exclude(controller__isnull=True).select_related('controller')[:limit]
    )

    stats = {'checked': len(orders), 'sent': 0, 'recipients': 0}
    if not orders:
        return stats

    now = timezone.now()
    for order in orders:
        if order.control_reminder_sent_at and now - order.control_reminder_sent_at < CONTROL_REMIND_EVERY:
            continue

        days_on_control = max(1, (now - order.control_at).days)
        title = f'🟡 Заявка #{order.number} на контроле {days_on_control} дн.'
        body = f'{order.control_reason or ""}\n{order.address or ""}'.strip()
        payload = {'type': 'control_reminder', 'order_id': order.id, 'number': order.number}

        recipient = order.controller_id or order.control_by_id
        if recipient:
            try:
                send_push_notification(recipient, title, body, payload)
                stats['recipients'] += 1
            except Exception as e:
                print(f'[control reminder] ошибка отправки user={recipient}: {e}')

        Order.objects.filter(pk=order.pk).update(control_reminder_sent_at=now)
        stats['sent'] += 1

    return stats
