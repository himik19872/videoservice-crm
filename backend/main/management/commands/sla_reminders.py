"""
Отправка напоминаний о регламентных сроках заявок.

Запуск вручную:
    python manage.py sla_reminders
    python manage.py sla_reminders --window 120

В боевом режиме вызывается фоновым потоком (см. main/apps.py) каждые 5 минут.
"""

from django.core.management.base import BaseCommand

from main.sla_notifications import send_control_reminders, send_escalations, send_sla_reminders


class Command(BaseCommand):
    help = 'Напоминания о сроках заявок и эскалация просрочек'

    def add_arguments(self, parser):
        parser.add_argument('--window', type=int, default=60,
                            help='Окно в минутах до истечения срока (по умолчанию 60)')

    def handle(self, *args, **options):
        stats = send_sla_reminders(window_minutes=options['window'])
        self.stdout.write(
            f"Проверено заявок: {stats['checked']}, напоминаний: {stats['sent']}, "
            f"получателей: {stats['recipients']}"
        )
        esc = send_escalations()
        self.stdout.write(
            f"Эскалаций: {esc['escalated']} (получателей: {esc['recipients']})"
        )
        ctrl = send_control_reminders()
        self.stdout.write(
            f"Напоминаний по контролю: {ctrl['sent']} (получателей: {ctrl['recipients']})"
        )