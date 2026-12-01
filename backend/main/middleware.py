"""
Middleware для аудита действий сотрудников.
Записывает все CUD-операции (Create/Update/Delete) в AuditLog.
"""
import json
import logging
from django.utils import timezone
from .models import AuditLog

logger = logging.getLogger(__name__)

# Какие URL логировать (префиксы)
AUDIT_URL_PREFIXES = [
    '/api/orders/',
    '/api/clients/',
    '/api/buildings/',
    '/api/entrances/',
    '/api/equipment/',
    '/api/inventory/',
    '/api/masters/',
    '/api/regions/',
    '/api/payments/',
    '/api/import/',
    '/api/system/migrate/',
    '/api/suppliers/',
    '/api/erc-accounts/',
    '/api/erc-billing/',
    '/api/management-companies/',
    '/api/tariffs/',
    '/api/legal-entities/',
    '/api/storage-locations/',
    '/api/system-settings/',
    '/api/users/',
    '/api/auth/',
]

# Какие методы логировать
AUDIT_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}

# Action по методу
METHOD_ACTION = {
    'POST': 'create',
    'PUT': 'update',
    'PATCH': 'update',
    'DELETE': 'delete',
}

# Под-действия в URL: /api/orders/12/confirm/ → «Подтверждение выполнения»
SUBACTIONS = {
    'assign': ('update', 'Назначение мастера'),
    'confirm': ('update', 'Подтверждение выполнения'),
    'cancel': ('update', 'Отмена'),
    'helpers': ('update', 'Изменение помощников'),
    'mark_problem': ('update', 'Перенос в проблемные'),
    'resolve_problem': ('update', 'Возврат из проблемных'),
    'same_address': ('other', 'Проверка адреса'),
    'upload': ('create', 'Загрузка файла'),
    'upload_my_photo': ('update', 'Замена фото профиля'),
    'reset_password': ('update', 'Сброс пароля'),
    'generate_daily': ('create', 'Формирование отчёта'),
    'generate_weekly': ('create', 'Формирование отчёта'),
    'generate_master_performance': ('create', 'Формирование отчёта'),
    'report_location': ('other', 'Отметка местоположения'),
    'login': ('login', 'Вход в систему'),
    'logout': ('logout', 'Выход из системы'),
    'set_management_company': ('update', 'Смена УК/ТСЖ'),
    'stats': ('other', 'Просмотр статистики'),
    'update_all_gps': ('other', 'Обновление GPS мастеров'),
    'refresh': ('other', 'Обновление токена'),
    'test_push': ('other', 'Тестовое уведомление'),
    'send': ('other', 'Отправка сообщения'),
    'sync': ('other', 'Синхронизация'),
}

# Понятные названия моделей по URL-префиксу
MODEL_MAP = {
    'orders': 'Заявка', 'clients': 'Клиент', 'buildings': 'Дом',
    'entrances': 'Подъезд', 'equipment': 'Оборудование',
    'inventory': 'Склад', 'masters': 'Мастер', 'regions': 'Регион',
    'payments': 'Платёж', 'import': 'Импорт', 'suppliers': 'Поставщик',
    'erc-accounts': 'ЕРЦ-счёт', 'erc-billing': 'ЕРЦ-запись',
    'management-companies': 'УК/ТСЖ', 'tariffs': 'Тариф',
    'legal-entities': 'Юрлицо', 'storage-locations': 'Склад-место',
    'system-settings': 'Настройки', 'system': 'Система',
    'users': 'Сотрудник', 'auth': 'Авторизация', 'order-media': 'Файл заявки',
    'reports': 'Отчёт', 'tools': 'Инструмент', 'issue-orders': 'Заявка на склад',
    'messages': 'Сообщение', 'work-shifts': 'Смена', 'apartments': 'Квартира',
}

# Поля, которые нельзя писать в журнал (пароли, токены, файлы)
SENSITIVE_KEYS = {
    'password', 'password2', 'new_password', 'token', 'api_token', 'secret',
    'file', 'photo', 'apk_file', 'pdf_file', 'image', 'video', 'avatar',
    'signature', 'content_base64', 'base64',
}

# Поля, попадающие в «снимок» объекта
SNAPSHOT_KEYS = (
    'id', 'number', 'name', 'full_name', 'title', 'status', 'status_display',
    'order_type', 'priority', 'street_name', 'house_number', 'building_number',
    'city', 'address', 'apartment', 'entrance', 'personal_account_number',
    'equipment_type', 'system_type', 'cost', 'phone', 'username', 'role',
    'master', 'master_info', 'client', 'client_info', 'deadline',
    'sla_due_at', 'late_reason', 'is_problem', 'problem_reason',
)

# Максимальная длина ответа для сохранения в details
MAX_RESPONSE_BODY = 500
MAX_CHANGE_VALUE = 200
MAX_CHANGES = 25



class AuditLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # Логируем только API-запросы
        if not request.path.startswith('/api/'):
            return response

        # Только аутентифицированных пользователей
        if not request.user or not request.user.is_authenticated:
            return response

        # Только нужные методы
        if request.method not in AUDIT_METHODS:
            return response

        # Только нужные URL
        should_log = False
        for prefix in AUDIT_URL_PREFIXES:
            if request.path.startswith(prefix):
                should_log = True
                break
        if not should_log:
            return response

        # Определяем модель, объект и под-действие из URL
        model_name = self._extract_model(request.path)
        subaction = self._extract_subaction(request.path)
        action = METHOD_ACTION.get(request.method, 'other')
        action_label = ''
        if subaction:
            action, action_label = SUBACTIONS[subaction]

        object_id = ''
        object_repr = ''

        import re
        m = re.search(r'/(\d+)(?:/[a-z_\-]+)?/?$', request.path)
        if m:
            object_id = m.group(1)

        # Парсим тело ответа для получения представления объекта
        details = {}
        try:
            if hasattr(response, 'data') and response.data:
                if isinstance(response.data, dict):
                    object_repr = response.data.get('number', '') or \
                                  response.data.get('name', '') or \
                                  response.data.get('full_name', '') or \
                                  response.data.get('title', '') or \
                                  str(response.data.get('id', ''))
                    details = {k: v for k, v in response.data.items()
                              if k in SNAPSHOT_KEYS and isinstance(v, (str, int, float, bool, type(None)))}
                elif isinstance(response.data, list):
                    object_repr = f'{len(response.data)} записей'
                    details = {'count': len(response.data)}
        except Exception:
            pass

        # Если object_repr пустой (например DELETE / ошибка) — пробуем тело запроса
        if not object_repr and request.method in ('POST', 'PUT', 'PATCH'):
            try:
                body = request.data if hasattr(request, 'data') else {}
                if isinstance(body, dict):
                    object_repr = body.get('number', '') or \
                                  body.get('name', '') or \
                                  body.get('full_name', '') or \
                                  body.get('title', '') or ''
            except Exception:
                pass

        # Что именно изменили: значения из тела запроса
        changes = self._extract_changes(request)
        if changes:
            details['changes'] = changes
        if action_label:
            details['action_label'] = action_label
        if subaction:
            details['subaction'] = subaction
        if object_id:
            details.setdefault('object_id', object_id)

        # Получаем IP
        ip = self._get_client_ip(request)

        # Записываем в лог
        try:
            AuditLog.objects.create(
                user=request.user,
                action=action,
                model_name=model_name,
                object_id=object_id,
                object_repr=str(object_repr)[:300],
                details=details,
                ip_address=ip,
                path=request.path[:255],
                method=request.method[:10],
                user_agent=(request.META.get('HTTP_USER_AGENT') or '')[:255],
            )
        except Exception as e:
            logger.error(f'AuditLog error: {e}')

        return response

    def _extract_subaction(self, path):
        """Последний нецифровой сегмент пути: /api/orders/12/confirm/ → confirm"""
        import re
        parts = [p for p in path.strip('/').split('/') if p]
        if not parts:
            return ''
        last = parts[-1]
        if re.fullmatch(r'\d+', last):
            return ''
        return last if last in SUBACTIONS else ''

    def _extract_changes(self, request):
        """Поля, которые пришли в запросе — то, что сотрудник реально менял."""
        try:
            body = request.data if hasattr(request, 'data') else None
        except Exception:
            return {}
        if not isinstance(body, dict):
            return {}

        changes = {}
        for key, value in body.items():
            if key in SENSITIVE_KEYS or key.startswith('_'):
                continue
            if isinstance(value, (list, tuple)):
                if len(value) > 0 and all(isinstance(v, (int, str)) for v in value):
                    changes[key] = list(value)[:20]
                continue
            if isinstance(value, dict):
                continue
            if isinstance(value, str):
                if len(value) > MAX_CHANGE_VALUE:
                    value = value[:MAX_CHANGE_VALUE] + '…'
                if not value.strip():
                    continue
            if value is None:
                continue
            changes[key] = value
            if len(changes) >= MAX_CHANGES:
                break
        return changes

    def _extract_model(self, path):
        """Извлекает понятное имя модели из URL: /api/orders/12/ → Заявка"""
        import re
        m = re.match(r'^/api/([a-z0-9\-]+)', path)
        if m:
            name = m.group(1).lower()
            if name in MODEL_MAP:
                return MODEL_MAP[name]
            return name.replace('-', ' ').capitalize()
        return 'Неизвестно'

    def _get_client_ip(self, request):
        """
        Реальный IP клиента за прокси: nginx → express (3000) → daphne.
        Берём первый адрес из X-Forwarded-For, затем X-Real-IP, затем REMOTE_ADDR.
        """
        return get_client_ip(request)


def get_client_ip(request):
    """Реальный IP клиента с учётом прокси-цепочки."""
    import ipaddress

    candidates = []
    xff = request.META.get('HTTP_X_FORWARDED_FOR') or ''
    candidates.extend([p.strip() for p in xff.split(',') if p.strip()])
    real_ip = request.META.get('HTTP_X_REAL_IP')
    if real_ip:
        candidates.append(str(real_ip).strip())
    remote = request.META.get('REMOTE_ADDR')
    if remote:
        candidates.append(str(remote).strip())

    for candidate in candidates:
        value = candidate
        # «192.168.1.5:53124» → отрезаем порт
        if value.startswith('[') and ']' in value:      # IPv6 в скобках
            value = value[1:value.index(']')]
        elif value.count(':') == 1:
            value = value.split(':')[0]
        try:
            ipaddress.ip_address(value)
            return value
        except ValueError:
            continue
    return None



def log_manual_action(user, action, model_name, object_repr='', object_id='',
                      details=None, request=None):
    """Вспомогательная функция для ручного логирования (вход, выход, импорт и т.п.)."""
    try:
        ip = None
        path = ''
        method = ''
        user_agent = ''
        if request is not None:
            ip = get_client_ip(request)
            path = request.path[:255]
            method = request.method[:10]
            user_agent = (request.META.get('HTTP_USER_AGENT') or '')[:255]

        AuditLog.objects.create(
            user=user if getattr(user, 'is_authenticated', False) else None,
            action=action,
            model_name=model_name,
            object_id=str(object_id)[:50],
            object_repr=str(object_repr)[:300],
            details=details or {},
            ip_address=ip,
            path=path,
            method=method,
            user_agent=user_agent,
        )
    except Exception as e:
        logger.error(f'AuditLog manual error: {e}')
