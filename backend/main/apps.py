from django.apps import AppConfig


class MainConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'main'

    def ready(self):
        # Фоновый опрос Telegram (getUpdates) — работает без публичного webhook.
        # Запускаем только в основном веб-процессе (daphne), не в manage.py-командах.
        import sys
        if any('daphne' in a for a in sys.argv):
            _start_telegram_poller()
            _start_sla_reminder_loop()


def _start_sla_reminder_loop():
    """Раз в 5 минут проверяем заявки с истекающим регламентным сроком."""
    import threading
    import time

    def loop():
        from main.sla_notifications import (
            send_control_reminders, send_escalations, send_sla_reminders,
        )

        time.sleep(45)  # даём приложению подняться после рестарта
        while True:
            try:
                stats = send_sla_reminders()
                if stats['sent']:
                    print(f'[SLA] Напоминаний отправлено: {stats["sent"]} '
                          f'(получателей: {stats["recipients"]})')
                esc = send_escalations()
                if esc['escalated']:
                    print(f'[SLA] Эскалаций: {esc["escalated"]} '
                          f'(получателей: {esc["recipients"]})')
                ctrl = send_control_reminders()
                if ctrl['sent']:
                    print(f'[Контроль] Напоминаний: {ctrl["sent"]} '
                          f'(получателей: {ctrl["recipients"]})')
                # Смены: авто-закрытие вечером и утреннее напоминание открыть смену
                from main import shift_service
                closed = shift_service.auto_close_shifts()
                if closed:
                    print(f'[Смена] Авто-закрыто смен: {len(closed)}')
                rem = shift_service.send_shift_reminders()
                if rem.get('sent'):
                    print(f'[Смена] Напоминаний открыть смену: {rem["sent"]}')
            except Exception as e:
                print('[SLA] Ошибка напоминаний:', e)
            time.sleep(300)

    t = threading.Thread(target=loop, daemon=True, name='sla-reminders')
    t.start()


def _start_telegram_poller():
    import threading
    import time

    def loop():
        from main import telegram_service as tg

        # getUpdates конфликтует с webhook — снимаем webhook при старте
        try:
            tg.delete_webhook()
        except Exception as e:
            print('[Telegram poll] deleteWebhook error:', e)

        while True:
            try:
                # Бот не настроен/выключен — не крутим цикл вхолостую (100% CPU)
                if not tg.get_token():
                    time.sleep(30)
                    continue
                updates = tg.poll_updates()
                for update in updates:
                    msg = update.get('message')
                    if not msg:
                        continue
                    chat = msg.get('chat', {})
                    tg.handle_incoming_message(
                        chat.get('id'), chat.get('username', '') or '',
                        msg.get('text') or '',
                    )
                # Пустой ответ без long-polling (ошибка сети) — пауза, иначе busy-loop
                if not updates:
                    time.sleep(2)
            except Exception as e:
                print('[Telegram poll] error:', e)
                time.sleep(3)

    t = threading.Thread(target=loop, daemon=True, name='telegram-poller')
    t.start()
