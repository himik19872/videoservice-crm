"""Сверка импорта ЕРЦ ЛО с базой по лицевым счетам.

Для каждой строки исходного xlsx (колонка B — лицевой счёт, C — ФИО,
F — адрес) ищет клиента в CRM и сравнивает адрес (город, улица, дом,
корпус, квартира) и ФИО. Показывает расхождения — где импорт «разъехался»
с исходным файлом.

Запуск:
    python manage.py check_erc_import --file /app/тест-ипорт/<файл>.xlsx
    python manage.py check_erc_import --file ... --city Горбунки --limit 50
"""
import re
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand

from main.models import Building, Client

STREET_WORDS = re.compile(
    r'\b(ул|улица|шоссе|ш|пр-кт|проспект|пер|переулок|б-р|бульвар|'
    r'наб|набережная|проезд|пл|площадь|аллея|мкр|микрорайон)\.?\b'
)


def _norm_text(value):
    return re.sub(r'\s+', ' ', (value or '')).strip().lower().replace('ё', 'е')


def _norm_street(value, city):
    """Нормализованное название улицы: '' — улицы нет (или записано название НП)."""
    s = _norm_text(value)
    s = STREET_WORDS.sub(' ', s)
    s = re.sub(r'[\s.,-]+', ' ', s).strip()
    if not s or s == _norm_text(city):
        return ''
    return s


def _norm_flat(value):
    """Квартира/дом: «05» → «5», «12А» → «12а»."""
    v = re.sub(r'\s+', '', (value or '')).lower().replace('ё', 'е')
    m = re.match(r'^0*(\d+)(.*)$', v)
    return (m.group(1) + m.group(2)) if m else v


def _norm_corp(value):
    return re.sub(r'\s+', '', (value or '')).lower()


def _name_parts(value):
    """(фамилия, [инициалы/начала имён]) — для сравнения ФИО."""
    words = [w for w in re.split(r'[^0-9A-Za-zА-Яа-яЁё]+', (value or '').lower().replace('ё', 'е')) if w]
    if not words:
        return '', []
    return words[0], words[1:]


def _names_match(a, b):
    sa, ra = _name_parts(a)
    sb, rb = _name_parts(b)
    if not sa or not sb:
        return True  # нечего сравнивать
    if sa != sb and not (sa.startswith(sb) or sb.startswith(sa)):
        return False
    # имена/отчества: сравниваем только когда с обеих сторон есть хотя бы буквы
    for x, y in zip(ra, rb):
        if not x or not y:
            continue
        if x[0] != y[0]:
            return False
    return True


class Command(BaseCommand):
    help = 'Сверка импорта ЕРЦ ЛО с базой по лицевым счетам'

    def add_arguments(self, parser):
        parser.add_argument('--file', required=True, help='Путь к xlsx (внутри контейнера)')
        parser.add_argument('--city', default='', help='Только по одному городу')
        parser.add_argument('--limit', type=int, default=30, help='Сколько примеров печатать')

    def handle(self, *args, **opts):
        from openpyxl import load_workbook
        from main.xlsx_importer import _parse_erc_address

        city_filter = (opts['city'] or '').strip().lower()
        limit = opts['limit']

        wb = load_workbook(opts['file'], read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]

        total = 0
        ok = 0
        status = Counter()
        issues = defaultdict(list)   # тип → примеры
        by_city = defaultdict(Counter)

        for row in ws.iter_rows(min_row=1, values_only=True):
            if not row or len(row) < 6:
                continue
            pa = str(row[1] or '').strip()
            name = str(row[2] or '').strip()
            raw = str(row[5] or '').strip()
            if not re.match(r'^\d{8,20}$', pa) or not raw:
                continue

            parsed = _parse_erc_address(raw)
            city = (parsed.get('city') or '').strip()
            if city_filter and city.lower() != city_filter:
                continue
            total += 1

            clients = list(Client.objects.filter(
                personal_account_number=pa
            ).select_related('building'))
            if not clients:
                status['нет в базе'] += 1
                by_city[city]['нет в базе'] += 1
                if len(issues['нет в базе']) < limit:
                    issues['нет в базе'].append((pa, name, raw))
                continue
            if len(clients) > 1:
                status['дубли л/с'] += 1
                by_city[city]['дубли л/с'] += 1
                if len(issues['дубли л/с']) < limit:
                    issues['дубли л/с'].append((
                        pa, name, raw,
                        '; '.join(f'#{c.id} {c.address} (кв {c.apartment})' for c in clients),
                    ))
                continue

            client = clients[0]
            b = client.building
            problems = []

            if not b:
                problems.append('не привязан к дому')
            else:
                exp_city = _norm_text(city)
                act_city = _norm_text(b.city)
                if exp_city != act_city:
                    problems.append(f'город: {b.city!r} ≠ {city!r}')

                exp_street = _norm_street(parsed.get('street'), city)
                act_street = _norm_street(b.street_name, city)
                if exp_street != act_street:
                    problems.append(f'улица: {b.street_name!r} ≠ {parsed.get("street")!r}')

                if _norm_flat(b.house_number) != _norm_flat(parsed.get('house')):
                    problems.append(f'дом: {b.house_number!r} ≠ {parsed.get("house")!r}')

                exp_corp = _norm_corp(parsed.get('building'))
                act_corp = _norm_corp(b.building_number) or _norm_corp(b.liter)
                if exp_corp != act_corp:
                    problems.append(f'корпус: {b.building_number or b.liter!r} ≠ {parsed.get("building")!r}')

            if _norm_flat(client.apartment) != _norm_flat(parsed.get('apartment')):
                problems.append(f'квартира: {client.apartment!r} ≠ {parsed.get("apartment")!r}')

            if not _names_match(client.name, name):
                problems.append(f'ФИО: {client.name!r} ≠ {name!r}')

            if not problems:
                ok += 1
                status['совпадает'] += 1
                by_city[city]['совпадает'] += 1
                continue

            kind = 'расхождение адреса' if any(
                p.split(':')[0] in ('город', 'улица', 'дом', 'корпус', 'квартира', 'не привязан к дому')
                for p in problems
            ) else 'расхождение ФИО'
            status[kind] += 1
            by_city[city][kind] += 1
            if len(issues[kind]) < limit:
                issues[kind].append((
                    pa, name, raw,
                    f'база: {client.address} (кв {client.apartment}) | ' + '; '.join(problems),
                ))

        # л/с из базы, которых нет в файле (из других импортов) — для информации
        file_accounts = set()
        for row in ws.iter_rows(min_row=1, values_only=True):
            if not row or len(row) < 6:
                continue
            pa = str(row[1] or '').strip()
            if re.match(r'^\d{8,20}$', pa) and str(row[5] or '').strip():
                file_accounts.add(pa)

        self.stdout.write('')
        self.stdout.write(self.style.MIGRATE_HEADING('СВЕРКА ИМПОРТА ЕИРЦ ЛО'))
        self.stdout.write(f'  строк в файле (с л/с и адресом): {total}')
        self.stdout.write(f'  совпадает с базой: {ok}'
                          + (f' ({round(ok / total * 100, 1)}%)' if total else ''))
        for k, v in status.most_common():
            if k == 'совпадает':
                continue
            self.stdout.write(f'  {k}: {v}')

        self.stdout.write('')
        self.stdout.write('По городам:')
        for city, cnt in sorted(by_city.items(), key=lambda x: -sum(x[1].values())):
            self.stdout.write(
                f'  {city or "—"}: всего {sum(cnt.values())} · ' +
                ', '.join(f'{k} {v}' for k, v in cnt.most_common())
            )

        for kind, rows in issues.items():
            if not rows:
                continue
            self.stdout.write('')
            self.stdout.write(f'Примеры — {kind} (до {limit}):')
            for item in rows:
                if len(item) == 3:
                    pa, name, raw = item
                    self.stdout.write(f'  {pa} | {name} | {raw}')
                else:
                    pa, name, raw, extra = item
                    self.stdout.write(f'  {pa} | {name} | {raw}')
                    self.stdout.write(f'      {extra}')
