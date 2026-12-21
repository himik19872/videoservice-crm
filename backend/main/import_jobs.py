"""Фоновые задачи импорта.

Импорт больших XLSX (ЕРЦ СПб — 36 тыс. строк) занимает больше времени, чем
прокси держит HTTP-соединение (nginx/express обрывают запрос по таймауту).
Поэтому фронтенд запускает импорт в фоне и опрашивает статус задачи.
"""

import threading
import time
import traceback
import uuid

# Реестр задач держим в памяти процесса: daphne один, задачи короткоживущие
_JOBS = {}
_LOCK = threading.Lock()
MAX_JOBS = 50


def _now():
    return time.time()


def _prune():
    """Оставляем только последние MAX_JOBS задач."""
    if len(_JOBS) <= MAX_JOBS:
        return
    ordered = sorted(_JOBS.items(), key=lambda kv: kv[1].get('created_at', 0))
    for job_id, _ in ordered[: len(_JOBS) - MAX_JOBS]:
        _JOBS.pop(job_id, None)


def create_job(title=''):
    job_id = uuid.uuid4().hex
    with _LOCK:
        _JOBS[job_id] = {
            'id': job_id,
            'title': title,
            'status': 'pending',   # pending | running | done | error
            'result': None,
            'error': '',
            'progress': 0,
            'created_at': _now(),
            'started_at': None,
            'finished_at': None,
        }
        _prune()
    return job_id


def update_job(job_id, **fields):
    with _LOCK:
        job = _JOBS.get(job_id)
        if job:
            job.update(fields)


def get_job(job_id):
    with _LOCK:
        job = _JOBS.get(job_id)
        return dict(job) if job else None


def list_jobs():
    with _LOCK:
        return [dict(j) for j in _JOBS.values()]


def start_job(func, title='', cleanup=None):
    """Запускает func() в отдельном потоке и возвращает id задачи."""
    job_id = create_job(title)

    def runner():
        update_job(job_id, status='running', started_at=_now())
        try:
            result = func()
            update_job(job_id, status='done', result=result,
                       finished_at=_now(), progress=100)
        except Exception as exc:  # noqa: BLE001 — показываем текст ошибки на фронте
            update_job(job_id, status='error', error=str(exc),
                       traceback=traceback.format_exc(), finished_at=_now())
        finally:
            if cleanup:
                try:
                    cleanup()
                except Exception:
                    pass

    threading.Thread(target=runner, daemon=True).start()
    return job_id


def serialize_job(job):
    """Готовый к отдаче JSON без внутренних полей."""
    if not job:
        return None
    elapsed = None
    if job.get('started_at'):
        end = job.get('finished_at') or _now()
        elapsed = round(end - job['started_at'], 1)
    return {
        'id': job['id'],
        'title': job.get('title', ''),
        'status': job['status'],
        'result': job.get('result'),
        'error': job.get('error', ''),
        'progress': job.get('progress', 0),
        'message': job.get('message', ''),
        'partial': job.get('partial'),
        'elapsed_seconds': elapsed,
    }
