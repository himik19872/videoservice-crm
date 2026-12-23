"""
Смены мастеров: авто-закрытие вечером, напоминания утром, «забытый» одометр.

Правила:
  • Смена, которую мастер забыл закрыть, закрывается автоматически после 23:00
    (пометка auto_closed=True). Конец смены = 23:00 того дня, когда она открыта
    (или «сейчас», если смена была открыта раньше и её закрывают позже).
  • Если при авто-закрытии мастер не ввёл конечный пробег одометра, смена
    помечается как «ждёт одометр» — при следующем открытии смены приложение
    попросит ввести показание (вечерний пробег) и допишет его в прошлую смену.
  • Утром (с 09:00) мастерам с активными заявками и закрытой сменой уходит
    push-напоминание «не забудьте открыть смену» — не чаще раза в день.
"""

from datetime import datetime, time as dtime, timedelta

from django.db.models import Q, Sum
from django.utils import timezone

AUTO_CLOSE_HOUR = 23      # после 23:00 смена закрывается автоматически
AUTO_CLOSE_MINUTE = 0
REMIND_FROM_HOUR = 9      # напоминания утром — с 09:00 (если у мастера нет своего графика)
PENDING_ODOMETER_DAYS = 10  # сколько дней ждём «забытый» вечерний пробег
DAY_SHORT = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']


def parse_work_days(value):
    """'1,2,3,4,5' → [1,2,3,4,5] (1=Пн…7=Вс); пусто → None."""
    days = []
    for part in str(value or '').replace(' ', '').split(','):
        if part.isdigit() and 1 <= int(part) <= 7 and int(part) not in days:
            days.append(int(part))
    return sorted(days) or None


def days_label(days):
    """[1,2,3,4,5] → 'Пн–Пт'."""
    days = sorted(set(days or []))
    if not days:
        return ''
    if len(days) == 7:
        return 'Ежедневно'
    parts, start, prev = [], days[0], days[0]
    for d in days[1:]:
        if d == prev + 1:
            prev = d
            continue
        parts.append((start, prev))
        start = prev = d
    parts.append((start, prev))
    out = []
    for a, b in parts:
        if a == b:
            out.append(DAY_SHORT[a - 1])
        elif b == a + 1:
            out.append(f'{DAY_SHORT[a - 1]}, {DAY_SHORT[b - 1]}')
        else:
            out.append(f'{DAY_SHORT[a - 1]}–{DAY_SHORT[b - 1]}')
    return ', '.join(out)


def _valid_time(value):
    try:
        parts = str(value).strip().split(':')
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 0
        if 0 <= h <= 23 and 0 <= m <= 59:
            return f'{h:02d}:{m:02d}'
    except (ValueError, IndexError, TypeError):
        pass
    return None


def master_schedule(master):
    """Предполагаемый график работы мастера.

    Если у мастера не заданы свои дни/часы — берётся график из настроек системы
    (по умолчанию Пн–Пт 09:00–18:00 — см. sla.get_config()).
    """
    from . import sla as sla_module
    cfg = sla_module.get_config()
    sys_days = sorted(d + 1 for d in cfg['workdays'])  # python 0..6 → 1..7
    sys_start = cfg['start'].strftime('%H:%M')
    sys_end = cfg['end'].strftime('%H:%M')

    own_days = parse_work_days(getattr(master, 'work_days', '')) if master is not None else None
    own_start = _valid_time(getattr(master, 'work_start', '')) if master is not None else None
    own_end = _valid_time(getattr(master, 'work_end', '')) if master is not None else None

    if master is not None and (own_days or own_start or own_end):
        days = own_days or sys_days
        start = own_start or sys_start
        end = own_end or sys_end
        source = 'master'
    else:
        days, start, end, source = sys_days, sys_start, sys_end, 'system'

    if end <= start:  # кривой интервал — откатываемся на системный
        start, end = sys_start, sys_end

    return {
        'days': days,
        'days_label': days_label(days),
        'start': start,
        'end': end,
        'source': source,
        'text': f'{days_label(days)}, {start}–{end}',
    }


def _aware(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, dtime(hour, minute)))


def gps_km_for_period(master, start, end):
    """Пробег по GPS (трекер + приложение) за период."""
    if not master:
        return 0.0
    try:
        from .models import MasterTrackPoint
        from .traccar_service import haversine_km, MIN_STEP_KM, MAX_SPEED_KMH
    except Exception:
        return 0.0
    total = 0.0
    for source in ('traccar', 'app'):
        points = list(MasterTrackPoint.objects.filter(
            master=master, source=source, recorded_at__gte=start, recorded_at__lte=end,
        ).order_by('recorded_at'))
        prev = None
        for p in points:
            if prev is not None:
                step = haversine_km(prev.latitude, prev.longitude, p.latitude, p.longitude)
                seconds = max((p.recorded_at - prev.recorded_at).total_seconds(), 1)
                speed = step / (seconds / 3600.0)
                if step >= MIN_STEP_KM and speed <= MAX_SPEED_KMH:
                    total += step
            prev = p
    return round(total, 1)


def master_rating(master):
    """Место мастера среди других по закрытым заявкам за текущий месяц."""
    if not master:
        return None
    from django.db.models import Count
    from . import sla as sla_module
    from .models import Order, Master

    today = timezone.localdate()
    first = today.replace(day=1)
    rows = Order.objects.filter(status__in=sla_module.DONE_STATUSES).filter(
        Q(completed_at__date__range=(first, today)) |
        Q(confirmed_at__date__range=(first, today))
    ).values('master_id').annotate(c=Count('id'))
    counts = {r['master_id']: r['c'] for r in rows}
    my = counts.get(master.id, 0)
    total_masters = max(Master.objects.count(), len(counts))
    place = 1 + sum(1 for mid, c in counts.items() if c > my)
    return {
        'place': place,
        'total': total_masters,
        'closed_orders': my,
        'period': 'month',
    }


def working_km(master, date_from, date_to, per_day=False):
    """Пробег мастера за период: в рабочее время (по его графику) и за всё время.

    Считается по точкам GPS-маяка (тот же источник, что и дневной пробег).
    billable_km — пробег, по которому считается топливо:
      • «от дома и до дома» (mileage_all_time=True) → весь пробег,
      • иначе → только пробег в рабочее время мастера.
    """
    from datetime import time as _time
    from .models import MasterTrackPoint

    sched = master_schedule(master)
    days = set(sched['days'])
    try:
        hh1, mm1 = map(int, sched['start'].split(':'))
        hh2, mm2 = map(int, sched['end'].split(':'))
    except Exception:
        hh1, mm1, hh2, mm2 = 9, 0, 18, 0
    t_start, t_end = _time(hh1, mm1), _time(hh2, mm2)

    all_km = 0.0
    work_km = 0.0
    by_day = {}
    qs = MasterTrackPoint.objects.filter(
        master=master, source='traccar',
        recorded_at__date__range=(date_from, date_to),
    ).exclude(distance_km=0).values_list('recorded_at', 'distance_km')
    for ts, km in qs:
        val = float(km or 0)
        all_km += val
        local = timezone.localtime(ts)
        if local.isoweekday() in days and t_start <= local.time() <= t_end:
            work_km += val
            if per_day:
                key = local.date().isoformat()
                by_day[key] = round(by_day.get(key, 0.0) + val, 2)

    all_km = round(all_km, 2)
    work_km = round(min(work_km, all_km), 2)
    all_time = bool(getattr(master, 'mileage_all_time', False))
    billable = all_km if all_time else work_km
    return {
        'work_km': work_km,
        'all_km': all_km,
        'billable_km': round(billable, 2),
        'all_time': all_time,
        'per_day': by_day,
    }


def master_has_vehicle(master):
    """Есть ли у мастера автомобиль.

    Если авто нет — топливо не оплачивается (расход = 0) и одометр в смене
    не требуется."""
    return bool(getattr(master, 'has_vehicle', True))


def fuel_norm(master, km):
    """Расход и стоимость топлива по норме мастера. Без авто — нули."""
    if master is None or not master_has_vehicle(master):
        return 0.0, 0.0
    cons = float(getattr(master, 'fuel_consumption', 0) or 0)
    price = float(getattr(master, 'fuel_price', 0) or 0)
    liters = round(float(km or 0) * cons / 100.0, 2)
    return liters, round(liters * price, 2)


def recalc_shift_totals(shift):
    """Пересчитать итоги смены (заявки, деньги, GPS) перед закрытием."""
    from . import sla as sla_module
    from .models import Order

    now = shift.ended_at or timezone.now()
    master = getattr(shift.user, 'master_profile', None)
    if master:
        orders = Order.objects.filter(master=master)
        done_qs = orders.filter(status__in=sla_module.DONE_STATUSES).filter(
            Q(completed_at__gte=shift.started_at, completed_at__lte=now) |
            Q(confirmed_at__gte=shift.started_at, confirmed_at__lte=now)
        )
        touched = orders.filter(updated_at__gte=shift.started_at, updated_at__lte=now)
        if not touched.exists():
            touched = done_qs
        shift.orders_total = touched.count()
        shift.orders_completed = done_qs.count()
        shift.total_cost = done_qs.aggregate(s=Sum('cost'))['s'] or 0
        shift.orders_postponed = orders.filter(
            postponed_at__gte=shift.started_at, postponed_at__lte=now
        ).count()
        shift.orders_not_done = orders.filter(status__in=sla_module.ACTIVE_STATUSES).count()
        shift.gps_km = gps_km_for_period(master, shift.started_at, now)
    else:
        orders = Order.objects.filter(
            confirmed_by=shift.user, updated_at__gte=shift.started_at, updated_at__lte=now,
        )
        shift.orders_total = orders.count()
        shift.orders_completed = orders.filter(status__in=['completed', 'confirmed']).count()
        shift.total_cost = orders.aggregate(s=Sum('cost'))['s'] or 0
    shift.total_mileage_km = shift.gps_km
    return shift


def close_shift(shift, odometer_end=None, ended_at=None, auto_closed=False):
    """Закрыть смену (вручную или автоматически) и сбросить флаг «на смене»."""
    now = ended_at or timezone.now()
    shift.ended_at = now
    shift.is_active = False
    recalc_shift_totals(shift)

    if odometer_end is not None:
        shift.odometer_end = odometer_end
        if shift.odometer_start is not None:
            shift.odometer_km = round(odometer_end - shift.odometer_start, 1)
        else:
            shift.odometer_km = 0
    # Конечный пробег не введён — остаётся None, спросим утром

    if auto_closed:
        shift.auto_closed = True
        shift.auto_closed_at = timezone.now()

    shift.hours_worked = round((now - shift.started_at).total_seconds() / 3600, 1)
    shift.save()

    # сбросить флаг «на смене» в профиле, если других активных смен нет
    try:
        from .models import WorkShift
        if not WorkShift.objects.filter(user=shift.user, is_active=True).exists():
            profile = shift.user.profile
            if profile.is_on_shift or profile.shift_started_at:
                profile.is_on_shift = False
                profile.shift_started_at = None
                profile.save(update_fields=['is_on_shift', 'shift_started_at'])
    except Exception:
        pass
    return shift


def auto_close_shifts(now=None, user=None):
    """Закрывает смены, которые мастер забыл закрыть вечером (после 23:00).

    Возвращает список id закрытых смен.
    """
    from .models import WorkShift

    now = now or timezone.now()
    local_now = timezone.localtime(now)
    qs = WorkShift.objects.filter(is_active=True)
    if user is not None:
        qs = qs.filter(user=user)

    closed = []
    for shift in qs:
        started_local = timezone.localtime(shift.started_at)
        deadline = _aware(started_local.date(), AUTO_CLOSE_HOUR, AUTO_CLOSE_MINUTE)
        if local_now < deadline:
            continue  # смена начата сегодня и вечер ещё не наступил
        ended = deadline if local_now > deadline else local_now
        close_shift(shift, ended_at=ended, auto_closed=True)
        closed.append(shift.id)
    return closed


def pending_odometer_shift(user):
    """Последняя закрытая смена, где мастер не ввёл конечный пробег одометра."""
    from .models import WorkShift

    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    # Мастерам без автомобиля одометр не нужен — не спрашиваем
    master = getattr(user, 'master_profile', None)
    if master is not None and not master_has_vehicle(master):
        return None
    since = timezone.now() - timedelta(days=PENDING_ODOMETER_DAYS)
    return (
        WorkShift.objects.filter(
            user=user, is_active=False,
            odometer_start__isnull=False, odometer_end__isnull=True,
            started_at__gte=since,
        ).order_by('-started_at').first()
    )


def pending_odometer_info(user):
    """Данные для приложения: какое показание одометра нужно спросить утром."""
    shift = pending_odometer_shift(user)
    if not shift:
        return None
    started = timezone.localtime(shift.started_at)
    return {
        'shift_id': shift.id,
        'date': started.date().isoformat(),
        'date_display': started.strftime('%d.%m.%Y'),
        'odometer_start': shift.odometer_start,
        'auto_closed': bool(shift.auto_closed),
    }


def apply_pending_odometer(user, odometer_end):
    """Записать «забытый» вечерний пробег в прошлую смену."""
    shift = pending_odometer_shift(user)
    if not shift:
        return None, None
    if shift.odometer_start is not None and odometer_end < shift.odometer_start:
        return shift, 'Пробег на конец смены не может быть меньше начального'
    shift.odometer_end = odometer_end
    shift.odometer_km = (
        round(odometer_end - shift.odometer_start, 1) if shift.odometer_start is not None else 0
    )
    shift.save(update_fields=['odometer_end', 'odometer_km'])
    return shift, None


def send_shift_reminders(now=None):
    """Утреннее напоминание мастерам: «откройте смену» (не чаще 1 раза в день)."""
    from . import sla as sla_module
    from .models import Order, UserProfile

    now = now or timezone.now()
    local_now = timezone.localtime(now)
    if local_now.time() < dtime(6, 0):
        return {'sent': 0, 'skipped': 'too_early'}
    today = local_now.date()
    weekday = local_now.isoweekday()  # 1=Пн … 7=Вс

    sent = 0
    profiles = (
        UserProfile.objects
        .filter(role__in=('master', 'installer'), is_on_shift=False, user__is_active=True)
        .select_related('user')
    )
    for profile in profiles:
        last = profile.last_shift_reminder_at
        if last and timezone.localtime(last).date() == today:
            continue
        user = profile.user
        # Учитываем график работы мастера (свой или системный)
        sched = master_schedule(getattr(user, 'master_profile', None))
        if weekday not in sched['days']:
            continue  # у мастера сегодня выходной
        try:
            hh, mm = map(int, sched['start'].split(':'))
        except Exception:
            hh, mm = REMIND_FROM_HOUR, 0
        if local_now.time() < dtime(hh, mm):
            continue  # рабочий день мастера ещё не начался
        orders_qs = Order.objects.filter(master__user=user, status__in=sla_module.ACTIVE_STATUSES)
        count = orders_qs.count()
        if not count:
            continue
        overdue = orders_qs.filter(sla_due_at__lt=now).count()
        body = f'Заявок в работе: {count}'
        if overdue:
            body += f', просрочено: {overdue}'
        body += '. Откройте смену в приложении, чтобы начать работу.'
        try:
            from .views import send_push_notification
            send_push_notification(user.id, '☀️ Доброе утро! Откройте смену', body)
        except Exception:
            pass
        profile.last_shift_reminder_at = now
        profile.save(update_fields=['last_shift_reminder_at'])
        sent += 1
    return {'sent': sent}
