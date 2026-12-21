"""API адресной базы: предпросмотр и импорт."""
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .address_base_importer import import_address_base, preview_address_base


ALLOWED_EXT = ('.xlsx', '.xls')


def _read_upload(request):
    """Возвращает (bytes, filename) или (None, error_response)."""
    if 'file' not in request.FILES:
        return None, Response({'success': False, 'error': 'Файл не прикреплён'},
                              status=status.HTTP_400_BAD_REQUEST)
    uploaded = request.FILES['file']
    if not uploaded.name.lower().endswith(ALLOWED_EXT):
        return None, Response({'success': False, 'error': 'Поддерживаются файлы .xlsx и .xls'},
                              status=status.HTTP_400_BAD_REQUEST)
    return (uploaded.read(), uploaded.name), None


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_address_base_preview_view(request):
    """Разбор файла без записи в БД: сколько строк/домов и первые 30 записей."""
    payload, error = _read_upload(request)
    if error:
        return error
    file_bytes, filename = payload
    try:
        result = preview_address_base(file_bytes, filename, limit=30)
        return Response(result)
    except Exception as exc:
        return Response({'success': False, 'error': f'Ошибка разбора: {exc}'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_address_base_view(request):
    """Импорт адресной базы в staging и применение к домам/подъездам."""
    payload, error = _read_upload(request)
    if error:
        return error
    file_bytes, filename = payload
    dry_run = str(request.data.get('dry_run', '')).lower() in ('1', 'true', 'yes')
    background = str(request.data.get('background', '')).lower() in ('1', 'true', 'yes')
    try:
        if background:
            from . import import_jobs
            user = request.user

            def _run():
                return import_address_base(file_bytes, filename, user, dry_run=dry_run)

            job_id = import_jobs.start_job(_run, title=f'Импорт адресной базы {filename}')
            return Response({'background': True, 'job_id': job_id})
        result = import_address_base(file_bytes, filename, request.user, dry_run=dry_run)
        return Response(result)
    except Exception as exc:
        return Response({'success': False, 'error': f'Ошибка импорта: {exc}'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR)
