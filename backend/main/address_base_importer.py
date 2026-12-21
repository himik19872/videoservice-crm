"""
Импорт «Адресной базы» (15-летняя Excel-база по районам) в CRM.

Архитектура:
    Excel (.xlsx/.xls) → parse_address_base() → список записей
    → AddressBaseRow (staging) → применение к Building / BuildingEntrance

Особенности:
  - заголовки ищутся в первых 7 строках (шапка бывает не первой);
  - поддерживаются особые листы: ЛР «Лист1», Пушкин «Лист1» (парадные),
    «Полистрой» (только адреса), «ПРОГРЕСС»;
  - свободный текст «адрес; ФИО, телефон старшего; марка панели» разбирается
    на контакт подъезда, телефон, панель, исключённые квартиры и примечания;
  - ФИО/телефон старшего сохраняются и в подъезде, и дублируются в
    комментарий дома;
  - «нет квартир»/должники идут в комментарий дома;
  - повторный импорт не плодит дома: сопоставление по (город, улица, дом, корпус),
    пустые поля дополняются, непустые не затираются.
"""
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from .models import (
    AddressBaseRow, Building, BuildingEntrance, ManagementCompany,
)

try:  # xlsx
    from openpyxl import load_workbook
except Exception:  # pragma: no cover
    load_workbook = None

try:  # старый .xls
    import xlrd
except Exception:  # pragma: no cover
    xlrd = None


TODAY = date.today()

# Листы, которые не импортируем
SKIP_SHEETS = re.compile(r'совместим|пример|^старая$|волхонское|полистрой', re.I)

BRANDS = [
    ('Элтис', re.compile(r'элтис|eltis|dp\s?\d{3}', re.I)),
    ('БВД', re.compile(r'бвд|bvd', re.I)),
    ('Бевард', re.compile(r'бевард|beward', re.I)),
    ('Визит', re.compile(r'визит', re.I)),
    ('Метаком', re.compile(r'метаком', re.I)),
    ('Спутник', re.compile(r'спутник', re.I)),
    ('Рубитек', re.compile(r'рубитек', re.I)),
]

# Сокращения посёлков → полное название
SETTLEMENT_ALIASES = {
    'мкарлино': 'Малое Карлино',
    'малоекарлино': 'Малое Карлино',
    'бижора': 'Большая Ижора',
    'большаяижора': 'Большая Ижора',
    'стпетергоф': 'Старый Петергоф',
    'старыйпетергоф': 'Старый Петергоф',
    'осинроща': 'Осиновая Роща',
    'осиноваяроща': 'Осиновая Роща',
    'мверево': 'Малое Верево',
    'спб': 'Санкт-Петербург',
}

# Лимиты длины CharField-полей AddressBaseRow
FIELD_LIMITS = {
    'source_file': 255, 'source_sheet': 100, 'settlement': 200, 'street': 300,
    'house': 50, 'building_number': 30, 'liter': 10, 'contact_name': 200,
    'contact_phone': 200, 'contact_role': 50, 'contact_apartment': 20,
    'panel_brand': 100, 'panel_model': 100, 'panel_ip': 100, 'panel_code': 100,
    'programming_code': 200, 'management_type': 10, 'management_name': 300,
}


def _canon_settlement(raw):
    s = _clean(raw)
    s = SETTLEMENT_ALIASES.get(_norm(s), s)
    # «Пушкин 1964», «Петергоф 77117 (КТВ)» — старый код/индекс в конце
    s = re.sub(r'\s+\d{3,6}\s*(?:\([^)]*\))?\s*$', '', s).strip()
    return s


def _clip_fields(d):
    for k, n in FIELD_LIMITS.items():
        if k in d and isinstance(d[k], str):
            d[k] = d[k][:n]
    return d

NAME_STOP = re.compile(
    r'(улиц|проспект|бульвар|шоссе|переул|проезд|дом|квартир|подъезд|парадн|руб|'
    r'панел|элтис|бвд|бевард|визит|метаком|спутник|управдом|председател|диспетчер|'
    r'старш|итого|всего|коммун|общаг|должник|отказ|ключ|телефон|т\.)', re.I)


# ── утилиты ────────────────────────────────────────────────────────
def _norm(s):
    return re.sub(r'[\s.,:;()/\\-]', '', str(s or '').lower().replace('ё', 'е'))


def _clean(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip()


STREET_TYPE_RE = re.compile(
    r'(?<![а-яa-z])(улица|улиц|ул|проспект|просп|пр-т|пр|шоссе|ш|переулок|пер|'
    r'бульвар|б-р|набережная|наб|площадь|пл|тупик|туп|проезд|аллея|линия|'
    r'территория|тер|дорога|дор|микрорайон|мкр|квартал|кв-л)(?![а-яa-z])\.?', re.I)


def street_core(raw):
    """Улица без уточнения в скобках и без типа: «Парковая (Петергоф)» → «Парковая»."""
    s = re.sub(r'\([^)]*\)', ' ', str(raw or ''))
    s = STREET_TYPE_RE.sub(' ', s)
    return re.sub(r'\s+', ' ', s).strip(' .,-')


def street_key(raw):
    """Ключ улицы для сравнения: «Ленинский пр» и «Ленинский» → «ленинский»."""
    return _norm(street_core(raw))


def street_similarity(a, b):
    """0 — не похожи, 4 — совпадают, 3 — почти совпадают.

    Понимает «Ленинский пр» ↔ «Ленинский», «Освобождения» ↔ «Освобождение».
    """
    if not a or not b:
        return 0
    if a == b:
        return 4
    shortest = min(len(a), len(b))
    if shortest < 5:
        return 0
    prefix = 0
    for x, y in zip(a, b):
        if x != y:
            break
        prefix += 1
    if prefix >= shortest - 2:
        return 3
    return 0


def street_locality_hint(raw):
    """Уточнения в скобках: «Парковая (Петергоф)» → ['петергоф']."""
    return [_norm(x) for x in re.findall(r'\(([^)]*)\)', str(raw or '')) if _norm(x)]


def _has(h, *keys):
    n = _norm(h)
    return any(_norm(k) in n for k in keys)


def _to_int(v):
    m = re.search(r'\d+', str(v or ''))
    return int(m.group()) if m else None


def _parse_date(raw):
    s = _clean(raw)
    if not s:
        return None
    for fmt in ('%d.%m.%y', '%d.%m.%Y', '%d/%m/%y', '%d/%m/%Y', '%Y-%m-%d', '%d.%m'):
        try:
            d = datetime.strptime(s, fmt)
            if fmt == '%d.%m':
                d = d.replace(year=TODAY.year)
            return d.date()
        except ValueError:
            continue
    return None


# ── диапазон квартир ───────────────────────────────────────────────
def _parse_range(raw):
    s = _clean(raw).replace('№', '')
    if not s:
        return {'from': None, 'to': None, 'count': None, 'extra': ''}
    intervals = [(int(a), int(b)) for a, b in re.findall(r'(\d+)\s*[-–—]\s*(\d+)', s)]
    rest = re.sub(r'\d+\s*[-–—]\s*\d+', ' ', s)
    singles = [int(x) for x in re.findall(r'\d+', rest)]
    if intervals:
        a, b = intervals[0]
        count = sum(y - x + 1 for x, y in intervals) + len(singles)
        extra = '; '.join(f'{x}-{y}' for x, y in intervals[1:])
        return {'from': a, 'to': b, 'count': count, 'extra': extra}
    if singles:
        singles.sort()
        return {'from': singles[0], 'to': singles[-1], 'count': len(singles), 'extra': ''}
    return {'from': None, 'to': None, 'count': None, 'extra': ''}


# ── тариф ──────────────────────────────────────────────────────────
def _parse_tariff(raw):
    s = _clean(raw)
    if not s:
        return {'rate': None, 'date': None, 'history': ''}
    hits = []
    for datestr, rate in re.findall(
            r'с\s*(\d{1,2}[./]\d{1,2}[./]\d{2,4})\s*(?:на\s*)?(\d+(?:[.,]\d+)?)\s*(?:руб|р\.?)',
            s, re.I):
        d = _parse_date(datestr)
        if d:
            hits.append((d, float(rate.replace(',', '.'))))
    if not hits:
        m = re.search(r'(\d+(?:[.,]\d+)?)\s*(?:руб|р\.?)', s, re.I)
        if m:
            hits.append((None, float(m.group(1).replace(',', '.'))))
    if not hits:
        return {'rate': None, 'date': None, 'history': s}
    hits.sort(key=lambda h: h[0] or date.min)
    actual = None
    for d, rate in reversed(hits):
        if d is None or d <= TODAY:
            actual = (d, rate)
            break
    actual = actual or hits[0]
    return {'rate': actual[1], 'date': actual[0], 'history': s}


def _house_parts(raw):
    """«20к3стр1», «1 к.1», «13/1» → ('20','3','1'), ('1','1',''), ('13','1','')."""
    s = str(raw or '').lower().replace('ё', 'е')
    s = re.sub(r'(\d)\s*/\s*(\d)', r'\1к\2', s)
    s = re.sub(r'корпус|корп', 'к', s)
    s = re.sub(r'строение|строй|стр', 'с', s)
    s = re.sub(r'литера|лит', 'л', s)
    s = re.sub(r'[\s.,:;()/\\-]', '', s)
    m = re.match(r'^(\d+)', s)
    if not m:
        return (s, '', '', '')
    core = m.group(1)
    rest = s[m.end():]
    if rest and rest[0] not in 'ксл' and rest[0].isalpha():
        core += rest[0]
        rest = rest[1:]
    korp = struct = lit = ''
    for marker in ('к', 'с', 'л'):
        mm = re.match(r'^' + marker + r'(\d+)', rest)
        if mm:
            value = mm.group(1)
            rest = rest[mm.end():]
            if rest[:1].isalpha() and rest[0] not in 'ксл':
                value += rest[0]
                rest = rest[1:]
            if marker == 'к':
                korp = value
            elif marker == 'с':
                struct = value
            else:
                lit = value
    if not lit and rest[:1].isalpha():
        lit = rest[0]
    return (core, korp, struct, lit)


def combine_comments(comments):
    """Объединяет несколько блоков [Адресная база] одного дома.

    У одной и той же коробки в базе бывают отдельные записи по строениям —
    собираем общие строки, а при разных значениях берём самое частое.
    """
    blocks = [c for c in comments if c]
    if not blocks:
        return ''
    if len(blocks) == 1:
        return blocks[0]

    order = []
    values = {}
    for block in blocks:
        body = re.sub(r'\[/?Адресная база\]', '', block)
        for line in body.splitlines():
            line = line.strip()
            if not line or ':' not in line:
                continue
            key, val = line.split(':', 1)
            key, val = key.strip(), val.strip()
            if not val:
                continue
            if key not in values:
                order.append(key)
                values[key] = {}
            values[key][val] = values[key].get(val, 0) + 1

    lines = []
    for key in order:
        ranked = sorted(values[key].items(), key=lambda x: (-x[1], x[0]))
        val = ranked[0][0]
        if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
            val = '; '.join(sorted({v for v, _ in ranked}))[:400]
        elif len(ranked) > 1:
            val = f'{val} (уточнения: {"; ".join(sorted({v for v, _ in ranked[1:]}))[:300]})'
        lines.append(f'{key}: {val}')
    if not lines:
        return blocks[0]
    return '[Адресная база]\n' + '\n'.join(lines) + '\n[/Адресная база]'


# ── дом/корпус/литера ──────────────────────────────────────────────
def _parse_house(raw_house, raw_building):
    house = _clean(raw_house)
    building = _clean(raw_building)
    liter = ''
    m = re.match(r'^(\d+[а-яa-z]?)\s*к(?:орп)?\.?\s*(\d+)$', house, re.I)
    if m:
        house = m.group(1)
        building = building or m.group(2)
    m = re.match(r'^(\d+)\s*к\s*(\d+)$', house, re.I)
    if m:
        house = m.group(1)
        building = building or m.group(2)
    m = re.match(r'^(\d+)\s*([А-ЯЁA-Z])$', house)
    if m:
        house = m.group(1)
        liter = m.group(2).upper()
    house = re.sub(r'[.,;]+$', '', house)
    # корпус, заданный одной буквой (Стрельна: «корпус/литр» = А) — это литера
    if building and re.fullmatch(r'[А-ЯЁA-Z]', building):
        liter = liter or building.upper()
        building = ''
    return {'house': house, 'building': building, 'liter': liter}


def _parse_equipment(raw):
    s = _clean(raw)
    if not s:
        return {'brand': '', 'model': '', 'ip': '', 'code': '', 'raw': ''}
    brand = ''
    for b, rx in BRANDS:
        if rx.search(s):
            brand = b
            break
    ipm = re.search(r'\b(\d{1,3}(?:\.\d{1,3}){3})\b', s)
    model = ''
    mm = re.search(r'(?:элтис|бвд|dp|crt|метаком|мк)(?![А-Яа-я])[\s-]*([A-ZА-Я0-9][A-ZА-Я0-9-]{1,14})', s, re.I)
    if mm:
        model = mm.group(1).upper()
    code = ''
    cm = re.search(r'бевард\s*/\s*(\d{3,6})', s, re.I)
    if cm:
        code = cm.group(1)
    return {'brand': brand, 'model': model, 'ip': ipm.group(1) if ipm else '',
            'code': code, 'raw': s}


def _normalize_phone(p):
    d = re.sub(r'\D', '', str(p or ''))
    if len(d) == 11 and d[0] in '78':
        return '+7' + d[1:]
    if len(d) == 10:
        return '+7' + d
    if len(d) == 7:
        return '+7812' + d
    return ''


def _parse_person(raw):
    s = _clean(raw)
    res = {'name': '', 'phones': [], 'role': '', 'apartment': '', 'notes': ''}
    if not s:
        return res

    if re.search(r'управдом', s, re.I):
        res['role'] = 'управдом'
    elif re.search(r'председател', s, re.I):
        res['role'] = 'председатель'
    elif re.search(r'диспетчер', s, re.I):
        res['role'] = 'диспетчер'
    elif re.search(r'старш', s, re.I):
        res['role'] = 'старший'

    phones = []
    for p in re.findall(r'(?:\+7|8)?[\s-]*\d(?:[\s-]*\d){6,11}', s):
        digits = re.sub(r'\D', '', p)
        if len(digits) not in (7, 10, 11):
            continue
        n = _normalize_phone(p)
        if n and n not in phones:
            phones.append(n)
    res['phones'] = phones

    head = re.split(r'т\.|\b(?:8\d{3}|9\d{2}|\d{3}-\d{2}-\d{2})\b', s)[0]
    head = re.sub(r'^.*?\)\s*', '', head)
    head = re.sub(r'^.*?кв\.?\s*\d+[А-ЯA-Z]?\s*', '', head, flags=re.I)
    head = re.sub(r'^.*?\bпар\.?\s*\d+\s*', '', head, flags=re.I)
    head = re.sub(r'^.*?\d+\s*(?:пар|подъезд)[а-я]*\.?\s*', '', head, flags=re.I)
    names = []
    for m in re.finditer(
            r'([А-ЯЁ][а-яё-]+(?:\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.)?(?:\s+[А-ЯЁ][а-яё-]+){0,2})', head):
        cand = _clean(m.group(1))
        if NAME_STOP.search(cand):
            continue
        words = cand.split(' ')
        if len(words) < 2:
            continue
        if any(len(w) < 2 and not re.match(r'^[А-ЯЁ]\.$', w) for w in words):
            continue
        names.append(cand)
    if names:
        res['name'] = sorted(names, key=lambda x: len(x.replace(' ', '')), reverse=True)[0]
    res['name'] = re.sub(r'\s+[А-ЯЁ]$', '', res['name']).strip()

    # квартира старшего — только если «кв.» стоит до ФИО
    name_pos = s.find(res['name'].split(' ')[0]) if res['name'] else -1
    am = re.search(r'кв\.?\s*(\d+[А-ЯA-Z]?)', s, re.I)
    if am and (name_pos < 0 or am.start() < name_pos):
        res['apartment'] = am.group(1)

    notes = []
    for m in re.finditer(
            r'кв\.?\s*[\d,\sА-ЯA-Z-]+[-–—][^;)]*(?:договор|начисл|отказ|должник|коммун|общаг|ключ|ком\.)[^;)]*',
            s, re.I):
        notes.append(_clean(m.group(0)))
    if re.search(r'коммун', s, re.I):
        notes.append('коммуналка')
    if re.search(r'общаг', s, re.I):
        notes.append('общежитие')
    res['notes'] = '; '.join(dict.fromkeys(notes))
    return res


def _extract_codes(raw):
    """Вытаскивает 3–6-значные коды из свободного текста, без дублей."""
    out = []
    for m in re.findall(r'\d{3,6}', raw or ''):
        if m not in out:
            out.append(m)
    return ', '.join(out[:10])


def _parse_management(raw):
    s = _clean(raw)
    if not s:
        return {'type': '', 'name': ''}
    m = re.search(r'(УК|ТСЖ)\s*[«"\']?([^»"\',;()|]*)', s)
    if not m:
        return {'type': '', 'name': ''}
    name = _clean(m.group(2))
    name = re.sub(r'\s+с\s+\d.*$', '', name, flags=re.I)
    name = re.sub(r'\s+\d.*$', '', name)
    name = re.sub(r'[«»"\']', '', name).strip()
    if len(name) < 2:
        return {'type': '', 'name': ''}
    return {'type': 'ТСЖ' if m.group(1) == 'ТСЖ' else 'УК', 'name': name}


# ── чтение Excel ───────────────────────────────────────────────────
def _cell_to_str(v):
    if v is None:
        return ''
    if isinstance(v, datetime):
        return v.strftime('%d.%m.%Y')
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _read_sheets(file_bytes, filename):
    """Возвращает {sheet_name: [[str, ...], ...]}."""
    suffix = (filename or '').lower()
    sheets = {}
    if suffix.endswith('.xls') and not suffix.endswith('.xlsx'):
        if xlrd is None:
            raise RuntimeError('Для файлов .xls нужен пакет xlrd (pip install xlrd)')
        book = xlrd.open_workbook(file_contents=file_bytes)
        for name in book.sheet_names():
            ws = book.sheet_by_name(name)
            rows = []
            for r in range(ws.nrows):
                row = []
                for c in range(ws.ncols):
                    cell = ws.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            row.append(xlrd.xldate_as_datetime(cell.value, book.datemode).strftime('%d.%m.%Y'))
                            continue
                        except Exception:
                            pass
                    row.append(_cell_to_str(cell.value))
                rows.append(row)
            sheets[name] = rows
        return sheets

    if load_workbook is None:
        raise RuntimeError('Для чтения .xlsx нужен пакет openpyxl')
    wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    for name in wb.sheetnames:
        ws = wb[name]
        rows = [[_cell_to_str(v) for v in row] for row in ws.iter_rows(values_only=True)]
        sheets[name] = rows
    wb.close()
    return sheets


# ── карта колонок ──────────────────────────────────────────────────
def _build_map(header):
    def find(*keys):
        for i, h in enumerate(header):
            if _has(h, *keys):
                return i
        return -1
    return {
        'settlement': find('населённый пункт', 'населенный пункт', 'город'),
        'street': find('улица'),
        'house': find('дом'),
        'building': find('корпус', 'литр'),
        'entrance': find('№ парадной', 'парадной'),
        'range': find('нумерация'),
        'apartments_total': find('общее кол-во кварт', 'общее колво кварт'),
        'entrances_count': find('кол-во подъезд', 'колво подъезд', 'кол-во подъез'),
        'served': find('обслуж'),
        'tariff': find('тариф'),
        'monthly_sum': find('еж. сумма', 'ежем', 'сумма/ оплачено'),
        'management': next((i for i, h in enumerate(header)
                            if _norm(h) == 'ук' or _norm(h).startswith('управляющ')), -1),
        'equipment': find('оборудование', 'код для программирования', 'код программирования'),
        'excluded': find('нет квартир', '№№ квартир', 'кв-ры по вс'),
        'fio': find('фио'),
        'notes': find('примечание', 'примеч'),
        'ip': find('ip адрес'),
        'apartment': next((i for i, h in enumerate(header) if _norm(h) in ('кв', 'кв.')), -1),
        'code_cols': [i for i, h in enumerate(header) if _norm(h) == 'код'],
    }


def _detect_header(rows):
    for i in range(min(7, len(rows))):
        j = '|'.join(_norm(x) for x in rows[i])
        if 'улица' in j and ('дом' in j or 'нумерация' in j):
            return i
        if 'фио' in j and 'дом' in j:
            return i
    return -1


def _row_get(row, idx):
    if idx is None or idx < 0 or idx >= len(row):
        return ''
    return _clean(row[idx])


# ── разбор одного листа ────────────────────────────────────────────
def _parse_sheet(rows, sheet_name, filename):
    """Возвращает (records, problems)."""
    records, problems = [], []
    if not rows or SKIP_SHEETS.search(sheet_name or ''):
        return records, problems

    low = (sheet_name or '').strip().lower()
    headerless_lr = low == 'лист1' and 'муп риц' in (filename or '').lower()
    pukin_list1 = low == 'лист1' and ('пушкин' in (filename or '').lower())
    polistroy = low == 'полистрой'
    kolpino = low == 'май' and 'колпин' in (filename or '').lower()

    kolpino_map = None
    if kolpino:
        header = [_cell_to_str(x) for x in rows[1]]
        kolpino_map = {
            'settlement': 3, 'street': -1, 'house': -1, 'building': -1,
            'entrance': -1, 'range': -1, 'apartments_total': 9, 'entrances_count': -1,
            'served': -1, 'tariff': 8, 'monthly_sum': 6, 'management': -1,
            'equipment': 14, 'excluded': 13, 'fio': 4, 'notes': 16, 'ip': -1,
            'apartment': -1, 'excluded_alt': 7, 'code_cols': [15],
        }
        data_rows = rows[2:]

    if low == 'лист1' and not (headerless_lr or pukin_list1):
        return records, problems

    if kolpino:
        pass  # header/data_rows уже подготовлены
    elif headerless_lr:
        # ЛР «Лист1»: нас.пункт | дом | нумерация | ФИО (улицы нет)
        header = ['населённый пункт', 'дом', 'нумерация', 'ФИО']
        data_rows = rows
    elif pukin_list1:
        header = None
        data_rows = None
    elif polistroy:
        header = ['№', 'адрес']
        data_rows = rows
    else:
        hi = _detect_header(rows)
        if hi < 0:
            problems.append(f'{sheet_name}: шапка не найдена')
            return records, problems
        header = [_cell_to_str(x) for x in rows[hi]]
        data_rows = rows[hi + 1:]

    if pukin_list1:
        for i, r in enumerate(rows):
            a = _row_get(r, 0)
            b = _row_get(r, 1)
            if not b or not re.search(r'д\.', b):
                continue
            m = re.match(r'^(.*?)\s+д\.\s*([\dА-Яа-я./-]+)(?:\s*к\.?\s*(\d+))?', b, re.I)
            if not m:
                problems.append(f'{sheet_name} R{i + 1}: не разобран адрес «{b}»')
                continue
            settlement = a.split()[0] if a else ''
            rec = _empty_record(filename, sheet_name, i + 1, b)
            rec.update({'settlement': settlement, 'street': _clean(m.group(1)),
                        'house': m.group(2), 'building_number': m.group(3) or ''})
            ent = _row_get(r, 2)
            em = re.search(r'(\d+)', ent)
            rec['entrance_hint'] = em.group(1) if em else ''
            rng = _parse_range(_row_get(r, 3))
            rec.update({'apartment_from': rng['from'], 'apartment_to': rng['to'],
                        'apartments_in_range': rng['count'], 'range_raw': _row_get(r, 3)})
            records.append(rec)
        return records, problems

    c = kolpino_map or _build_map(header)
    used_idx = set()
    for k, v in c.items():
        if k == 'code_cols':
            used_idx.update(v)
        elif isinstance(v, int) and v >= 0:
            used_idx.add(v)
    tech_idx = {0, 1, 2}  # № п/п, дата договора, № договора — не тащим
    for i, r in enumerate(data_rows):
        if kolpino:
            src_row = i + 3
        elif headerless_lr or polistroy:
            src_row = i + 1
        else:
            src_row = hi + i + 2
        street = _row_get(r, c['street'])
        house = _row_get(r, c['house'])
        settlement = _row_get(r, c['settlement'])
        building = _row_get(r, c['building'])
        fio_raw = _row_get(r, c['fio'])
        # «Саперная 1964» — старый код в конце улицы
        street = re.sub(r'\s+\d{3,5}$', '', street).strip()

        if headerless_lr:
            street = settlement  # в посёлке улицы нет — используем НП как улицу

        if kolpino:
            # адрес внутри колонки «Ф.И.О. адрес»: «Танкистов д.24 кв.14 пар.2 (11-20) ФИО...»
            m = re.match(r'^(.+?)\s+д\.?\s*([\dА-Яа-я./-]+)(?:\s+кв\.\s*(\d+[А-ЯA-Z]?))?', fio_raw, re.I)
            if not m:
                continue
            street, house = _clean(m.group(1)), m.group(2)

        if polistroy:
            a = _row_get(r, 1)
            if not a or re.match(r'^(адрес|№)', a, re.I):
                continue
            m = re.match(r'^(.*?)\s+д\.\s*([\dА-Яа-я./-]+)(?:\s*кв\.\s*(.*))?$', a, re.I)
            if not m:
                problems.append(f'Полистрой: не разобран адрес «{a}»')
                continue
            street, house = _clean(m.group(1)), m.group(2)

        if not street or not house:
            continue
        if re.search(r'итого|всего|из них|составлено', street, re.I) or re.search(r'итого|всего', house, re.I):
            continue
        # "Горбунки" в колонке улицы при населённом пункте Горбунки — это НП, а не улица
        if _norm(street) == _norm(settlement):
            street = ''
        settlement = _canon_settlement(settlement)
        if not polistroy and not fio_raw and not _row_get(r, c['range']):
            continue

        h = _parse_house(house, building)
        person = _parse_person(fio_raw)
        eq = _parse_equipment(' '.join(filter(None, [
            _row_get(r, c['equipment']), fio_raw])))
        range_src = _row_get(r, c['range'])
        if polistroy and not range_src:
            km = re.search(r'кв\.\s*([\d-]+)', _row_get(r, 1), re.I)
            range_src = km.group(1) if km else ''
        rng = _parse_range(range_src)
        tariff = _parse_tariff(' '.join(filter(None, [
            _row_get(r, c['tariff']), _row_get(r, c['monthly_sum']),
            _row_get(r, c['notes'])])))

        mgmt = _parse_management(_row_get(r, c['management']))
        if not mgmt['name']:
            for cell in r:
                mgmt = _parse_management(cell)
                if mgmt['name']:
                    break

        excluded = '; '.join(dict.fromkeys(filter(None, [
            _row_get(r, c['excluded']), _row_get(r, c.get('excluded_alt', -1)), person['notes']])))

        code_cells = [_row_get(r, i) for i in c.get('code_cols', [])]
        code_raw = '; '.join(x for x in code_cells if x)
        programming = _extract_codes(code_raw)

        rec = _empty_record(filename, sheet_name, src_row, fio_raw)
        notes_raw = '' if c['notes'] == c['fio'] else _row_get(r, c['notes'])
        rec.update({
            'settlement': settlement, 'street': street,
            'house': h['house'], 'building_number': h['building'], 'liter': h['liter'],
            'entrance_hint': _row_get(r, c['entrance']),
            'apartment_from': rng['from'], 'apartment_to': rng['to'],
            'apartments_in_range': rng['count'], 'range_raw': range_src,
            'apartments_total': _to_int(_row_get(r, c['apartments_total'])),
            'entrances_count': _to_int(_row_get(r, c['entrances_count'])),
            'served_count': _to_int(_row_get(r, c['served'])),
            'contact_name': person['name'],
            'contact_phone': ', '.join(person['phones']),
            'contact_role': person['role'],
            'contact_apartment': person['apartment'],
            'panel_brand': eq['brand'], 'panel_model': eq['model'],
            'panel_ip': eq['ip'] or _row_get(r, c['ip']), 'panel_code': eq['code'],
            'equipment_raw': eq['raw'], 'code_raw': code_raw, 'programming_code': programming,
            'tariff_current': tariff['rate'], 'tariff_date': tariff['date'],
            'tariff_history': tariff['history'],
            'management_type': mgmt['type'], 'management_name': mgmt['name'],
            'excluded_raw': excluded, 'notes_raw': notes_raw,
        })
        extras = []
        for i in range(len(r)):
            if i in used_idx or i in tech_idx:
                continue
            v = _row_get(r, i)
            if not v:
                continue
            label = _clean(header[i]) if i < len(header) and _clean(header[i]) else f'Кол.{i + 1}'
            extras.append(f'{label}: {v[:150]}')
        if extras:
            rec['extra_data'] = ' | '.join(dict.fromkeys(extras))[:1500]
        if c['apartment'] >= 0 and _row_get(r, c['apartment']):
            rec['contact_apartment'] = rec['contact_apartment'] or _row_get(r, c['apartment'])
        records.append(rec)
    return records, problems


def _empty_record(filename, sheet, row, raw_text):
    return {
        'source_file': filename, 'source_sheet': sheet, 'source_row': row,
        'raw_text': raw_text or '', 'settlement': '', 'street': '', 'house': '',
        'building_number': '', 'liter': '', 'entrance_hint': '', 'apartment_from': None,
        'apartment_to': None, 'apartments_in_range': None, 'range_raw': '',
        'apartments_total': None, 'entrances_count': None, 'served_count': None,
        'contact_name': '', 'contact_phone': '', 'contact_role': '',
        'contact_apartment': '', 'panel_brand': '', 'panel_model': '', 'panel_ip': '',
        'panel_code': '', 'equipment_raw': '', 'code_raw': '', 'programming_code': '',
        'tariff_current': None,
        'tariff_date': None, 'tariff_history': '', 'management_type': '',
        'management_name': '', 'excluded_raw': '', 'notes_raw': '', 'building_comment': '',
        'extra_data': '',
    }


def parse_address_base(file_bytes, filename):
    """Разбирает файл в список записей. Ничего не пишет в БД."""
    sheets = _read_sheets(file_bytes, filename)
    records, problems, used = [], [], []
    for name, rows in sheets.items():
        recs, probs = _parse_sheet(rows, name, filename)
        if recs:
            used.append(name)
        records.extend(recs)
        problems.extend(probs)
    return {'records': records, 'problems': problems, 'sheets': used, 'total_sheets': len(sheets)}


# ── агрегация и применение ─────────────────────────────────────────
def _building_key(r):
    return (_norm(r['settlement']), _norm(r['street']), _norm(r['house']),
            _norm(r['building_number']), _norm(r['liter']))


def _build_comment(group):
    contacts, ucs, equip, tariffs, codes, excluded, notes = [], [], [], [], [], [], []
    for r in group:
        if r['contact_name']:
            tail = ''
            if r['contact_role']:
                tail += f" ({r['contact_role']})"
            if r['contact_phone']:
                tail += f", {r['contact_phone']}"
            if r['contact_apartment']:
                tail += f", кв.{r['contact_apartment']}"
            contacts.append(r['contact_name'] + tail)
        if r['management_name']:
            ucs.append(f"{(r['management_type'] + ' ') if r['management_type'] else ''}{r['management_name']}")
        if r['panel_brand'] or r['panel_model']:
            equip.append(_clean(f"{r['panel_brand']} {r['panel_model']}"))
        elif r['equipment_raw'] and re.search(
                r'(элтис|бвд|бевард|beward|визит|метаком|спутник|рубитек|dp\s?\d|панел|считыват|домофон)',
                r['equipment_raw'], re.I):
            equip.append(_clean(r['equipment_raw'])[:80])
        if r['programming_code'] or r['code_raw']:
            codes.append(r['programming_code'] or _clean(r['code_raw'])[:60])
        if r['tariff_current'] is not None:
            d = r['tariff_date'].strftime('%d.%m.%Y') if r['tariff_date'] else ''
            tariffs.append(f"{r['tariff_current']:g} ₽" + (f" с {d}" if d else ''))
        if r['excluded_raw']:
            excluded.append(r['excluded_raw'])
        if r['notes_raw']:
            notes.append(r['notes_raw'])
    parts = [
        ('Старшие/контакты: ' + '; '.join(dict.fromkeys(contacts))) if contacts else '',
        ('УК: ' + '; '.join(dict.fromkeys(ucs))) if ucs else '',
        ('Оборудование: ' + '; '.join(dict.fromkeys(equip))) if equip else '',
        ('Коды: ' + '; '.join(dict.fromkeys(codes))) if codes else '',
        ('Тариф: ' + '; '.join(dict.fromkeys(tariffs))) if tariffs else '',
        ('Нет квартир/должники: ' + '; '.join(dict.fromkeys(excluded))) if excluded else '',
        ('Примечания: ' + '; '.join(dict.fromkeys(notes))) if notes else '',
    ]
    body = '\n'.join(p for p in parts if p)
    extra = []
    for r in group:
        for part in (r.get('extra_data') or '').split(' | '):
            part = part.strip()
            if part and part not in extra:
                extra.append(part[:120])
    if extra:
        body += '\nДоп. данные: ' + '; '.join(extra[:8])
    return f'[Адресная база]\n{body}\n[/Адресная база]' if body else ''


def _merge_building_notes(old, new):
    """Заменяет прошлый блок адресной базы, не трогая ручные заметки."""
    old = old or ''
    if '[Адресная база]' in old and '[/Адресная база]' in old:
        return re.sub(r'\[Адресная база\].*?\[/Адресная база\]', lambda m: new, old, flags=re.S)
    m = re.search(r'(?m)^(Старшие/контакты:|УК:|Оборудование:|Коды:|Тариф:|Нет квартир/должники:|Примечания:)', old)
    if m:
        old = old[:m.start()].rstrip()
    return ((old + '\n\n') if old else '') + new


def _is_spb(raw):
    n = _norm(raw)
    return n.startswith('спб') or 'санктпетербург' in n or n.startswith('петербург')


def _locality_matches(settlement, city, district):
    """Совпадает ли населённый пункт строки с городом/районом дома."""
    if not settlement:
        return True
    ns = _norm(settlement)
    nc = _norm(city)
    nd = _norm(district)
    if not ns:
        return True
    if ns == nc or ns == nd:
        return True
    # «СПб кр.р» и «Санкт-Петербург» — один и тот же город
    if _is_spb(settlement) and _is_spb(city):
        return True
    if len(ns) >= 4 and ((nc and (ns in nc or nc in ns)) or (nd and (ns in nd or nd in ns))):
        return True
    return False


def _find_building(r):
    from django.db.models import Q

    core, korp, _struct, rlit = _house_parts(r['house'])
    korp = _norm(r['building_number']) or korp
    rlit = (r['liter'] or rlit or '').upper()

    house_variants = {r['house']}
    if core:
        house_variants.update({core, f'{core}к{korp}' if korp else core})
    qs = Building.objects.filter(house_number__in=[h for h in house_variants if h])
    if korp:
        # «дом 20 корпус 3» в CRM ↔ «20к3стр1» в базе
        qs = qs.filter(
            Q(building_number__iexact=korp)
            | Q(house_number__iexact=f'{core}к{korp}')
            | Q(house_number__iexact=f'{core}к{korp}стр1')
        )
    else:
        qs = qs.filter(models_q_empty_building())
    if rlit:
        qs = qs.filter(liter__iexact=rlit)
    else:
        qs = qs.filter(models_q_empty_liter())
    key = street_key(r['street'])
    candidates = []
    if key:
        same_street = qs.filter(street_name__iexact=r['street'])
        if not same_street.exists():
            # «ул. Ленина» vs «Ленина» и прочие вариации
            same_street = qs.filter(street_name__icontains=r['street'])
        candidates = list(same_street[:50])
        if not candidates:
            # «Ленинский пр» ↔ «Ленинский», «Парковая (Петергоф)» ↔ «Парковая»
            for cand in qs.order_by('id')[:400]:
                if street_similarity(street_key(cand.street_name), key) >= 3:
                    candidates.append(cand)
    else:
        candidates = list(qs.filter(models_q_empty_street())[:50])

    hints = [h for cand in candidates for h in street_locality_hint(cand.street_name)]
    for cand in candidates:
        if _locality_matches(r['settlement'], cand.city, cand.district):
            return cand
    ns = _norm(r['settlement'])
    if ns and ns in hints:
        for cand in candidates:
            if ns in street_locality_hint(cand.street_name):
                return cand
    return None


def models_q_empty_building():
    from django.db.models import Q
    return Q(building_number='') | Q(building_number__isnull=True)


def models_q_empty_liter():
    from django.db.models import Q
    return Q(liter='') | Q(liter__isnull=True)


def models_q_empty_street():
    from django.db.models import Q
    return Q(street_name='') | Q(street_name__isnull=True)


def _get_management(name, cache):
    if not name:
        return None
    key = name.lower()
    if key in cache:
        return cache[key]
    mc = ManagementCompany.objects.filter(name__iexact=name).first()
    if not mc:
        mc = ManagementCompany.objects.create(name=name, short_name=name[:100])
    cache[key] = mc
    return mc


def _apply_group(group, user, stats, mc_cache):
    r0 = group[0]
    comment = _build_comment(group)
    entrances_count = max((r['entrances_count'] or 0) for r in group)
    hint_numbers = [int(m.group()) for r in group
                    if (m := re.search(r'\d+', r['entrance_hint'] or ''))]
    if hint_numbers:
        entrances_count = max([entrances_count] + hint_numbers)
    apartments_total = max((r['apartments_total'] or 0) for r in group)

    building = _find_building(r0)
    created = False
    if building is None:
        building = Building.objects.create(
            city=(r0['settlement'] or 'Санкт-Петербург')[:100],
            district=(r0['settlement'] or '')[:200],
            street_name=(r0['street'] or '')[:200],
            house_number=r0['house'],
            building_number=r0['building_number'] or '',
            liter=r0['liter'] or '',
            apartments_count=apartments_total,
            entrances_count=entrances_count or len(group),
            management_company=(r0['management_name'] or '')[:300],
            notes=comment,
        )
        created = True
        stats['buildings_created'] += 1
    else:
        changed = False
        if not building.apartments_count and apartments_total:
            building.apartments_count = apartments_total; changed = True
        if entrances_count > (building.entrances_count or 0):
            building.entrances_count = entrances_count; changed = True
        if not building.liter and r0['liter']:
            building.liter = r0['liter']; changed = True
        if not building.management_company and r0['management_name']:
            building.management_company = r0['management_name']; changed = True
        if comment and comment not in (building.notes or ''):
            building.notes = _merge_building_notes(building.notes, comment)
            changed = True
        if changed:
            building.save()
            stats['buildings_updated'] += 1

    mc = None
    if not building.management_company_fk and r0['management_name']:
        mc = _get_management(r0['management_name'], mc_cache)
        if mc:
            building.management_company_fk = mc
            building.save(update_fields=['management_company_fk'])

    equip_items = [_clean(f"{r['panel_brand']} {r['panel_model']}") for r in group
                   if r['panel_brand'] or r['panel_model']]
    if equip_items:
        existing = building.equipment_list or ''
        new_items = [e for e in dict.fromkeys(equip_items) if e and e not in existing]
        if new_items:
            building.equipment_list = ((existing + '; ') if existing else '') + '; '.join(new_items)
            building.save(update_fields=['equipment_list'])

    # ── подъезды: группируем строки в подъезды ─────────────────────
    buckets = {}
    used_numbers = set()
    for r in group:
        hm = re.search(r'\d+', r['entrance_hint'] or '')
        if hm:
            used_numbers.add(int(hm.group()))
    seq = max(used_numbers) if used_numbers else 0
    for r in group:
        hint = re.search(r'\d+', r['entrance_hint'] or '')
        if entrances_count == 1:
            # в доме один подъезд — все диапазоны относятся к нему
            number = 1
        elif hint:
            number = int(hint.group())
        else:
            seq += 1
            while seq in used_numbers:
                seq += 1
            number = seq
            used_numbers.add(number)
        buckets.setdefault(number, []).append(r)

    for number, rows in buckets.items():
        agg_from = min([x for x in (r['apartment_from'] for r in rows) if x] or [0])
        agg_to = max([x for x in (r['apartment_to'] for r in rows) if x] or [0])
        agg_count = sum((r['apartments_in_range'] or r['served_count'] or 0) for r in rows)
        contact_name = next((r['contact_name'] for r in rows if r['contact_name']), '')[:200]
        contact_phone = next((r['contact_phone'] for r in rows if r['contact_phone']), '')[:200]
        contact_role = next((r['contact_role'] for r in rows if r['contact_role']), '')[:50]
        ip = next((r['panel_ip'] for r in rows if r['panel_ip']), '')[:100]
        notes = '; '.join(dict.fromkeys(x for x in (r['excluded_raw'] for r in rows) if x))
        programming = next((r['programming_code'] or r['panel_code'] for r in rows
                            if (r['programming_code'] or r['panel_code'])), '')[:200]
        access = programming if any('вход' in (r['code_raw'] or '').lower() for r in rows) else ''

        entrance, e_created = BuildingEntrance.objects.get_or_create(
            building=building, number=number,
            defaults={
                'apartment_from': agg_from or 0,
                'apartment_to': agg_to or 0,
                'apartments_count': agg_count or 0,
                'ip_address': ip,
                'contact_name': contact_name,
                'contact_phone': contact_phone,
                'contact_role': contact_role,
                'access_code': access,
                'programming_code': programming,
                'notes': notes,
            },
        )
        if e_created:
            stats['entrances_created'] += 1
        else:
            changed = False
            if agg_from and (not entrance.apartment_from or agg_from < entrance.apartment_from):
                entrance.apartment_from = agg_from; changed = True
            if agg_to and agg_to > (entrance.apartment_to or 0):
                entrance.apartment_to = agg_to; changed = True
            if agg_count and agg_count > (entrance.apartments_count or 0):
                entrance.apartments_count = agg_count; changed = True
            for f, v in (
                ('contact_name', contact_name), ('contact_phone', contact_phone),
                ('contact_role', contact_role), ('ip_address', ip),
                ('access_code', access), ('programming_code', programming),
            ):
                if v and not getattr(entrance, f):
                    setattr(entrance, f, v); changed = True
            if notes and notes not in (entrance.notes or ''):
                entrance.notes = ((entrance.notes + '; ') if entrance.notes else '') + notes
                changed = True
            if changed:
                entrance.save()
                stats['entrances_updated'] += 1

        for r in rows:
            rec_fields = _clip_fields({k: v for k, v in r.items()
                                       if k not in ('range_raw', 'building_comment',
                                                    'source_file', 'source_sheet', 'source_row')})
            AddressBaseRow.objects.update_or_create(
                source_file=r['source_file'], source_sheet=r['source_sheet'], source_row=r['source_row'],
                defaults={
                    **rec_fields,
                    'building_comment': comment,
                    'status': 'applied',
                    'building': building,
                    'entrance': entrance,
                    'applied_at': timezone.now(),
                    'applied_by': user,
                },
            )
            stats['rows_saved'] += 1

    # Чистим лишние подъезды, созданные прошлыми импортами, если в доме 1 подъезд
    if entrances_count == 1:
        for extra in BuildingEntrance.objects.filter(building=building).exclude(number=1):
            if (not extra.address_base_rows.exists()
                    and not extra.residents.exists()
                    and not extra.apartments.exists()
                    and not extra.beward_devices.exists()):
                extra.delete()
                stats['entrances_deleted'] = stats.get('entrances_deleted', 0) + 1
    return building


def _building_has_business_data(b):
    if (b.address_base_rows.exists() or b.residents.exists() or b.orders.exists()
            or b.apartments.exists() or b.beward_devices.exists() or b.systems.exists()):
        return True
    for e in b.entrances.all():
        if (e.address_base_rows.exists() or e.residents.exists()
                or e.apartments.exists() or e.beward_devices.exists()):
            return True
    return False


def _cleanup_stale_buildings(stats):
    """Удаляет старые дома-дубли, созданные до исправления «улица = НП»."""
    from django.db.models import Q
    for b in Building.objects.filter(street_name__gt='').exclude(street_name='').iterator():
        canon = _canon_settlement(b.city)
        if _norm(b.street_name) not in (_norm(b.city), _norm(canon)):
            continue
        target_qs = Building.objects.filter(
            city__iexact=canon, house_number=b.house_number,
            building_number=b.building_number or '', liter=b.liter or '',
        ).filter(Q(street_name='') | Q(street_name__isnull=True)).exclude(pk=b.pk)
        target = target_qs.first()
        if not target or not target.address_base_rows.exists():
            continue
        if _building_has_business_data(b):
            continue
        b.delete()
        stats['buildings_deleted'] = stats.get('buildings_deleted', 0) + 1


def import_address_base(file_bytes, filename, user=None, dry_run=False):
    """Импорт адресной базы. dry_run=True — только разбор, без записи в БД."""
    parsed = parse_address_base(file_bytes, filename)
    records = parsed['records']
    stats = {
        'success': True,
        'total_rows': len(records),
        'sheets': parsed['sheets'],
        'buildings_created': 0, 'buildings_updated': 0, 'buildings_deleted': 0,
        'entrances_created': 0, 'entrances_updated': 0, 'entrances_deleted': 0,
        'rows_saved': 0, 'skipped': 0,
        'errors': list(parsed['problems']),
    }
    if not records:
        stats['success'] = False
        stats['error'] = 'Не найдено ни одной записи. Проверьте формат файла.'
        return stats

    if dry_run:
        stats['dry_run'] = True
        stats['preview'] = _preview_rows(records, 30)
        return stats

    groups = {}
    for r in records:
        groups.setdefault(_building_key(r), []).append(r)

    mc_cache = {}
    with transaction.atomic():
        for key, group in groups.items():
            try:
                with transaction.atomic():
                    _apply_group(group, user, stats, mc_cache)
            except Exception as exc:  # одна группа не должна ронять весь импорт
                stats['skipped'] += len(group)
                stats['errors'].append(f'{group[0]["settlement"]}, {group[0]["street"]} '
                                       f'д.{group[0]["house"]}: {exc}')
        try:
            _cleanup_stale_buildings(stats)
        except Exception as exc:
            stats['errors'].append(f'cleanup: {exc}')

    # комментарии для старых домов-дублей (адрес записан иначе, чем в базе)
    try:
        from io import StringIO

        from django.core.management import call_command
        call_command('link_address_base', verbosity=0, stdout=StringIO())
    except Exception as exc:
        stats['errors'].append(f'link: {exc}')
    return stats


PREVIEW_KEYS = [
    ('source_file', 'Файл'), ('source_sheet', 'Лист'), ('source_row', 'Строка'),
    ('settlement', 'Нас. пункт'), ('street', 'Улица'), ('house', 'Дом'),
    ('building_number', 'Корп.'), ('entrance_hint', 'Под.'), ('apartment_from', 'Кв. с'),
    ('apartment_to', 'Кв. по'), ('contact_name', 'ФИО'), ('contact_phone', 'Телефон'),
    ('contact_role', 'Роль'), ('panel_brand', 'Бренд'), ('panel_model', 'Модель'),
    ('programming_code', 'Код'), ('tariff_current', 'Тариф'), ('management_name', 'УК'), ('excluded_raw', 'Исключения'),
    ('extra_data', 'Доп. данные'),
]


def _preview_rows(records, limit=30):
    out = []
    for r in records[:limit]:
        out.append({label: ('' if r.get(key) is None else r.get(key)) for key, label in PREVIEW_KEYS})
    return out


def preview_address_base(file_bytes, filename, limit=30):
    parsed = parse_address_base(file_bytes, filename)
    return {
        'success': bool(parsed['records']),
        'total_rows': len(parsed['records']),
        'sheets': parsed['sheets'],
        'preview': _preview_rows(parsed['records'], limit),
        'errors': parsed['problems'][:20],
        'error': '' if parsed['records'] else 'Не удалось распознать файл',
    }
