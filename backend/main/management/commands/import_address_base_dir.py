"""Импорт всех Excel-файлов адресной базы из папки (для сервера/CI).

Пример:
    python manage.py import_address_base_dir /app/host/baza --user admin
"""
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from main.address_base_importer import import_address_base


class Command(BaseCommand):
    help = 'Импортирует все .xlsx/.xls адресной базы из указанной папки'

    def add_arguments(self, parser):
        parser.add_argument('directory', help='Папка с Excel-файлами')
        parser.add_argument('--user', default=None, help='Логин сотрудника для applied_by')
        parser.add_argument('--dry-run', action='store_true', help='Только разбор, без записи')

    def handle(self, *args, **options):
        directory = Path(options['directory'])
        if not directory.is_dir():
            raise CommandError(f'Папка не найдена: {directory}')

        user = None
        if options['user']:
            user = get_user_model().objects.filter(username=options['user']).first()
            if not user:
                raise CommandError(f'Пользователь не найден: {options["user"]}')

        files = sorted(
            p for p in directory.iterdir()
            if p.suffix.lower() in ('.xlsx', '.xls') and not p.name.startswith('~$')
        )
        if not files:
            raise CommandError('В папке нет .xlsx/.xls файлов')

        total = {
            'files': 0, 'rows': 0, 'buildings_created': 0, 'buildings_updated': 0,
            'buildings_deleted': 0, 'entrances_created': 0, 'entrances_updated': 0,
            'entrances_deleted': 0, 'rows_saved': 0, 'skipped': 0,
        }
        self.stdout.write(f'Файлов: {len(files)}')

        for path in files:
            self.stdout.write(f'\n→ {path.name}')
            try:
                stats = import_address_base(path.read_bytes(), path.name, user,
                                            dry_run=options['dry_run'])
            except Exception as exc:  # noqa: BLE001
                self.stderr.write(f'  ОШИБКА: {exc}')
                continue

            if not stats.get('success'):
                self.stderr.write(f'  {stats.get("error", "не распознан")}')
                continue

            total['files'] += 1
            total['rows'] += stats.get('total_rows', 0)
            for key in ('buildings_created', 'buildings_updated', 'buildings_deleted',
                        'entrances_created', 'entrances_updated', 'entrances_deleted',
                        'rows_saved', 'skipped'):
                total[key] += stats.get(key, 0) or 0

            self.stdout.write(
                f"  строк={stats.get('total_rows', 0)} "
                f"домов +{stats.get('buildings_created', 0)}/~{stats.get('buildings_updated', 0)}/-{stats.get('buildings_deleted', 0)} "
                f"подъездов +{stats.get('entrances_created', 0)}/~{stats.get('entrances_updated', 0)}/-{stats.get('entrances_deleted', 0)}"
            )
            for err in (stats.get('errors') or [])[:5]:
                self.stderr.write(f'  ! {err}')

        self.stdout.write('\n=== ИТОГО ===')
        for key, value in total.items():
            self.stdout.write(f'{key}: {value}')
        if options['dry_run']:
            self.stdout.write('РЕЖИМ DRY-RUN: в БД ничего не записано')
