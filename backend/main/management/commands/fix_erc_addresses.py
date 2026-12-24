"""Исправление адресов клиентов, импортированных из ЕИРЦ ЛО с ошибкой разбора
домов с корпусом / строением / литерой / дробным номером.

Раньше импорт не понимал записи вида:
  «Горбунки д, -, 14 корп.1, 1»            → дом 14 корп. 1, кв. 1
  «Красное Село г, Гатчинское шоссе ул, 60 корп. 2 строение 1, 25»
  «Большая Ижора гп, Нагорная ул, 15/1 корп.А, 7»
и ставил номером дома номер квартиры (кв. 6 → «Горбунки, д. 6», а не «д. 14 корп. 3, кв. 6»).

Команда перечитывает исходный xlsx (колонка B — лицевой счёт,
колонка F — адрес), заново разбирает адреса исправленным парсером и
переносит клиентов в правильные дома/квартиры. Затем убирает дубли домов
(одинаковые город + дом + корпус) и пустые «дома-квартиры», созданные
прежним импортом.

Запуск:
    python manage.py fix_erc_addresses --file /app/тест-ипорт/<файл>.xlsx --dry-run
    python manage.py fix_erc_addresses --file /app/тест-ипорт/<файл>.xlsx
"""
import re
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from main.models import (
    Apartment, BewardDevice, Building, BuildingEntrance, BuildingSystem,
    Client, Order,
)

# Признаки «сложного» адреса, который прежний парсер разбирал неправильно
COMPLEX_RE = re.compile(r'корп|строен|стр\.|лит\.|/', re.IGNORECASE)

TYPE_LABEL = {
    'street': 'ул.', 'avenue': 'пр-кт', 'lane': 'пер.',
    'boulevard': 'б-р', 'highway': 'ш.', 'square': 'пл.',
    'embankment': 'наб.', 'passage': 'проезд', 'alley': 'аллея',
    'microdistrict': 'мкр.',
}


class Command(BaseCommand):
    help = 'Исправить адреса клиентов ЕИРЦ ЛО (дома с корпусом/строением/литерой/дробью)'

    def add_arguments(self, parser):
        parser.add_argument('--file', required=True, help='Путь к xlsx (внутри контейнера)')
        parser.add_argument('--dry-run', action='store_true', help='Только показать, что будет сделано')
        parser.add_argument('--city', default='', help='Ограничить одним городом (например, Горбунки)')

    # ── вспомогательное ───────────────────────────────────────────────
    @staticmethod
    def _format_address(city, parsed):
        parts = [f'г. {city}']
        if parsed.get('region'):
            parts.append(parsed['region'])
        if parsed.get('district'):
            parts.append(parsed['district'])
        street = (parsed.get('street') or '').strip()
        if street:
            parts.append(f"{TYPE_LABEL.get(parsed.get('street_type') or 'street', 'ул.')} {street}")
        house = (parsed.get('house') or '').strip()
        if house:
            h = f'д. {house}'
            corp = (parsed.get('building') or '').strip()
            if corp:
                h += f' корп. {corp}'
            parts.append(h)
        apt = (parsed.get('apartment') or '').strip()
        if apt:
            parts.append(f'кв. {apt}')
        return ', '.join(parts)

    @staticmethod
    def _format_from_building(building, apartment):
        """Адресная строка по дому (в том же виде, что делает импорт)."""
        parts = [f'г. {building.city}']
        if building.district:
            parts.append(building.district)
        street = (building.street_name or '').strip()
        if street:
            parts.append(
                f"{TYPE_LABEL.get(building.street_type or 'street', 'ул.')} {street}"
            )
        if building.house_number:
            h = f'д. {building.house_number}'
            if (building.building_number or '').strip():
                h += f' корп. {building.building_number}'
            parts.append(h)
        if apartment:
            parts.append(f'кв. {apartment}')
        return ', '.join(parts)

    @staticmethod
    def _rank_buildings(cands):
        """Порядок выбора основного дома среди дублей.

        1) дом из адресной базы (там контакты, подъезды, оборудование);
        2) дом, в котором уже есть клиенты;
        3) меньший id.
        """
        counts = defaultdict(int)
        ids = [b.id for b in cands]
        for row in Client.objects.filter(building_id__in=ids).values('building_id'):
            counts[row['building_id']] += 1

        def rank(b):
            is_ab = 'Адресная база' in (b.notes or '')
            return (0 if is_ab else 1, 0 if counts.get(b.id, 0) > 0 else 1, b.id)

        return sorted(cands, key=rank)

    @classmethod
    def _find_building(cls, city, parsed):
        """Ищем дом «город + дом + корпус» (улица не важна — дубли бывают с ней и без неё)."""
        house = (parsed.get('house') or '').strip()
        corp = (parsed.get('building') or '').strip()

        qs = Building.objects.filter(city__iexact=city, house_number=house)
        qs = qs.filter(building_number=corp) if corp else qs.filter(building_number='')
        cands = list(qs)
        if not cands:
            return None
        return cls._rank_buildings(cands)[0]

    @staticmethod
    def _ensure_entrance(building, number=1):
        ent, _ = BuildingEntrance.objects.get_or_create(
            building=building, number=number, defaults={'apartments_count': 0},
        )
        return ent

    def _ensure_apartment(self, building, number, entrance):
        apt, created = Apartment.objects.get_or_create(
            building=building, number=number, defaults={'entrance': entrance},
        )
        if entrance and not apt.entrance_id:
            apt.entrance = entrance
            apt.save(update_fields=['entrance'])
        return apt

    # ── основная логика ───────────────────────────────────────────────
    def handle(self, *args, **opts):
        from openpyxl import load_workbook
        from main.xlsx_importer import _parse_erc_address, _get_or_create_region

        dry = opts['dry_run']
        city_filter = (opts['city'] or '').strip().lower()

        wb = load_workbook(opts['file'], read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]

        stats = Counter()
        cities = set()
        fake_houses = defaultdict(set)   # city(lower) → номера «домов-квартир»
        real_houses = defaultdict(set)   # city(lower) → настоящие номера домов
        city_streets = defaultdict(Counter)  # city(lower) → частота улиц в файле
        touched_keys = set()             # (city_lower, house, corp)
        samples = []
        not_found = []

        for row in ws.iter_rows(min_row=1, values_only=True):
            if not row or len(row) < 6:
                continue
            pa = str(row[1] or '').strip()
            raw = str(row[5] or '').strip()
            if not pa or not raw:
                continue

            parsed = _parse_erc_address(raw)
            city = (parsed.get('city') or '').strip()
            if not city:
                continue
            if city_filter and city.lower() != city_filter:
                continue

            house = (parsed.get('house') or '').strip()
            corp = (parsed.get('building') or '').strip()
            apt = (parsed.get('apartment') or '').strip()
            city_streets[city.lower()][(parsed.get('street') or '').strip().lower()] += 1

            if not COMPLEX_RE.search(raw):
                if house:
                    real_houses[city.lower()].add(house)
                continue

            if not house or not apt:
                stats['skipped_parse'] += 1
                continue

            cities.add(city)
            fake_houses[city.lower()].add(apt)

            client = Client.objects.select_related('building').filter(
                personal_account_number=pa,
            ).first()
            if not client:
                stats['client_not_found'] += 1
                if len(not_found) < 20:
                    not_found.append((pa, raw))
                continue

            old_building = client.building
            target = self._find_building(city, parsed)

            already_ok = (
                old_building is not None and target is not None
                and old_building.id == target.id
                and (client.apartment or '') == apt
                and client.apartment_obj_id is not None
            )
            if already_ok:
                stats['already_ok'] += 1
                touched_keys.add((city.lower(), house, corp))
                continue

            if dry:
                stats['would_move'] += 1
                if len(samples) < 20:
                    samples.append((pa, raw, str(old_building), str(target) if target else '— новый дом —'))
                touched_keys.add((city.lower(), house, corp))
                continue

            with transaction.atomic():
                if target is None:
                    region = (
                        (old_building.region if old_building and old_building.region_id else None)
                        or client.region
                        or _get_or_create_region(city, parsed.get('region') or '')
                    )
                    target = Building.objects.create(
                        region=region,
                        city=city,
                        district=parsed.get('district') or '',
                        street_name=parsed.get('street') or '',
                        street_type=parsed.get('street_type') or 'street',
                        house_number=house,
                        building_number=corp,
                        management_company=(old_building.management_company if old_building else '') or '',
                        management_company_fk=(old_building.management_company_fk if old_building else None),
                    )
                    stats['buildings_created'] += 1

                entrance = self._ensure_entrance(target, 1)
                apt_obj = self._ensure_apartment(target, apt, entrance)

                client.building = target
                client.apartment = apt
                client.apartment_obj = apt_obj
                client.entrance = entrance
                if not client.region_id and target.region_id:
                    client.region = target.region
                client.address = self._format_address(city, parsed)
                client.save(update_fields=[
                    'building', 'apartment', 'apartment_obj', 'entrance', 'region', 'address',
                ])

            stats['moved'] += 1
            touched_keys.add((city.lower(), house, corp))

        # ── Дубли домов (одинаковые город + улица + дом + корпус) ──────
        deleted_dups = 0
        dup_samples = []

        def norm_street(name, city_key):
            s = (name or '').strip().lower()
            s = re.sub(
                r'\b(ул|улица|шоссе|ш|пр-кт|проспект|пер|переулок|б-р|бульвар|'
                r'наб|набережная|проезд|пл|площадь|аллея|мкр|микрорайон)\.?\b',
                '', s,
            )
            s = re.sub(r'[\s\.\-,]+', ' ', s).strip()
            if not s or s == city_key:
                return ''
            return s

        for city_key in sorted(cities):
            city_key = city_key.lower()

            groups = defaultdict(list)
            for b in Building.objects.filter(city__iexact=city_key):
                st_key = norm_street(b.street_name, city_key)
                groups[(st_key, b.house_number, (b.building_number or '').strip(),
                        (b.liter or '').strip())].append(b)

            for key, group in sorted(groups.items()):
                if len(group) < 2:
                    continue
                canon = self._rank_buildings(group)[0]
                for other in self._rank_buildings(group)[1:]:
                    if dry:
                        stats['dups_found'] += 1
                        if len(dup_samples) < 20:
                            dup_samples.append((str(other), str(canon)))
                        continue
                    self._merge_into(other, canon, stats)
                    deleted_dups += 1

        # ── Удаляем пустые «дома-квартиры», созданные ошибочным импортом ──
        deleted_fake = 0
        for city_key, houses in fake_houses.items():
            fake = houses - real_houses.get(city_key, set())
            if not fake:
                continue
            for b in Building.objects.filter(city__iexact=city_key, house_number__in=list(fake)):
                # дома из адресной базы не трогаем — они настоящие
                if 'Адресная база' in (b.notes or ''):
                    continue
                if Client.objects.filter(building=b).exists():
                    continue
                if Order.objects.filter(building=b).exists():
                    continue
                if BewardDevice.objects.filter(building=b).exists():
                    continue
                if BuildingSystem.objects.filter(building=b).exists():
                    continue
                if not dry:
                    b.delete()
                deleted_fake += 1

        # ── Отчёт ─────────────────────────────────────────────────────
        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING(
            'ИТОГ' + (' (dry-run, ничего не изменено)' if dry else '')
        ))
        if dry:
            self.stdout.write(f'  клиентов к переносу: {stats["would_move"]}')
            self.stdout.write(f'  дублей домов: {stats["dups_found"]}')
        else:
            self.stdout.write(f'  перенесено клиентов: {stats["moved"]}')
            self.stdout.write(f'  создано домов: {stats["buildings_created"]}')
            self.stdout.write(f'  объединено дублей домов: {deleted_dups}')
        self.stdout.write(f'  пустых «домов-квартир» к удалению: {deleted_fake}')
        self.stdout.write(f'  уже было корректно: {stats["already_ok"]}')
        self.stdout.write(f'  клиент по л/с не найден: {stats["client_not_found"]}')
        self.stdout.write(f'  не разобралось: {stats["skipped_parse"]}')
        if samples:
            self.stdout.write('')
            self.stdout.write('Примеры переносов:')
            for pa, raw, old, new in samples:
                self.stdout.write(f'  л/с {pa}: {raw}')
                self.stdout.write(f'      {old}  →  {new}')
        if dup_samples:
            self.stdout.write('')
            self.stdout.write('Дубли домов (будут объединены/удалены):')
            for a, b in dup_samples:
                self.stdout.write(f'  {a}  →  {b}')
        if not_found:
            self.stdout.write('')
            self.stdout.write('Не найдены клиенты (первые 20):')
            for pa, raw in not_found:
                self.stdout.write(f'  {pa}: {raw}')

    # ── слияние дома-дубля в канонический ────────────────────────────
    def _merge_into(self, other, canon, stats):
        """Перенести клиентов/подъезды/квартиры/заявки из other в canon и удалить other."""
        if BewardDevice.objects.filter(building=other).exists():
            self.stdout.write(self.style.WARNING(
                f'  пропуск слияния: у дома #{other.id} ({other}) есть камеры/панели'
            ))
            return 0
        if BuildingSystem.objects.filter(building=other).exists():
            self.stdout.write(self.style.WARNING(
                f'  пропуск слияния: у дома #{other.id} ({other}) есть системы'
            ))
            return 0

        moved = 0
        ent_map = {}
        for e in BuildingEntrance.objects.filter(building=other):
            target, _ = BuildingEntrance.objects.get_or_create(
                building=canon, number=e.number,
                defaults={
                    'apartment_from': e.apartment_from,
                    'apartment_to': e.apartment_to,
                    'apartments_count': e.apartments_count,
                    'ip_address': e.ip_address,
                    'access_code': e.access_code,
                    'programming_code': e.programming_code,
                    'contact_name': e.contact_name,
                    'contact_phone': e.contact_phone,
                    'contact_role': e.contact_role,
                    'notes': e.notes,
                },
            )
            ent_map[e.id] = target.id

        apt_map = {}
        for a in Apartment.objects.filter(building=other):
            new_ent = ent_map.get(a.entrance_id) if a.entrance_id else None
            target, created = Apartment.objects.get_or_create(
                building=canon, number=a.number, defaults={'entrance_id': new_ent},
            )
            if not created and new_ent and not target.entrance_id:
                target.entrance_id = new_ent
                target.save(update_fields=['entrance'])
            apt_map[a.id] = target.id

        for c in Client.objects.filter(building=other):
            c.building = canon
            if c.entrance_id in ent_map:
                c.entrance_id = ent_map[c.entrance_id]
            if c.apartment_obj_id in apt_map:
                c.apartment_obj_id = apt_map[c.apartment_obj_id]
            c.address = self._format_from_building(canon, c.apartment)
            c.save(update_fields=['building', 'entrance', 'apartment_obj', 'address'])
            moved += 1

        Order.objects.filter(building=other).update(building=canon)
        other.delete()
        stats['clients_merged'] += moved
        return moved
