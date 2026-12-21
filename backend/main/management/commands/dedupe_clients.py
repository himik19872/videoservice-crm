"""Объединение дублей жителей по всем домам (или по одному дому).

Примеры:
    python manage.py dedupe_clients --dry-run            # только отчёт
    python manage.py dedupe_clients                      # по всей базе
    python manage.py dedupe_clients --building 1548      # один дом

Дубли определяются ТОЛЬКО внутри одного дома:
  * одинаковый непустой лицевой счёт;
  * либо одна квартира + одинаковое ФИО + телефон.
Даже при совпадении л/с сверяются квартира, фамилия и телефон — при
расхождении группа пропускается и попадает в список конфликтов.
"""

import logging

from django.core.management.base import BaseCommand

from main.client_merge import dedupe_clients
from main.models import Building, Client

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Объединить дубли жителей (по всей базе или в одном доме)'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='Только показать, ничего не менять')
        parser.add_argument('--building', type=int, default=None,
                            help='ID дома (по умолчанию — вся база)')
        parser.add_argument('--conflicts', type=int, default=10,
                            help='Сколько конфликтных групп показать в выводе')

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        building_id = options['building']
        building = None
        if building_id:
            building = Building.objects.filter(id=building_id).first()
            if not building:
                self.stderr.write(f'Дом {building_id} не найден')
                return

        clients_before = Client.objects.count()

        def progress(done, total):
            if done % 500 == 0:
                logger.warning('[DEDUPE] проверено групп %s/%s', done, total)

        report = dedupe_clients(building=building, dry_run=dry_run, progress=progress)

        scope = f'дом {building_id}' if building else 'вся база'
        self.stdout.write(self.style.WARNING(
            f'{"ПРОВЕРКА" if dry_run else "ОБЪЕДИНЕНИЕ"} ({scope}): '
            f'групп {report["groups_count"]}, конфликтов {report["conflicts_count"]}'
        ))
        if not dry_run:
            clients_after = Client.objects.count()
            self.stdout.write(self.style.SUCCESS(
                f'Объединено карточек: {report["clients_merged"]}; '
                f'жителей было {clients_before}, стало {clients_after}'
            ))
            moved = {k: v for k, v in report['moved'].items() if v}
            if moved:
                self.stdout.write(f'Перенесено: {moved}')

        conflicts = report['conflicts'][:options['conflicts']]
        if conflicts:
            self.stdout.write(self.style.WARNING('\nПропущенные группы (требуют проверки):'))
            for item in conflicts:
                clients = ', '.join(
                    f'{c["name"] or "—"} (кв. {c["apartment"] or "—"}, л/с {c["personal_account"] or "—"})'
                    for c in item['clients']
                )
                self.stdout.write(f'  дом {item["building_id"]}: {item["reason"]} → {clients}')
