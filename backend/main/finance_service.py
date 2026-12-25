"""Финансовые расчёты: долг по ЕРЦ и суммы по тарифам.

Здесь собраны функции, которые нужны сразу в нескольких местах (карточка
клиента, дома, подъезда, УК, создание заявки).

Долг по ЕРЦ
-----------
`ErcBillingRecord.balance_end` хранится как сальдо на конец:
  > 0 — долг, < 0 — переплата (аванс).
Долг = max(balance_end, 0) по последнему периоду лицевого счёта.

Если диспетчер/кассир после разговора с жильцом отметил «долг оплачен»
(Client.erc_debt_paid_at), блокировка снимается до следующего периода
импорта: отметка действует, пока её дата не раньше периода последней
ЕРЦ-записи.

Тарифы
------
У дома — BuildingSystem (несколько систем: домофон, видеонаблюдение...),
у подъезда — EntranceSystem. Если у подъезда заданы свои системы, они
перекрывают тарифы дома. Тариф хранит цену с квартиры (Tariff.amount).
"""
from decimal import Decimal

from .models import (
    Apartment, BuildingEntrance, BuildingSystem, Client, EntranceSystem,
    ErcBillingRecord,
)


# ═════════════════════════ ДОЛГ ПО ЕРЦ ═════════════════════════

def latest_billing_record(account_number):
    """Последняя ЕРЦ-запись по лицевому счёту (или None)."""
    account_number = (account_number or '').strip()
    if not account_number:
        return None
    return (
        ErcBillingRecord.objects.filter(account__account_number=account_number)
        .order_by('-period')
        .first()
    )


def _months_since(since, today=None):
    """Сколько полных месяцев прошло с даты (для срока долга)."""
    if not since:
        return 0
    from datetime import date as _date
    if isinstance(since, str):
        try:
            since = _date.fromisoformat(since[:10])
        except Exception:
            return 0
    today = today or _date.today()
    months = (today.year - since.year) * 12 + (today.month - since.month)
    if today.day < since.day:
        months -= 1
    return max(months, 0)


def debt_info(client, record=None):
    """Долг/переплата клиента по ЕРЦ + отметка «долг оплачен».

    ЕРЦ считает сальдо «с месячным лагом»: жилец, оплативший квитанцию
    текущего месяца, всё равно имеет сальдо = месячному начислению
    (напр. сальдо 89 ₽ при начислено 89 и оплачено 89). Поэтому:
      debt_total — сальдо на конец «как в квитанции»
      debt — просроченная задолженность: сальдо за вычетом текущего начисления
      months — сколько месяцев длится просроченный долг (с erc_debt_since)
      debt_long — долг длится 3 месяца и больше

    Возвращает словарь: debt, debt_total, advance, charged, period,
      record_id, months, debt_long, marked, marked_at, marked_by,
      marked_comment, marked_amount
    """
    empty = {
        'debt': 0.0, 'debt_total': 0.0, 'advance': 0.0, 'charged': 0.0,
        'period': None, 'record_id': None, 'months': 0, 'debt_long': False,
        'marked': False, 'marked_at': None, 'marked_by': '', 'marked_comment': '',
        'marked_amount': None,
    }
    if client is None:
        return empty

    # В списках клиентов баланс приходит аннотацией из queryset (без N+1)
    if hasattr(client, 'erc_balance_end'):
        balance = float(client.erc_balance_end or 0)
        charged = float(getattr(client, 'erc_charged', 0) or 0)
        paid = float(getattr(client, 'erc_paid', 0) or 0)
        period = getattr(client, 'erc_period', None)
        record_id = getattr(client, 'erc_record_id', None)
    else:
        if record is None:
            record = latest_billing_record(getattr(client, 'personal_account_number', ''))
        if record is None:
            balance = None
            charged = 0.0
            paid = 0.0
            period = None
            record_id = None
        else:
            balance = float(record.balance_end or 0)
            charged = float(record.charged or 0)
            paid = float(record.paid or 0)
            period = record.period
            record_id = record.id

    mark = {
        'marked': bool(client.erc_debt_paid_at),
        'marked_at': client.erc_debt_paid_at.isoformat() if client.erc_debt_paid_at else None,
        'marked_by': _user_name(client.erc_debt_paid_by),
        'marked_comment': client.erc_debt_paid_comment or '',
        'marked_amount': (
            float(client.erc_debt_paid_amount)
            if client.erc_debt_paid_amount is not None else None
        ),
    }

    if balance is None:
        # ЕРЦ-записей нет — долга нет, но отметку всё равно показываем
        out = dict(empty)
        out.update(mark)
        return out

    debt_total = round(max(balance, 0.0), 2)
    advance = round(max(-balance, 0.0), 2)
    # Просроченный долг: всё, что сверх текущего начисления.
    # Если клиент оплатил текущее начисление полностью (% оплаты 100) —
    # считаем, что он платит, и долга не показываем (сальдо у ЕРЦ идёт «с лагом»).
    current_paid = bool(charged > 0 and paid >= charged - 0.01)
    if current_paid:
        debt = 0.0
    else:
        debt = round(max(balance - charged, 0.0), 2)

    # Отметка «долг оплачен» действует, если сделана не раньше периода
    # последней ЕРЦ-записи (при следующем импорте долг снова проверяется)
    period_cmp = period
    if isinstance(period_cmp, str):
        try:
            from datetime import date as _date
            period_cmp = _date.fromisoformat(period_cmp[:10])
        except Exception:
            period_cmp = None
    marked = bool(
        client.erc_debt_paid_at and period_cmp
        and client.erc_debt_paid_at.date() >= period_cmp
    )

    months = _months_since(getattr(client, 'erc_debt_since', None))
    # Долг 3+ месяца: либо по дате начала просрочки, либо по сумме —
    # если накопилось больше двух месячных начислений сверх текущего
    # (значит, не оплачено 3 месяца и больше)
    long_by_amount = bool(charged > 0 and debt >= charged * 2 - 0.01)

    return {
        'debt': debt,
        'debt_total': debt_total,
        'advance': advance,
        'charged': round(charged, 2),
        'period': period.isoformat() if hasattr(period, 'isoformat') else period,
        'record_id': record_id,
        'months': months,
        'debt_long': bool(debt > 0 and not marked and (months >= 3 or long_by_amount)),
        'marked': marked,
        'marked_at': mark['marked_at'],
        'marked_by': mark['marked_by'],
        'marked_comment': mark['marked_comment'],
        'marked_amount': mark['marked_amount'],
    }


def _user_name(user):
    if not user:
        return ''
    try:
        return user.get_full_name() or user.username
    except Exception:
        return ''


def sync_debt_tracking(batch=2000):
    """Фиксирует дату начала просрочки по ЕРЦ (Client.erc_debt_since).

    Вызывать после каждого импорта ЕРЦ: если у клиента появился просроченный
    долг (сальдо больше текущего начисления) — запоминаем период, если долг
    погашен — сбрасываем. По этой дате считается срок долга (3+ месяца).
    """
    from datetime import date as _date
    from django.db.models import OuterRef, Subquery

    latest = ErcBillingRecord.objects.filter(
        account__account_number=OuterRef('personal_account_number')
    ).order_by('-period')

    qs = (
        Client.objects.exclude(personal_account_number='')
        .annotate(
            bal=Subquery(latest.values('balance_end')[:1]),
            ch=Subquery(latest.values('charged')[:1]),
            pd=Subquery(latest.values('paid')[:1]),
            per=Subquery(latest.values('period')[:1]),
        )
        .only('id', 'erc_debt_since')
        .values_list('id', 'bal', 'ch', 'pd', 'per', 'erc_debt_since')
    )

    to_set, to_clear = [], []
    for cid, bal, ch, pd, per, since in qs.iterator(chunk_size=batch):
        if bal is None:
            continue
        ch_val = float(ch or 0)
        pd_val = float(pd or 0)
        # Текущее начисление оплачено — клиент платит, просрочки нет
        if ch_val > 0 and pd_val >= ch_val - 0.01:
            if since is not None:
                to_clear.append(cid)
            continue
        overdue = float(bal or 0) - ch_val
        if overdue > 0.009:
            if since is None:
                to_set.append((cid, per or _date.today()))
        elif since is not None:
            to_clear.append(cid)

    from .models import Client as _Client
    if to_set:
        # разные даты периода — обновляем пачками по дате
        by_date = {}
        for cid, per in to_set:
            by_date.setdefault(per, []).append(cid)
        for per, ids in by_date.items():
            _Client.objects.filter(id__in=ids, erc_debt_since__isnull=True).update(erc_debt_since=per)
    if to_clear:
        for i in range(0, len(to_clear), batch):
            _Client.objects.filter(id__in=to_clear[i:i + batch]).update(erc_debt_since=None)

    return {'set': len(to_set), 'cleared': len(to_clear)}


# ═════════════════════════ ТАРИФЫ ═════════════════════════

def _active_building_systems(building):
    return list(
        BuildingSystem.objects.filter(building=building, is_active=True)
        .select_related('tariff')
    )


def _active_entrance_systems(entrance):
    if entrance is None:
        return []
    return list(
        EntranceSystem.objects.filter(entrance=entrance, is_active=True)
        .select_related('tariff')
    )


def _tariff_amount(system):
    """Цена с квартиры по строке системы: из тарифа, иначе 0."""
    tariff = getattr(system, 'tariff', None)
    if tariff is not None:
        return float(tariff.amount or 0)
    return 0.0


def entrance_apartments_count(entrance):
    """Количество квартир в подъезде."""
    if entrance is None:
        return 0
    if entrance.apartments_count:
        return int(entrance.apartments_count)
    if entrance.apartment_from and entrance.apartment_to:
        try:
            n = int(entrance.apartment_to) - int(entrance.apartment_from) + 1
            if n > 0:
                return n
        except (TypeError, ValueError):
            pass
    n = Apartment.objects.filter(building_id=entrance.building_id, entrance=entrance).count()
    if n:
        return n
    return Client.objects.filter(building_id=entrance.building_id, entrance=entrance).count()


def building_apartments_count(building):
    """Количество квартир в доме."""
    if building is None:
        return 0
    if building.apartments_count:
        return int(building.apartments_count)
    n = Apartment.objects.filter(building=building).count()
    if n:
        return n
    return Client.objects.filter(building=building).exclude(apartment='').count()


def apartment_tariffs(building, entrance=None):
    """Тарифы, действующие для квартиры: список [{name, system_type, display, amount}].

    Если у подъезда заданы свои системы — берём их, иначе — системы дома.
    """
    if building is None:
        return []
    systems = _active_entrance_systems(entrance)
    source = 'entrance'
    if not systems:
        systems = _active_building_systems(building)
        source = 'building'
    out = []
    for s in systems:
        tariff = getattr(s, 'tariff', None)
        out.append({
            'name': tariff.name if tariff else s.get_system_type_display(),
            'system_type': s.system_type,
            'display': s.get_system_type_display(),
            'amount': _tariff_amount(s),
            'source': source,
        })
    return out


def apartment_monthly(building, entrance=None):
    """Итого в месяц с квартиры по тарифам."""
    return round(sum(t['amount'] for t in apartment_tariffs(building, entrance)), 2)


def entrance_summary(entrance):
    """Сводка по подъезду: тарифы, сумма с квартиры, сумма со всех квартир."""
    building = entrance.building
    own = _active_entrance_systems(entrance)
    source = 'entrance' if own else 'building'
    tariffs = apartment_tariffs(building, entrance)
    per_apartment = round(sum(t['amount'] for t in tariffs), 2)
    apartments = entrance_apartments_count(entrance)
    return {
        'entrance_id': entrance.id,
        'number': entrance.number,
        'source': source,
        'apartments_count': apartments,
        'per_apartment': per_apartment,
        'total': round(per_apartment * apartments, 2),
        'tariffs': tariffs,
        'own_systems': [{
            'id': s.id,
            'system_type': s.system_type,
            'system_type_display': s.get_system_type_display(),
            'tariff': s.tariff_id,
            'tariff_name': s.tariff.name if s.tariff else '',
            'per_apartment': _tariff_amount(s),
            'monthly_amount': float(s.monthly_amount or 0),
            'notes': s.notes,
        } for s in own],
    }


def building_summary(building):
    """Сводка по дому: тарифы дома, суммы по подъездам и итого."""
    building_tariffs = []
    for s in _active_building_systems(building):
        tariff = getattr(s, 'tariff', None)
        building_tariffs.append({
            'id': s.id,
            'system_type': s.system_type,
            'system_type_display': s.get_system_type_display(),
            'tariff': s.tariff_id,
            'tariff_name': tariff.name if tariff else '',
            'name': tariff.name if tariff else s.get_system_type_display(),
            'per_apartment': _tariff_amount(s),
            'monthly_amount': float(s.monthly_amount or 0),
            'notes': s.notes,
        })

    entrances = list(BuildingEntrance.objects.filter(building=building).order_by('number'))
    ent_rows = [entrance_summary(e) for e in entrances]
    total = round(sum(r['total'] for r in ent_rows), 2)

    apartments_total = building_apartments_count(building)
    if not ent_rows:
        per_apartment = round(sum(t['per_apartment'] for t in building_tariffs), 2)
        total = round(per_apartment * apartments_total, 2)

    per_apartment_default = round(sum(t['per_apartment'] for t in building_tariffs), 2)

    return {
        'building_id': building.id,
        'address': str(building),
        'apartments_count': apartments_total,
        'per_apartment': per_apartment_default,
        'total': total,
        'building_tariffs': building_tariffs,
        'entrances': ent_rows,
    }


def company_summary(company):
    """Сводка по УК/ТСЖ: сколько денег в месяц приходит по тарифам с её домов."""
    from .models import Building
    buildings = list(Building.objects.filter(management_company_fk=company).order_by('street_name', 'house_number'))
    rows = []
    total = 0.0
    for b in buildings:
        s = building_summary(b)
        total += s['total']
        rows.append({
            'building_id': b.id,
            'address': str(b),
            'apartments_count': s['apartments_count'],
            'per_apartment': s['per_apartment'],
            'total': s['total'],
            'entrances_count': len(s['entrances']),
        })
    return {
        'company_id': company.id,
        'company_name': company.name,
        'buildings_count': len(buildings),
        'total': round(total, 2),
        'buildings': rows,
    }


# ═════════════════════ СБОРЫ ПО ТАРИФУ (ФАКТ ОПЛАТЫ ПО ЕРЦ) ═════════════════════

def _available_periods():
    """Доступные месяцы ЕРЦ (новые сначала)."""
    return list(
        ErcBillingRecord.objects.values_list('period', flat=True)
        .distinct().order_by('-period')
    )


def parse_period(value):
    """'YYYY-MM' / 'YYYY-MM-DD' → date первого дня месяца (или None)."""
    if not value:
        return None
    from datetime import date as _date
    text = str(value).strip()
    try:
        if len(text) == 7:
            return _date.fromisoformat(text + '-01')
        return _date.fromisoformat(text[:10])
    except Exception:
        try:
            if len(text) == 7:
                return _date.fromisoformat(text + '-01')
        except Exception:
            pass
    return None


def _clients_with_erc(queryset, period=None):
    """Клиенты + ЕРЦ-записи за месяц period (или самые свежие)."""
    from django.db.models import OuterRef, Subquery

    latest = ErcBillingRecord.objects.filter(
        account__account_number=OuterRef('personal_account_number')
    )
    if period is not None:
        latest = latest.filter(period=period)
    latest = latest.order_by('-period')
    return queryset.annotate(
        erc_charged=Subquery(latest.values('charged')[:1]),
        erc_paid=Subquery(latest.values('paid')[:1]),
        erc_end=Subquery(latest.values('balance_end')[:1]),
        erc_period=Subquery(latest.values('period')[:1]),
    )


def _payment_status(charged, paid, end_balance):
    """Статус оплаты квартиры за месяц по ЕРЦ-записи.

    paid     — оплатил текущее начисление (сальдо «с лагом» в расчёт не берём)
    debt     — начисление не оплачено и есть просрочка (сальдо больше начисления)
    unpaid   — текущее начисление не оплачено, но просрочки пока нет
    no_data  — ЕРЦ-записи нет
    """
    if charged is None:
        return 'no_data'
    charged = float(charged or 0)
    paid = float(paid or 0)
    end_balance = float(end_balance or 0)
    if charged > 0 and paid >= charged - 0.01:
        return 'paid'
    overdue = end_balance - charged
    if overdue > 0.009:
        return 'debt'
    if charged <= 0:
        return 'paid' if end_balance <= 0.009 else 'debt'
    return 'unpaid'


def _entrance_clients(entrance, period=None):
    """Клиенты подъезда с лицевыми счетами (для статистики оплат)."""
    base = Client.objects.filter(building_id=entrance.building_id, entrance=entrance)
    rows = list(_clients_with_erc(base.exclude(personal_account_number=''), period))
    if rows:
        return rows
    # У клиентов может быть не заполнен подъезд — берём по диапазону квартир
    if not (entrance.apartment_from and entrance.apartment_to):
        return []
    try:
        from_num, to_num = int(entrance.apartment_from), int(entrance.apartment_to)
    except (TypeError, ValueError):
        return []
    qs = _clients_with_erc(
        Client.objects.filter(building_id=entrance.building_id).exclude(personal_account_number=''),
        period,
    )
    out = []
    for c in qs:
        try:
            if from_num <= int(c.apartment) <= to_num:
                out.append(c)
        except (TypeError, ValueError):
            continue
    return out


def _payments_summary(clients, per_apartment, period=None):
    """Сводка за календарный месяц: план по тарифу + факт оплаты по ЕРЦ."""
    paid_count = debt_count = unpaid_count = no_data_count = 0
    erc_charged = erc_paid = erc_debt = 0.0
    erc_unpaid = 0.0
    rows = []
    for c in clients:
        charged = getattr(c, 'erc_charged', None)
        paid = getattr(c, 'erc_paid', None)
        end_balance = getattr(c, 'erc_end', None)
        per = getattr(c, 'erc_period', None)
        if per and (period is None or per > period):
            period = per
        status = _payment_status(charged, paid, end_balance)
        if status == 'paid':
            paid_count += 1
        elif status == 'debt':
            debt_count += 1
        elif status == 'unpaid':
            unpaid_count += 1
        else:
            no_data_count += 1
        erc_charged += float(charged or 0)
        erc_paid += float(paid or 0)
        # Не оплачено ЗА МЕСЯЦ: начисление месяца минус оплата месяца
        erc_unpaid += max(float(charged or 0) - float(paid or 0), 0.0)
        overdue = max(float(end_balance or 0) - float(charged or 0), 0.0)
        erc_debt += overdue
        rows.append({
            'client_id': c.id,
            'apartment': c.apartment or '',
            'name': c.name,
            'account': c.personal_account_number or '',
            'status': status,
            'erc_charged': round(float(charged or 0), 2),
            'erc_paid': round(float(paid or 0), 2),
            'erc_end': round(float(end_balance or 0), 2),
            'erc_overdue': round(overdue, 2),
            'per_apartment': round(per_apartment, 2),
        })

    total_apartments = len(rows)
    accrued = round(per_apartment * total_apartments, 2)
    paid_amount = round(per_apartment * paid_count, 2)
    unpaid_amount = round(per_apartment * (total_apartments - paid_count), 2)
    debt_amount = round(per_apartment * debt_count, 2)
    percent = round(paid_amount / accrued * 100, 1) if accrued else 0.0
    percent_erc = round(erc_paid / erc_charged * 100, 1) if erc_charged else 0.0

    rows.sort(key=lambda r: (r['apartment'] or 'яяя', r['name'] or ''))
    return {
        'apartments_erc': total_apartments,
        'per_apartment': round(per_apartment, 2),
        'mode': 'tariff' if per_apartment > 0 else 'erc',
        'accrued': accrued,
        'paid_amount': paid_amount,
        'unpaid_amount': unpaid_amount,
        'debt_amount': debt_amount,
        'paid_count': paid_count,
        'debt_count': debt_count,
        'unpaid_count': unpaid_count,
        'no_data_count': no_data_count,
        'percent': percent,
        'percent_erc': percent_erc,
        'erc_charged': round(erc_charged, 2),
        'erc_paid': round(erc_paid, 2),
        'erc_unpaid': round(erc_unpaid, 2),
        'erc_debt': round(erc_debt, 2),
        'period': period.isoformat() if hasattr(period, 'isoformat') else period,
        'rows': rows,
    }


def entrance_payment_stats(entrance, period=None):
    """Начислено/оплачено за месяц по тарифу подъезда (по клиентам ЕРЦ)."""
    periods = _available_periods()
    if period is None and periods:
        period = periods[0]
    tariffs = apartment_tariffs(entrance.building, entrance)
    per_apartment = round(sum(t['amount'] for t in tariffs), 2)
    clients = _entrance_clients(entrance, period)
    data = _payments_summary(clients, per_apartment, period)
    data.update({
        'entrance_id': entrance.id,
        'number': entrance.number,
        'tariffs': tariffs,
        'periods': [p.isoformat() if hasattr(p, 'isoformat') else p for p in periods],
    })
    return data


def building_payment_stats(building, period=None):
    """Начислено/оплачено за месяц по тарифу дома: итог + по подъездам."""
    from django.db.models import Q

    periods = _available_periods()
    if period is None and periods:
        period = periods[0]

    building_tariffs = _active_building_systems(building)
    per_default = round(sum(_tariff_amount(s) for s in building_tariffs), 2)

    entrances = list(BuildingEntrance.objects.filter(building=building).order_by('number'))
    entrance_rows = []
    seen_client_ids = set()
    debtor_rows = []
    for e in entrances:
        st = entrance_payment_stats(e, period)
        for r in st['rows']:
            seen_client_ids.add(r['client_id'])
            if r['status'] == 'debt':
                debtor_rows.append({**r, 'entrance_number': e.number})
        entrance_rows.append({
            'entrance_id': e.id,
            'number': e.number,
            'apartments_erc': st['apartments_erc'],
            'per_apartment': st['per_apartment'],
            'mode': st['mode'],
            'accrued': st['accrued'],
            'paid_amount': st['paid_amount'],
            'unpaid_amount': st['unpaid_amount'],
            'debt_amount': st['debt_amount'],
            'paid_count': st['paid_count'],
            'debt_count': st['debt_count'],
            'unpaid_count': st['unpaid_count'],
            'percent': st['percent'],
            'percent_erc': st['percent_erc'],
            'erc_charged': st['erc_charged'],
            'erc_paid': st['erc_paid'],
            'erc_unpaid': st['erc_unpaid'],
            'erc_debt': st['erc_debt'],
            'period': st['period'],
        })

    # Клиенты дома без привязки к подъезду (или в подъездах без своих тарифов)
    rest_qs = _clients_with_erc(
        Client.objects.filter(Q(building=building)).exclude(personal_account_number=''),
        period,
    )
    rest = [c for c in rest_qs if c.id not in seen_client_ids]
    rest_sum = _payments_summary(rest, per_default, period)
    for r in rest_sum['rows']:
        # для "остальных" клиентов показываем тариф дома
        if not r['per_apartment']:
            r['per_apartment'] = per_default
        if r['status'] == 'debt':
            debtor_rows.append({**r, 'entrance_number': None})

    def _sum(key):
        return round(sum(r[key] for r in entrance_rows) + rest_sum[key], 2)

    accrued = _sum('accrued')
    paid_amount = _sum('paid_amount')
    erc_charged = _sum('erc_charged')
    erc_paid = _sum('erc_paid')
    has_tariff = bool(per_default > 0 or any(r['per_apartment'] > 0 for r in entrance_rows))
    data = {
        'building_id': building.id,
        'address': str(building),
        'period': (period.isoformat() if hasattr(period, 'isoformat') else period)
                  or rest_sum['period'] or next((r['period'] for r in entrance_rows if r.get('period')), None),
        'periods': [p.isoformat() if hasattr(p, 'isoformat') else p for p in periods],
        'apartments_erc': int(_sum('apartments_erc')),
        'per_apartment': per_default,
        'mode': 'tariff' if has_tariff else 'erc',
        'accrued': accrued,
        'paid_amount': paid_amount,
        'unpaid_amount': _sum('unpaid_amount'),
        'debt_amount': _sum('debt_amount'),
        'paid_count': int(_sum('paid_count')),
        'debt_count': int(_sum('debt_count')),
        'unpaid_count': int(_sum('unpaid_count')),
        'percent': round(paid_amount / accrued * 100, 1) if accrued else 0.0,
        'percent_erc': round(erc_paid / erc_charged * 100, 1) if erc_charged else 0.0,
        'erc_charged': erc_charged,
        'erc_paid': erc_paid,
        'erc_unpaid': _sum('erc_unpaid'),
        'erc_debt': _sum('erc_debt'),
        'entrances': entrance_rows,
        'without_entrance': {
            'apartments_erc': rest_sum['apartments_erc'],
            'accrued': rest_sum['accrued'],
            'paid_amount': rest_sum['paid_amount'],
            'debt_amount': rest_sum['debt_amount'],
            'paid_count': rest_sum['paid_count'],
            'debt_count': rest_sum['debt_count'],
            'unpaid_count': rest_sum['unpaid_count'],
            'percent': rest_sum['percent'],
        },
        'rows': rest_sum['rows'],
        'debtors': sorted(debtor_rows, key=lambda r: (str(r.get('entrance_number') or 'яя'), r['apartment'] or 'яяя', r['name'] or '')),
    }
    return data
