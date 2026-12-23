"""Авто-закрытие смен, которые мастер забыл закрыть вечером (после 23:00).

Запускается фоновым потоком (см. main/apps.py) каждые 5 минут.
Вручную:
    python manage.py auto_close_shifts
"""

from django.core.management.base import BaseCommand

from main import shift_service


class Command(BaseCommand):
    help = 'Автоматически закрывает смены, забытые мастерами (после 23:00)'

    def handle(self, *args, **options):
        closed = shift_service.auto_close_shifts()
        self.stdout.write(f'Авто-закрыто смен: {len(closed)}' + (f' (id: {closed})' if closed else ''))
