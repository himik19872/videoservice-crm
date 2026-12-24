"""
Команда: python manage.py refresh_erc_balances /path/to/file.xlsx --period 2026-10-01
Перечитывает XLSX ЕРЦ и обновляет ТОЛЬКО записи ErcBillingRecord (сальдо, начислено,
оплачено, процент оплаты, кредит). Клиенты, дома и подъезды не трогаются.
Полезна после исправлений в парсере (например, при пересчёте долга с учётом переплаты).
"""

import os
from datetime import datetime

from django.core.management.base import BaseCommand

from main.finance_service import sync_debt_tracking
from main.xlsx_importer import import_erc_update_only


class Command(BaseCommand):
    help = 'Обновляет записи ЕРЦ (сальдо/начислено/оплачено) по XLSX-файлам без изменения клиентов'

    def add_arguments(self, parser):
        parser.add_argument('paths', nargs='+', type=str, help='Путь к файлу(ам) .xlsx или каталогу')
        parser.add_argument('--period', type=str, required=True, help='Период YYYY-MM-DD')

    def handle(self, *args, **options):
        period = datetime.strptime(options['period'], '%Y-%m-%d').date()
        files = []
        for p in options['paths']:
            if os.path.isdir(p):
                for fn in sorted(os.listdir(p)):
                    if fn.lower().endswith(('.xlsx', '.xlsm')) and not fn.startswith('~'):
                        files.append(os.path.join(p, fn))
            elif os.path.isfile(p):
                files.append(p)

        for path in files:
            try:
                stats = import_erc_update_only(path, period_date=period)
            except Exception as e:  # noqa: BLE001
                self.stderr.write(self.style.ERROR(f'{os.path.basename(path)}: ошибка {e}'))
                continue
            self.stdout.write(self.style.SUCCESS(
                f'{os.path.basename(path)}: +{stats.get("erc_created", 0)} ~{stats.get("erc_updated", 0)}'
            ))

        res = sync_debt_tracking()
        self.stdout.write(self.style.SUCCESS(
            f'Сроки долга: зафиксировано {res["set"]}, сброшено {res["cleared"]}'
        ))
        self.stdout.write(self.style.SUCCESS('ГОТОВО'))
