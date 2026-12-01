"""
Миграция: чистка старых записей журнала аудита.

До исправления middleware:
  • model_name всегда был «Неизвестно» (ошибка разбора URL);
  • IP был адресом прокси (127.0.0.1 / docker-сеть), а не клиента.

Восстанавливаем название модели по данным записи и убираем «внутренние» IP,
чтобы в журнале не показывалась недостоверная информация.
"""

import re

from django.db import migrations


INTERNAL_IPS = {'127.0.0.1', '::1', '0.0.0.0'}


def is_internal_ip(value):
    if not value:
        return False
    value = str(value)
    if value in INTERNAL_IPS or value == 'localhost':
        return True
    # Docker / локальные сети прокси
    if re.match(r'^172\.(1[6-9]|2\d|3[01])\.', value):
        return True
    return False


def valid_ips(values):
    """Фильтр только по корректным IP: поле ip_address в Postgres имеет тип inet."""
    import ipaddress
    result = []
    for value in values:
        try:
            ipaddress.ip_address(str(value))
            result.append(str(value))
        except ValueError:
            continue
    return result


def detect_model(details, object_repr):
    """Определяет модель по сохранённым деталям записи."""
    details = details or {}
    text = str(object_repr or '')

    if text.startswith('ЗАЯВ-') or 'number' in details or 'order_type' in details:
        return 'Заявка'
    if 'personal_account_number' in details or 'full_name' in details:
        return 'Клиент'
    if 'street_name' in details or 'house_number' in details:
        return 'Дом'
    if 'system_type' in details:
        return 'Система дома'
    if 'equipment_type' in details:
        return 'Оборудование'
    if details.get('count') is not None:
        return 'Импорт'
    return ''


def fix_old_entries(apps, schema_editor):
    AuditLog = apps.get_model('main', 'AuditLog')

    for log in AuditLog.objects.filter(model_name__in=['Неизвестно', '']).iterator():
        detected = detect_model(log.details, log.object_repr)
        update = {}
        if detected:
            update['model_name'] = detected
        if is_internal_ip(log.ip_address):
            update['ip_address'] = None
        if update:
            AuditLog.objects.filter(pk=log.pk).update(**update)

    # Остальным «внутренним» IP тоже не место в журнале.
    # Важно: в Postgres поле имеет тип inet — сравнивать можно только с корректными адресами.
    internal = ['127.0.0.1', '::1', '0.0.0.0',
                '172.17.0.1', '172.18.0.1', '172.19.0.1', '172.20.0.1']
    AuditLog.objects.filter(ip_address__in=valid_ips(internal)).update(ip_address=None)


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0099_auditlog_request_info'),
    ]

    operations = [
        migrations.RunPython(fix_old_entries, noop),
    ]
