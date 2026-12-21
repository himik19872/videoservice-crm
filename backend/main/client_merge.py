"""Слияние дублирующихся карточек клиентов.

Появляются после импорта разных выгрузок (ЕРЦ, ТСЖ, адресная база): один и
тот же житель заводится дважды — с одинаковым лицевым счётом или с
одинаковыми ФИО/телефоном в одной квартире.

Правила совпадения (консервативные, чтобы не склеить разных людей):
  1. совпадает НЕПУСТОЙ лицевой счёт;
  2. либо: одна квартира + одинаковое нормализованное ФИО (не «Не определено»
     и не «Квартира N») + одинаковый непустой телефон.

При слиянии все связанные объекты (заявки, оборудование, платежи, комментарии,
сметы, звонки) переносятся на оставляемую карточку, пустые поля заполняются.
"""

import re

from django.db import transaction

from .models import (
    AsteriskCallRecording, CallLog, Client, ClientCommentHistory,
    CommercialEstimate, Equipment, InventoryMovement, Order,
    OutgoingInvoice, PaymentRecord,
)


def norm_text(value: str) -> str:
    v = re.sub(r'\s+', ' ', (value or '')).strip().lower().replace('ё', 'е')
    return v


def norm_name(value: str) -> str:
    """ФИО без лишних символов. «Иванов И. И.» → «иванов и и»."""
    v = re.sub(r'[^0-9a-zа-я]+', ' ', (value or '').lower().replace('ё', 'е'))
    return re.sub(r'\s+', ' ', v).strip()


def norm_phone(value: str) -> str:
    digits = re.sub(r'\D', '', value or '')
    return digits[-10:] if len(digits) >= 10 else digits


def norm_flat(value: str) -> str:
    v = re.sub(r'\s+', '', (value or '')).lower()
    m = re.match(r'^0*(\d+)(.*)$', v)
    return (m.group(1) + m.group(2)) if m else v


_PLACEHOLDER_NAMES = ('', 'не определено', 'не определён', 'нет данных', '-')


def _name_is_placeholder(name: str) -> bool:
    n = norm_name(name)
    if n in _PLACEHOLDER_NAMES:
        return True
    return bool(re.match(r'^квартира\s*\d+', n))


def _dup_key(client) -> tuple:
    """Ключ группировки. None — сравнивать нельзя (мало данных).

    Дом входит в ключ: жителей из РАЗНЫХ домов (даже очень похожих)
    не склеиваем никогда — сначала надо объединить сами дома.
    """
    if not client.building_id:
        return None
    acc = (client.personal_account_number or '').strip()
    if acc:
        return ('acc', client.building_id, acc)
    if _name_is_placeholder(client.name):
        return None
    phone = norm_phone(client.phone)
    if not phone:
        return None
    flat = norm_flat(client.apartment)
    if not flat:
        return None
    return ('flat', client.building_id, flat, norm_name(client.name), phone)


def _first_word(value: str) -> str:
    words = norm_name(value).split()
    return words[0] if words else ''


def _conflict_reason(clients) -> str:
    """Почему группу нельзя сливать автоматически (пустая строка — можно).

    Даже при одинаковом лицевом счёте сверяем квартиру, фамилию и телефон:
    в базе бывают опечатки и «съехавшие» л/с.
    """
    flats = {norm_flat(c.apartment) for c in clients if norm_flat(c.apartment)}
    if len(flats) > 1:
        return f'разные квартиры: {", ".join(sorted(flats))}'

    # Фамилии: сравниваем только если у обеих карточек есть нормальное ФИО
    surnames = {
        _first_word(c.name) for c in clients
        if not _name_is_placeholder(c.name) and _first_word(c.name)
    }
    if len(surnames) > 1:
        return f'разные фамилии: {", ".join(sorted(surnames))}'

    # Телефоны: если у обеих карточек заполнены и различаются — подозрительно
    phones = {norm_phone(c.phone) for c in clients if norm_phone(c.phone)}
    if len(phones) > 1:
        return f'разные телефоны: {", ".join(sorted(phones))}'
    return ''


def _score(client) -> tuple:
    """Чем больше, тем «лучше» карточка для сохранения."""
    return (
        Order.objects.filter(client=client).count(),
        bool((client.phone or '').strip()),
        bool(client.tariff_id),
        bool((client.personal_account_number or '').strip()),
        -client.id,
    )


def _fill_empty_fields(keeper, dup) -> None:
    """Переносит непустые данные дубля в пустые поля основной карточки."""
    simple_fields = [
        'phone', 'email', 'address', 'apartment', 'district',
        'personal_account_number', 'comment', 'notes', 'director_name',
        'inn', 'kpp', 'ogrn', 'legal_address', 'bank_name', 'bik',
        'corr_account', 'settlement_account',
    ]
    changed = []
    for field in simple_fields:
        if not getattr(keeper, field) and getattr(dup, field):
            setattr(keeper, field, getattr(dup, field))
            changed.append(field)
    for field in ('region', 'entrance', 'apartment_obj', 'building',
                  'tariff', 'management_company'):
        if not getattr(keeper, f'{field}_id') and getattr(dup, f'{field}_id'):
            setattr(keeper, field, getattr(dup, field))
            changed.append(field)
    if not keeper.erc_enabled and dup.erc_enabled:
        keeper.erc_enabled = True
        changed.append('erc_enabled')
    if keeper.is_active is False and dup.is_active:
        keeper.is_active = True
        changed.append('is_active')
    if changed:
        keeper.save(update_fields=changed)


def merge_clients(keeper: Client, dup: Client) -> dict:
    """Сливает dup в keeper. Возвращает счётчики перенесённых объектов."""
    if keeper.id == dup.id:
        return {}
    stats = {
        'orders': Order.objects.filter(client=dup).update(client=keeper),
        'equipment': Equipment.objects.filter(client=dup).update(client=keeper),
        'payments': PaymentRecord.objects.filter(client=dup).update(client=keeper),
        'comments': ClientCommentHistory.objects.filter(client=dup).update(client=keeper),
        'inventory': InventoryMovement.objects.filter(client=dup).update(client=keeper),
        'estimates': CommercialEstimate.objects.filter(client=dup).update(client=keeper),
        'call_recordings': AsteriskCallRecording.objects.filter(client=dup).update(client=keeper),
        'call_logs': CallLog.objects.filter(client=dup).update(client=keeper),
        'invoices': OutgoingInvoice.objects.filter(to_client=dup).update(to_client=keeper),
    }
    _fill_empty_fields(keeper, dup)
    dup.delete()
    return {k: v for k, v in stats.items() if v}


def find_duplicate_groups(building=None):
    """Группы дублей: список {'key', 'clients': [Client, ...]}."""
    qs = Client.objects.all()
    if building is not None:
        qs = qs.filter(building=building)
    groups = {}
    for client in qs.only(
        'id', 'name', 'phone', 'apartment', 'personal_account_number',
        'building_id', 'is_active',
    ).iterator():
        key = _dup_key(client)
        if key:
            groups.setdefault(key, []).append(client)
    return [
        {'key': key, 'clients': clients}
        for key, clients in groups.items() if len(clients) > 1
    ]


def dedupe_clients(building=None, dry_run=True, progress=None):
    """Объединяет дубли клиентов (в доме или во всей базе).

    dry_run=True — только отчёт, ничего не меняется.
    Группы с конфликтом (разные квартиры/фамилии/телефоны) НЕ сливаются —
    попадают в report['conflicts'] для ручной проверки.
    progress(done, total) — колбэк для логов длинного прогона.
    """
    groups = find_duplicate_groups(building)
    report = {
        'groups': [],
        'conflicts': [],
        'groups_count': len(groups),
        'conflicts_count': 0,
        'clients_merged': 0,
        'moved': {'orders': 0, 'equipment': 0, 'payments': 0,
                  'comments': 0, 'inventory': 0, 'estimates': 0,
                  'call_recordings': 0, 'call_logs': 0, 'invoices': 0},
    }
    for index, group in enumerate(groups, start=1):
        clients = sorted(group['clients'], key=_score, reverse=True)
        keeper = clients[0]
        dupes = clients[1:]

        conflict = _conflict_reason(group['clients'])
        if conflict:
            report['conflicts_count'] += 1
            if len(report['conflicts']) < 500:
                report['conflicts'].append({
                    'building_id': keeper.building_id,
                    'reason': conflict,
                    'clients': [
                        {'id': c.id, 'name': c.name, 'apartment': c.apartment,
                         'phone': c.phone,
                         'personal_account': c.personal_account_number}
                        for c in clients
                    ],
                })
            if progress:
                progress(index, len(groups))
            continue

        item = {
            'key': group['key'][0],
            'keeper': {
                'id': keeper.id, 'name': keeper.name,
                'apartment': keeper.apartment, 'phone': keeper.phone,
                'personal_account': keeper.personal_account_number,
            },
            'duplicates': [
                {
                    'id': c.id, 'name': c.name, 'apartment': c.apartment,
                    'phone': c.phone, 'personal_account': c.personal_account_number,
                } for c in dupes
            ],
        }
        if not dry_run:
            with transaction.atomic():
                for dup in dupes:
                    moved = merge_clients(keeper, dup)
                    for k, v in moved.items():
                        report['moved'][k] = report['moved'].get(k, 0) + v
                    report['clients_merged'] += 1
        if len(report['groups']) < 500:
            report['groups'].append(item)
        if progress:
            progress(index, len(groups))

    return report
