"""Перенос комментариев адресной базы на старые дома-дубли.

Импорт адресной базы иногда не находит уже существующий дом, потому что
адрес записан иначе: «Санкт-Петербург / Парковая (Петергоф) / 18» против
«Петергоф / Парковая / 18». В результате комментарий попадает на новый
дом, а клиенты остаются на старом дубле и комментария не видят.

Команда находит такие дома и переносит в них блок [Адресная база].
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from main.address_base_importer import (
    _house_parts,
    _locality_matches,
    _merge_building_notes,
    _norm,
    combine_comments,
    street_key,
    street_locality_hint,
    street_similarity,
)
from main.models import AddressBaseRow, Building, Client

STREET_MARK = '[Адресная база]'


def _score(building, row):
    """Оценка соответствия строки адресной базы дому. None — не подходит."""
    bh, b_korp, b_struct, b_lit = _house_parts(building.house_number)
    korp = _norm(building.building_number) or b_korp
    lit = (_norm(building.liter) or b_lit or '').upper()

    rh, r_korp, r_struct, r_lit = _house_parts(row['house'])
    r_korp = _norm(row['building_number']) or r_korp
    r_lit = (_norm(row['liter']) or r_lit or '').upper()

    score = 0
    # корпус: если он есть хотя бы с одной стороны, он должен совпасть
    if korp and r_korp:
        if korp != r_korp:
            return None
    elif korp and not r_korp:
        score -= 1
    elif not korp and r_korp:
        return None  # весь дом против одного корпуса — не рискуем

    if lit and r_lit and lit != r_lit:
        return None
    if lit and not r_lit:
        score -= 1
    if not lit and r_lit:
        score -= 1
    # строения внутри корпуса (20к3стр1…9) — сразу несколько кандидатов
    if b_struct and r_struct and b_struct != r_struct:
        return None

    kb = street_key(building.street_name)
    kr = street_key(row['street'])
    if not kb and not kr:
        # деревни без улиц: адрес = населённый пункт + дом
        ns0 = _norm(row['settlement'])
        if not (_locality_matches(row['settlement'], building.city, building.district)
                or (ns0 and ns0 in street_locality_hint(building.city))):
            return None
        score += 2
    else:
        similarity = street_similarity(kb, kr)
        if not similarity:
            return None
        score += similarity

    ns = _norm(row['settlement'])
    hints = street_locality_hint(building.street_name) + street_locality_hint(building.city)
    locality = 2 if (
        _locality_matches(row['settlement'], building.city, building.district)
        or (ns and ns in hints)
    ) else 0
    if not locality and score < 4:
        return None
    return score + locality


class Command(BaseCommand):
    help = 'Перенести комментарии адресной базы на старые дома-дубли'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='только показать, ничего не записывать')
        parser.add_argument('--samples', type=int, default=15, help='сколько примеров вывести')

    def handle(self, *args, **options):
        dry = options['dry_run']
        samples = options['samples']

        rows = list(
            AddressBaseRow.objects.exclude(house='')
            .exclude(building_comment='')
            .values('house', 'building_number', 'liter', 'settlement', 'street', 'building_comment')
        )
        index = {}
        for row in rows:
            core = _house_parts(row['house'])[0]
            if core:
                index.setdefault(core, []).append(row)

        targets = (
            Building.objects.exclude(notes__contains=STREET_MARK)
            .exclude(house_number='')
            .exclude(house_number__isnull=True)
        )

        stats = {
            'buildings_checked': 0,
            'matched': 0,
            'grouped': 0,
            'no_row': 0,
            'clients_affected': 0,
        }
        shown = 0
        planned = []

        for building in targets.only('id', 'city', 'district', 'street_name',
                                     'house_number', 'building_number', 'liter',
                                     'notes').iterator(chunk_size=500):
            stats['buildings_checked'] += 1
            candidates = []
            core = _house_parts(building.house_number)[0]
            if core:
                candidates = index.get(core, [])
            if not candidates:
                stats['no_row'] += 1
                continue

            scored = []
            for row in candidates:
                score = _score(building, row)
                if score is not None:
                    scored.append((score, row))
            if not scored:
                stats['no_row'] += 1
                continue

            scored.sort(key=lambda x: x[0], reverse=True)
            best = scored[0][0]
            top = [row for score, row in scored if score == best]
            if len(top) > 1:
                stats['grouped'] += 1
            planned.append((building, combine_comments([row['building_comment'] for row in top])))

        stats['matched'] = len(planned)

        for building, comment in planned:
            if shown < samples:
                shown += 1
                first = next((ln for ln in (comment or '').splitlines()
                              if ln and not ln.startswith('[')), '')
                self.stdout.write(
                    f"  ~ {building.city} / {building.street_name} "
                    f"{building.house_number} {building.building_number or ''}".strip()
                    + f"  →  {first[:90]}"
                )

        if dry:
            self.stdout.write(self.style.WARNING('РЕЖИМ DRY-RUN: в БД ничего не записано'))
        else:
            ids = []
            with transaction.atomic():
                for building, comment in planned:
                    building.notes = _merge_building_notes(building.notes, comment)
                    building.save(update_fields=['notes'])
                    ids.append(building.id)
            stats['clients_affected'] = Client.objects.filter(building_id__in=ids).count()

        if dry:
            stats['clients_affected'] = Client.objects.filter(
                building_id__in=[b.id for b, _ in planned]
            ).count()

        self.stdout.write('\n=== ИТОГО ===')
        for key, value in stats.items():
            self.stdout.write(f'{key}: {value}')
