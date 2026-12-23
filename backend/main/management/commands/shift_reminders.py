"""Утренние напоминания мастерам «откройте смену» (с 09:00, не чаще раза в день).

Запускается фоновым потоком (см. main/apps.py) каждые 5 минут.
Вручную:
    python manage.py shift_reminders
"""

from django.core.management.base import BaseCommand

from main import shift_service


class Command(BaseCommand):
    help = 'Push-напоминания мастерам об открытии смены'

    def handle(self, *args, **options):
        res = shift_service.send_shift_reminders()
        self.stdout.write(f'Отправлено напоминаний: {res.get("sent", 0)}' + (
            f' ({res["skipped"]})' if res.get('skipped') else ''
        ))
