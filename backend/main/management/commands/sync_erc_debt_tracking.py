"""
Команда: python manage.py sync_erc_debt_tracking
Фиксирует дату начала просрочки по ЕРЦ (Client.erc_debt_since), по ней
считается срок долга и предупреждение «долг 3 месяца и больше».

Запускать после каждого импорта ЕРЦ.
"""

from django.core.management.base import BaseCommand

from main.finance_service import sync_debt_tracking


class Command(BaseCommand):
    help = 'Обновляет Client.erc_debt_since по последним ЕРЦ-записям'

    def handle(self, *args, **options):
        res = sync_debt_tracking()
        self.stdout.write(self.style.SUCCESS(
            f'Просрочка зафиксирована: {res["set"]}, погашено/сброшено: {res["cleared"]}'
        ))
