"""
Регламентные сроки выполнения заявок (SLA).

Правило: срок задаётся в РАБОЧИХ ЧАСАХ и тикает только в рабочее время.
  • Рабочие дни по умолчанию — Пн–Сб, рабочее окно 09:00–18:00 (9 часов в день).
  • Заявка, пришедшая вне рабочего окна (ночью, в воскресенье),
    начинает отсчёт с 09:00 следующего рабочего дня.
  • Заявка в пятницу 20:00 со сроком 4 ч → срок наступает в понедельник 13:00.

Нормативы (рабочие часы):
  срочный  — 4 ч
  высокий  — 9 ч   (1 рабочий день)
  средний  — 27 ч  (3 рабочих дня)
  низкий   — 63 ч  (7 рабочих дней)

Значения читаются из SystemSettings (если поля заполнены), иначе — константы ниже.
"""

from datetime import datetime, time, timedelta

from django.utils import timezone

# ── Значения по умолчанию ────────────────────────────────────────────
DEFAULT_WORKDAY_START = '09:00'
DEFAULT_WORKDAY_END = '18:00'
DEFAULT_WORKDAYS = '1,2,3,4,5,6'          # Пн..Сб (1 = понедельник, как в настройках)

DEFAULT_SLA_HOURS = {
    'urgent': 4,     # срочный
    'high': 9,       # высокий — 1 рабочий день
    'medium': 27,    # средний — 3 рабочих дня
    'low': 63,       # низкий — 7 рабочих дней
}

PRIORITY_LABELS = {
    'urgent': 'Срочный',
    'high': 'Высокий',
    'medium': 'Средний',
    'low': 'Низкий',
}

# Статусы, в которых заявка считается закрытой
CLOSED_STATUSES = ('completed', 'confirmed', 'cancelled')
DONE_STATUSES = ('completed', 'confirmed')
ACTIVE_STATUSES = ('new', 'assigned', 'accepted', 'in_progress', 'paused', 'need_help')

# Кеш настроек: чтобы не читать SystemSettings на каждую заявку в списке
_CONFIG_CACHE = {'value': None, 'ts': 0.0}


# ── Конфигурация ─────────────────────────────────────────────────────

def _parse_time(value, fallback):
    if not value:
        return fallback
    try:
        parts = str(value).strip().split(':')
        return time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except (ValueError, IndexError, TypeError):
        return fallback


def parse_workdays(value):
    """'1,2,3,4,5,6' (1 = Пн) → {0,1,2,3,4,5} — номера дней в терминах Python."""
    days = set()
    for part in str(value or '').split(','):
        part = part.strip()
        if part.isdigit() and 1 <= int(part) <= 7:
            days.add(int(part) - 1)
    return days or {0, 1, 2, 3, 4, 5}


def get_config():
    """Рабочий график и нормативы сроков (с учётом настроек системы)."""
    import time as _time
    cached = _CONFIG_CACHE.get('value')
    if cached and (_time.monotonic() - _CONFIG_CACHE.get('ts', 0)) < 60:
        return cached

    cfg = {
        'start': _parse_time(DEFAULT_WORKDAY_START, time(9, 0)),
        'end': _parse_time(DEFAULT_WORKDAY_END, time(18, 0)),
        'workdays': parse_workdays(DEFAULT_WORKDAYS),
        'sla_hours': dict(DEFAULT_SLA_HOURS),
    }
    try:
        from .models import SystemSettings
        settings_obj = SystemSettings.objects.first()
    except Exception:  # БД ещё не готова (например, при миграциях)
        _CONFIG_CACHE['value'] = cfg
        _CONFIG_CACHE['ts'] = _time.monotonic()
        return cfg
    if not settings_obj:
        _CONFIG_CACHE['value'] = cfg
        _CONFIG_CACHE['ts'] = _time.monotonic()
        return cfg

    cfg['start'] = _parse_time(getattr(settings_obj, 'workday_start', ''), cfg['start'])
    cfg['end'] = _parse_time(getattr(settings_obj, 'workday_end', ''), cfg['end'])
    raw_days = getattr(settings_obj, 'workdays', '') or ''
    if raw_days:
        cfg['workdays'] = parse_workdays(raw_days)
    for key in cfg['sla_hours']:
        value = getattr(settings_obj, f'sla_{key}_hours', None)
        if value:
            cfg['sla_hours'][key] = int(value)
    if cfg['end'] <= cfg['start']:
        cfg['start'], cfg['end'] = time(9, 0), time(18, 0)
    _CONFIG_CACHE['value'] = cfg
    _CONFIG_CACHE['ts'] = _time.monotonic()
    return cfg


def sla_hours_for(priority, cfg=None):
    """Норматив в рабочих часах для приоритета заявки."""
    cfg = cfg or get_config()
    return cfg['sla_hours'].get(priority or 'medium', cfg['sla_hours']['medium'])


# ── Работа с рабочим временем ────────────────────────────────────────

def _is_workday(day, cfg):
    return day.weekday() in cfg['workdays']


def _day_start(day, cfg):
    return timezone.make_aware(datetime.combine(day, cfg['start']))


def _day_end(day, cfg):
    return timezone.make_aware(datetime.combine(day, cfg['end']))


def next_work_start(moment, cfg=None):
    """Ближайший момент начала рабочего окна (>= переданного момента)."""
    cfg = cfg or get_config()
    local = timezone.localtime(moment)
    for offset in range(0, 400):
        day = (local + timedelta(days=offset)).date()
        if not _is_workday(day, cfg):
            continue
        start = max(_day_start(day, cfg), local) if offset == 0 else _day_start(day, cfg)
        if start < _day_end(day, cfg):
            return start
    return local


def add_working_hours(start_moment, hours, cfg=None):
    """
    Прибавляет N рабочих часов к моменту, пропуская нерабочее время.
    Если start_moment вне графика — отсчёт начинается с 09:00 следующего рабочего дня.
    """
    cfg = cfg or get_config()
    if hours <= 0:
        return start_moment

    current = next_work_start(start_moment, cfg)
    remaining = float(hours)

    while remaining > 0:
        day_end = _day_end(current.date(), cfg)
        available = (day_end - current).total_seconds() / 3600.0
        if available <= 0:
            current = next_work_start(day_end + timedelta(minutes=1), cfg)
            continue
        if available >= remaining:
            return current + timedelta(hours=remaining)
        remaining -= available
        current = next_work_start(day_end + timedelta(minutes=1), cfg)
    return current


def working_hours_between(start_moment, end_moment, cfg=None):
    """Сколько рабочих часов прошло между двумя моментами."""
    cfg = cfg or get_config()
    if not start_moment or not end_moment or end_moment <= start_moment:
        return 0.0

    current = next_work_start(start_moment, cfg)
    total = 0.0
    guard = 0
    while current < end_moment and guard < 4000:
        guard += 1
        day_end = _day_end(current.date(), cfg)
        if day_end > end_moment:
            day_end = timezone.localtime(end_moment)
        if day_end > current:
            total += (day_end - current).total_seconds() / 3600.0
        current = next_work_start(_day_end(current.date(), cfg) + timedelta(minutes=1), cfg)
    return round(total, 2)


# ── Срок и состояние ─────────────────────────────────────────────────

def compute_due_at(created_at, priority, cfg=None):
    """Регламентный срок заявки (часовой пояс — текущий)."""
    if not created_at:
        return None
    cfg = cfg or get_config()
    return add_working_hours(created_at, sla_hours_for(priority, cfg), cfg)


def ensure_due_at(order, cfg=None):
    """Возвращает срок заявки; считает и сохраняет, если ещё не задан."""
    if order.sla_due_at:
        return order.sla_due_at
    due = compute_due_at(order.created_at, order.priority, cfg)
    if due:
        order.sla_due_at = due
        order.save(update_fields=['sla_due_at'])
    return due


def finished_at(order):
    """Момент фактического закрытия заявки."""
    return order.confirmed_at or order.completed_at


def sla_state(order, now=None, cfg=None):
    """
    Состояние регламента по заявке:
      cancelled   — отменена (не оценивается)
      done        — закрыта в срок
      done_late   — закрыта с опозданием
      overdue     — срок истёк, заявка не закрыта
      warning     — осталось меньше 25% срока
      ok          — идёт, время есть
      none        — нет срока/статуса
    """
    cfg = cfg or get_config()
    due = order.sla_due_at or compute_due_at(order.created_at, order.priority, cfg)
    if not due:
        return 'none'
    if order.status == 'cancelled':
        return 'cancelled'
    if order.status in DONE_STATUSES:
        done = finished_at(order)
        if not done:
            return 'done'
        return 'done' if done <= due else 'done_late'

    now = now or timezone.now()
    if now >= due:
        return 'overdue'

    hours_total = sla_hours_for(order.priority, cfg) or 1
    hours_left = working_hours_between(now, due, cfg) if due > now else 0
    return 'warning' if hours_left <= hours_total * 0.25 else 'ok'


def sla_left_hours(order, now=None, cfg=None):
    """Сколько рабочих часов осталось до срока (минус — просрочка)."""
    cfg = cfg or get_config()
    due = order.sla_due_at or compute_due_at(order.created_at, order.priority, cfg)
    if not due:
        return None
    now = now or timezone.now()
    if order.status in CLOSED_STATUSES:
        done = finished_at(order) or now
        return -working_hours_between(due, done, cfg) if done > due else working_hours_between(done, due, cfg)
    if now >= due:
        return -working_hours_between(due, now, cfg)
    return working_hours_between(now, due, cfg)


def describe(order, now=None, cfg=None):
    """Краткая сводка по срокам для API."""
    cfg = cfg or get_config()
    return {
        'sla_due_at': order.sla_due_at.isoformat() if order.sla_due_at else None,
        'sla_hours': sla_hours_for(order.priority, cfg),
        'sla_state': sla_state(order, now, cfg),
        'sla_left_hours': sla_left_hours(order, now, cfg),
    }
