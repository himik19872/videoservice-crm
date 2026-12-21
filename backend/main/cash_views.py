"""
Касса: приём наличных от мастеров и подтверждение поступлений на карту.

Логика:
* Диспетчер создаёт платную заявку (стоимость + тип оплаты).
* Мастер в приложении при закрытии заявки отмечает, как клиент заплатил.
  - Наличные → создаётся долг мастера (MasterCashDebt) «деньги на руках».
  - Карта/перевод/онлайн → платёж ждёт подтверждения кассиром.
* Кассир на странице «Касса»:
  - видит платежи на карту и подтверждает приход;
  - выбирает мастера, видит список его заявок «за наличные» и сумму к сдаче,
    принимает деньги и получает печатный приходный кассовый ордер (ПКО).
* Мастер в приложении (профиль) видит список заявок и сумму к сдаче,
  после приёма денег кассиром появляется отметка «сдано».

Права: просмотр — payments_view, приём/подтверждение — payments_manage.
Свои долги мастер может смотреть всегда (my_debts).
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum, Count, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Master, Payment, MasterCashDebt, CashReceipt, CashHandover, LegalEntity
from .permissions import user_has

CARD_METHODS = ('card', 'transfer', 'online')
METHOD_LABELS = {
    'cash': 'Наличные',
    'card': 'Карта',
    'transfer': 'Перевод',
    'online': 'Онлайн',
}


def _money(value, currency='₽'):
    try:
        num = float(value or 0)
    except (TypeError, ValueError):
        num = 0.0
    text = f'{num:,.2f}'.replace(',', ' ').replace('.', ',')
    return f'{text} {currency}'


def _user_name(user):
    if not user:
        return ''
    return (user.get_full_name() or user.username or '').strip()


def _master_name(master):
    if not master:
        return ''
    return (master.user.get_full_name() or master.user.username or '').strip()


def _client_name(order):
    if order and order.client:
        return order.client.name or ''
    return ''


def _next_receipt_number():
    """ПКО-2026-00001 (сквозная нумерация в пределах года)."""
    year = timezone.localdate().year
    prefix = f'ПКО-{year}-'
    last = (
        CashReceipt.objects.filter(number__startswith=prefix)
        .order_by('-number')
        .values_list('number', flat=True)
        .first()
    )
    seq = 0
    if last:
        try:
            seq = int(last.rsplit('-', 1)[-1])
        except (ValueError, IndexError):
            seq = 0
    while True:
        seq += 1
        number = f'{prefix}{seq:05d}'
        if not CashReceipt.objects.filter(number=number).exists():
            return number


def create_receipt(*, kind, amount, master=None, payer_name='', basis='',
                   received_by=None, notes=''):
    """Создать приходный кассовый ордер с автоматическим номером."""
    with transaction.atomic():
        for _ in range(10):
            try:
                receipt = CashReceipt.objects.create(
                    number=_next_receipt_number(),
                    kind=kind,
                    amount=Decimal(str(amount or 0)),
                    master=master,
                    payer_name=payer_name[:255],
                    basis=basis[:500],
                    received_by=received_by,
                    notes=notes or '',
                )
                return receipt
            except Exception:
                continue
    raise RuntimeError('Не удалось сформировать номер ПКО')


def ensure_cash_debt(payment, master=None):
    """Для наличного платежа создать долг мастера (деньги на руках).

    Возвращает MasterCashDebt или None, если мастер неизвестен.
    """
    if payment.payment_method != 'cash':
        return None
    master = master or payment.collected_by_master or getattr(payment.order, 'master', None)
    if not master:
        return None
    if payment.collected_by_master_id != master.id:
        payment.collected_by_master = master
        if not payment.collected_by_master_at:
            payment.collected_by_master_at = timezone.now()
        payment.save(update_fields=['collected_by_master', 'collected_by_master_at'])
    debt = MasterCashDebt.objects.filter(order=payment.order, is_paid_to_office=False).first()
    if debt:
        if not debt.payment_id:
            debt.payment = payment
            debt.save(update_fields=['payment'])
        return debt
    return MasterCashDebt.objects.create(
        master=master,
        order=payment.order,
        payment=payment,
        amount=payment.amount,
        notes=f'Наличные от клиента по заявке {payment.order.number}',
    )


def _receipt_dict(r):
    return {
        'id': r.id,
        'number': r.number,
        'kind': r.kind,
        'kind_display': r.get_kind_display(),
        'amount': float(r.amount),
        'master_id': r.master_id,
        'master_name': _master_name(r.master),
        'payer_name': r.payer_name,
        'basis': r.basis,
        'received_by_name': _user_name(r.received_by),
        'notes': r.notes,
        'created_at': r.created_at.isoformat(),
        'created_at_display': timezone.localtime(r.created_at).strftime('%d.%m.%Y %H:%M'),
        'payments_count': r.payments.count(),
    }


def _next_number(model, prefix):
    """Следующий номер документа: РКО-2026-00001, ПКО-2026-00001 и т.п."""
    year = timezone.localdate().year
    base = f'{prefix}-{year}-'
    last = (
        model.objects.filter(number__startswith=base)
        .order_by('-number')
        .values_list('number', flat=True)
        .first()
    )
    seq = 0
    if last:
        try:
            seq = int(last.rsplit('-', 1)[-1])
        except (ValueError, IndexError):
            seq = 0
    while True:
        seq += 1
        number = f'{base}{seq:05d}'
        if not model.objects.filter(number=number).exists():
            return number


def _handover_dict(h):
    return {
        'id': h.id,
        'number': h.number,
        'amount': float(h.amount),
        'handed_by_name': _user_name(h.handed_by),
        'received_by_id': h.received_by_id,
        'recipient_name': h.recipient_name or _user_name(h.received_by),
        'basis': h.basis,
        'notes': h.notes,
        'created_at': h.created_at.isoformat(),
        'created_at_display': timezone.localtime(h.created_at).strftime('%d.%m.%Y %H:%M'),
        'receipts_count': h.receipts.count(),
    }


def _payment_dict(p):
    """Платёж для отчёта по карте."""
    order = p.order
    return {
        'id': p.id,
        'order_id': p.order_id,
        'order_number': order.number if order else '',
        'client_name': _client_name(order),
        'master_name': _master_name(p.collected_by_master),
        'method': p.payment_method,
        'method_display': p.get_payment_method_display(),
        'amount': float(p.amount),
        'paid_at': p.paid_at.isoformat(),
        'paid_at_display': timezone.localtime(p.paid_at).strftime('%d.%m.%Y %H:%M'),
        'confirmed_by_name': _user_name(p.cashier_confirmed_by),
        'confirmed_at_display': (
            timezone.localtime(p.cashier_confirmed_at).strftime('%d.%m.%Y %H:%M')
            if p.cashier_confirmed_at else ''
        ),
        'receipt_id': p.receipt_id,
        'receipt_number': p.receipt.number if p.receipt_id else '',
    }


def accept_master_debts(master, debts, user, notes=''):
    """Принять наличные от мастера: создать ПКО, закрыть долги и платежи."""
    debts = list(debts)
    total = sum(d.amount for d in debts)
    numbers = [d.order.number for d in debts if d.order_id and getattr(d, 'order', None)]
    basis = 'Сдача наличных по заявкам: ' + ', '.join(numbers[:30])
    if len(numbers) > 30:
        basis += f' и ещё {len(numbers) - 30}'
    elif not numbers:
        basis = 'Сдача наличных за выполненные работы'

    receipt = create_receipt(
        kind='cash_master',
        amount=total,
        master=master,
        payer_name=_master_name(master),
        basis=basis,
        received_by=user,
        notes=notes or '',
    )

    now = timezone.now()
    for d in debts:
        d.is_paid_to_office = True
        d.paid_to_office_at = now
        d.accepted_by = user
        d.receipt = receipt
        d.save(update_fields=['is_paid_to_office', 'paid_to_office_at', 'accepted_by', 'receipt'])
        if d.payment_id:
            Payment.objects.filter(id=d.payment_id).update(
                cashier_confirmed=True,
                cashier_confirmed_at=now,
                cashier_confirmed_by=user,
                is_submitted_to_office=True,
                receipt=receipt,
            )
    return _receipt_dict(receipt)


class CashRegisterViewSet(viewsets.ViewSet):
    """Касса: очередь, приём наличных от мастеров, подтверждение карты, ПКО."""

    # ── Очередь кассира ───────────────────────────────────────────────────

    @action(detail=False, methods=['get'], url_path='queue')
    def queue(self, request):
        """Всё, что ждёт кассира: карты к подтверждению и наличные у мастеров."""
        if not user_has(request.user, 'payments_view'):
            return Response({'error': 'Нет права «Финансы»'}, status=403)

        # 1. Платежи на карту/перевод/онлайн, ожидающие подтверждения прихода
        cards_qs = (
            Payment.objects.filter(
                is_received=True,
                cashier_confirmed=False,
                payment_method__in=CARD_METHODS,
            )
            .select_related('order', 'order__client', 'collected_by_master__user')
            .order_by('paid_at')
        )
        cards = []
        for p in cards_qs[:200]:
            cards.append({
                'id': p.id,
                'order_id': p.order_id,
                'order_number': p.order.number if p.order else '',
                'client_name': _client_name(p.order),
                'master_id': p.collected_by_master_id,
                'master_name': _master_name(p.collected_by_master),
                'amount': float(p.amount),
                'method': p.payment_method,
                'method_display': p.get_payment_method_display(),
                'paid_at': p.paid_at.isoformat(),
                'paid_at_display': timezone.localtime(p.paid_at).strftime('%d.%m.%Y %H:%M'),
                'notes': p.notes,
            })

        # 2. Наличные на руках у мастеров
        debts_qs = (
            MasterCashDebt.objects.filter(is_paid_to_office=False)
            .select_related('master', 'master__user', 'order', 'order__client', 'payment')
            .order_by('created_at')
        )
        by_master = {}
        for d in debts_qs:
            bucket = by_master.setdefault(d.master_id, {
                'id': d.master_id,
                'name': _master_name(d.master),
                'phone': d.master.phone if d.master else '',
                'amount': 0.0,
                'debts_count': 0,
                'oldest_at': d.created_at.isoformat(),
                'debts': [],
            })
            bucket['amount'] = round(bucket['amount'] + float(d.amount), 2)
            bucket['debts_count'] += 1
            if d.created_at.isoformat() < bucket['oldest_at']:
                bucket['oldest_at'] = d.created_at.isoformat()
            bucket['debts'].append({
                'id': d.id,
                'order_id': d.order_id,
                'order_number': d.order.number if d.order else '',
                'client_name': _client_name(d.order),
                'amount': float(d.amount),
                'payment_id': d.payment_id,
                'method': (d.payment.payment_method if d.payment else 'cash'),
                'method_display': (d.payment.get_payment_method_display() if d.payment else 'Наличные'),
                'created_at': d.created_at.isoformat(),
                'created_at_display': timezone.localtime(d.created_at).strftime('%d.%m.%Y %H:%M'),
                'notes': d.notes,
            })
        masters = list(by_master.values())
        masters.sort(key=lambda m: (-m['amount'], m['name']))
        for m in masters:
            oldest = timezone.datetime.fromisoformat(m['oldest_at'])
            if timezone.is_naive(oldest):
                oldest = timezone.make_aware(oldest)
            m['oldest_days'] = max(0, (timezone.now() - oldest).days)

        today_start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        receipts_today = CashReceipt.objects.filter(created_at__gte=today_start)
        today_sum = receipts_today.aggregate(s=Sum('amount'))['s'] or 0

        return Response({
            'cards': cards,
            'masters': masters,
            'summary': {
                'cards_count': len(cards),
                'cards_amount': round(sum(c['amount'] for c in cards), 2),
                'cash_amount': round(sum(m['amount'] for m in masters), 2),
                'cash_masters': len(masters),
                'cash_debts': sum(m['debts_count'] for m in masters),
                'today_received': float(today_sum),
                'today_receipts': receipts_today.count(),
            },
        })

    # ── Приём наличных от мастера ────────────────────────────────────────

    @action(detail=False, methods=['post'], url_path='accept_master')
    def accept_master(self, request):
        """Кассир принял наличные от мастера → ПКО, долги закрыты."""
        if not user_has(request.user, 'payments_manage'):
            return Response({'error': 'Нет права «Финансы: управление»'}, status=403)

        master_id = request.data.get('master_id')
        debt_ids = request.data.get('debt_ids')
        notes = (request.data.get('notes') or '').strip()

        qs = MasterCashDebt.objects.filter(is_paid_to_office=False).select_related(
            'order', 'order__client', 'master', 'master__user', 'payment'
        )
        if master_id:
            qs = qs.filter(master_id=master_id)
        if debt_ids:
            try:
                qs = qs.filter(id__in=[int(x) for x in debt_ids])
            except (TypeError, ValueError):
                return Response({'error': 'Некорректный список заявок'}, status=400)

        debts = list(qs)
        if not debts:
            return Response({'error': 'У мастера нет наличных к сдаче'}, status=400)

        master_ids = {d.master_id for d in debts}
        if len(master_ids) > 1:
            return Response({'error': 'Выберите одного мастера'}, status=400)
        master = debts[0].master
        receipt = accept_master_debts(master, debts, request.user, notes=notes)

        return Response({
            'ok': True,
            'accepted_count': len(debts),
            'amount': float(sum(d.amount for d in debts)),
            'receipt': receipt,
        })

    # ── Подтверждение поступления на карту ───────────────────────────────

    @action(detail=False, methods=['post'], url_path='confirm_card')
    def confirm_card(self, request):
        """Кассир подтвердил приход денег на карту / счёт → ПКО."""
        if not user_has(request.user, 'payments_manage'):
            return Response({'error': 'Нет права «Финансы: управление»'}, status=403)

        payment_id = request.data.get('payment_id')
        notes = (request.data.get('notes') or '').strip()
        if not payment_id:
            return Response({'error': 'Не указан платёж'}, status=400)

        payment = (
            Payment.objects.select_related('order', 'order__client', 'collected_by_master__user')
            .filter(pk=payment_id)
            .first()
        )
        if not payment:
            return Response({'error': 'Платёж не найден'}, status=404)
        if payment.cashier_confirmed:
            return Response({'error': 'Платёж уже подтверждён'}, status=400)

        order_number = payment.order.number if payment.order else ''
        basis = f'Оплата по заявке {order_number} ({payment.get_payment_method_display()})'
        payer = _master_name(payment.collected_by_master) or _client_name(payment.order)
        receipt = create_receipt(
            kind='card',
            amount=payment.amount,
            master=payment.collected_by_master,
            payer_name=payer,
            basis=basis,
            received_by=request.user,
            notes=notes,
        )
        now = timezone.now()
        payment.cashier_confirmed = True
        payment.cashier_confirmed_at = now
        payment.cashier_confirmed_by = request.user
        payment.is_submitted_to_office = True
        payment.receipt = receipt
        payment.save(update_fields=[
            'cashier_confirmed', 'cashier_confirmed_at', 'cashier_confirmed_by',
            'is_submitted_to_office', 'receipt',
        ])

        return Response({
            'ok': True,
            'amount': float(payment.amount),
            'receipt': _receipt_dict(receipt),
        })

    # ── Приходные ордера ─────────────────────────────────────────────────

    @action(detail=False, methods=['get'], url_path='receipts')
    def receipts(self, request):
        """Список приходных кассовых ордеров с фильтрами."""
        if not user_has(request.user, 'payments_view'):
            return Response({'error': 'Нет права «Финансы»'}, status=403)

        qs = CashReceipt.objects.select_related('master__user', 'received_by')
        kind = (request.query_params.get('kind') or '').strip()
        if kind:
            qs = qs.filter(kind=kind)
        date_from = (request.query_params.get('date_from') or '').strip()
        date_to = (request.query_params.get('date_to') or '').strip()
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        q = (request.query_params.get('q') or '').strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(
                Q(number__icontains=q) | Q(payer_name__icontains=q) |
                Q(basis__icontains=q) | Q(master__user__first_name__icontains=q) |
                Q(master__user__last_name__icontains=q)
            )

        total = qs.aggregate(s=Sum('amount'))['s'] or 0
        items = [_receipt_dict(r) for r in qs.order_by('-created_at')[:300]]

        # Сводка по дням (последние 30 записей)
        by_day = (
            qs.annotate(day=TruncDate('created_at'))
            .values('day')
            .annotate(total=Sum('amount'), count=Count('id'))
            .order_by('-day')[:30]
        )
        days = [
            {'day': row['day'].strftime('%d.%m.%Y'), 'total': float(row['total'] or 0), 'count': row['count']}
            for row in by_day if row['day']
        ]

        return Response({
            'count': qs.count(),
            'total': float(total),
            'items': items,
            'by_day': days,
        })

    @action(detail=False, methods=['get'], url_path='receipts/(?P<receipt_id>[^/.]+)/print')
    def print_receipt(self, request, receipt_id=None):
        """Печатная форма приходного кассового ордера (КО-1)."""
        if not user_has(request.user, 'payments_view'):
            return HttpResponse('Нет права на печать ПКО', status=403, content_type='text/html; charset=utf-8')

        receipt = CashReceipt.objects.select_related('master__user', 'received_by').filter(pk=receipt_id).first()
        if not receipt:
            return HttpResponse('Ордер не найден', status=404, content_type='text/html; charset=utf-8')

        from .views import amount_in_words
        from html import escape

        le = LegalEntity.objects.filter(is_default=True).first() or LegalEntity.objects.first()
        org = ''
        if le:
            org = escape(le.name or '')
            requisites = []
            if le.inn:
                requisites.append(f'ИНН {escape(le.inn)}')
            if le.kpp:
                requisites.append(f'КПП {escape(le.kpp)}')
            if le.ogrn:
                requisites.append(f'ОГРН {escape(le.ogrn)}')
            if requisites:
                org += '<div class="small">' + ' · '.join(requisites) + '</div>'
        if not org:
            org = 'Видео Сервис'

        total = float(receipt.amount)
        words = amount_in_words(total)
        dt = timezone.localtime(receipt.created_at)
        date_str = dt.strftime('%d.%m.%Y')
        number = escape(receipt.number)
        payer = escape(receipt.payer_name or '—')
        basis = escape(receipt.basis or '—')
        cashier = escape(_user_name(receipt.received_by) or '—')
        kind_display = escape(receipt.get_kind_display())
        notes = escape(receipt.notes or '')

        html = f'''<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Приходный кассовый ордер {number}</title>
<style>
  @page {{ size: A4; margin: 15mm; }}
  body {{ font-family: 'Times New Roman', Times, serif; font-size: 14px; color: #000; }}
  .org {{ font-size: 15px; font-weight: bold; margin-bottom: 14px; border-bottom: 2px solid #000; padding-bottom: 8px; }}
  .small {{ font-weight: normal; font-size: 12px; }}
  .title {{ text-align: center; font-size: 18px; font-weight: bold; letter-spacing: 1px; margin: 18px 0 4px; }}
  .subtitle {{ text-align: center; font-size: 12px; margin-bottom: 14px; }}
  table.k {{ width: 100%; border-collapse: collapse; margin-bottom: 10px; }}
  table.k td {{ border: 1px solid #000; padding: 6px 8px; vertical-align: top; }}
  table.k td.lbl {{ width: 32%; font-size: 12px; background: #f3f3f3; }}
  .num {{ font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .line {{ border-bottom: 1px solid #000; display: inline-block; min-width: 150px; }}
  .signs {{ margin-top: 22px; display: flex; justify-content: space-between; font-size: 13px; }}
  .signs .sig {{ width: 45%; }}
  .cut {{ border-top: 1px dashed #777; margin: 34px 0 26px; }}
  .receipt-title {{ text-align: center; font-size: 16px; font-weight: bold; margin-bottom: 12px; }}
  .muted {{ color: #555; font-size: 12px; }}
  .print-btn {{ margin-top: 18px; }}
  @media print {{ .no-print {{ display: none; }} }}
</style>
</head>
<body>
  <div class="org">{org}</div>

  <div class="title">ПРИХОДНЫЙ КАССОВЫЙ ОРДЕР № {number}</div>
  <div class="subtitle">Форма по ОКУД 0310001 · от {date_str} г.</div>

  <table class="k">
    <tr><td class="lbl">Организация</td><td>{org}</td></tr>
    <tr><td class="lbl">Вид операции</td><td>{kind_display}</td></tr>
    <tr><td class="lbl">Принято от</td><td><b>{payer}</b></td></tr>
    <tr><td class="lbl">Основание</td><td>{basis}</td></tr>
    <tr><td class="lbl">Сумма</td><td class="num"><b>{_money(total)}</b></td></tr>
    <tr><td class="lbl">Сумма прописью</td><td>{escape(words)}</td></tr>
    <tr><td class="lbl">В том числе НДС</td><td>без налога (НДС)</td></tr>
    {f'<tr><td class="lbl">Примечание</td><td>{notes}</td></tr>' if notes else ''}
  </table>

  <div class="signs">
    <div class="sig">Кассир: <span class="line"></span> / {cashier} /</div>
    <div class="sig">Подпись: <span class="line"></span></div>
  </div>

  <div class="cut"></div>

  <div class="receipt-title">КВИТАНЦИЯ К ПРИХОДНОМУ КАССОВОМУ ОРДЕРУ № {number}</div>
  <div class="subtitle">от {date_str} г.</div>
  <table class="k">
    <tr><td class="lbl">Принято от</td><td><b>{payer}</b></td></tr>
    <tr><td class="lbl">Основание</td><td>{basis}</td></tr>
    <tr><td class="lbl">Сумма</td><td class="num"><b>{_money(total)}</b></td></tr>
    <tr><td class="lbl">Сумма прописью</td><td>{escape(words)}</td></tr>
  </table>
  <div class="signs">
    <div class="sig">Кассир: <span class="line"></span> / {cashier} /</div>
    <div class="sig">«___» ____________ 20___ г.</div>
  </div>

  <div class="no-print print-btn">
    <button onclick="window.print()" style="padding:10px 20px;font-size:14px;cursor:pointer;">🖨 Печать</button>
  </div>
</body>
</html>'''
        return HttpResponse(html, content_type='text/html; charset=utf-8')

    # ── Для мастера (мобильное приложение) ───────────────────────────────

    @action(detail=False, methods=['get'], url_path='my_debts')
    def my_debts(self, request):
        """Наличные мастера: что к сдаче и что уже сдано (для профиля в приложении)."""
        master = getattr(request.user, 'master_profile', None)
        if not master:
            return Response({'total': 0.0, 'count': 0, 'pending': [], 'submitted': []})

        pending_qs = (
            MasterCashDebt.objects.filter(master=master, is_paid_to_office=False)
            .select_related('order', 'payment')
            .order_by('created_at')
        )
        pending = []
        total = 0.0
        now = timezone.now()
        for d in pending_qs:
            total += float(d.amount)
            pending.append({
                'id': d.id,
                'order_id': d.order_id,
                'order_number': d.order.number if d.order else '',
                'client_name': _client_name(d.order),
                'amount': float(d.amount),
                'created_at': d.created_at.isoformat(),
                'created_at_display': timezone.localtime(d.created_at).strftime('%d.%m.%Y'),
                'days_ago': max(0, (now - d.created_at).days),
            })

        submitted_qs = (
            MasterCashDebt.objects.filter(master=master, is_paid_to_office=True)
            .select_related('order', 'receipt')
            .order_by('-paid_to_office_at')[:30]
        )
        submitted = []
        for d in submitted_qs:
            submitted.append({
                'id': d.id,
                'order_id': d.order_id,
                'order_number': d.order.number if d.order else '',
                'client_name': _client_name(d.order),
                'amount': float(d.amount),
                'submitted_at': d.paid_to_office_at.isoformat() if d.paid_to_office_at else None,
                'submitted_at_display': (
                    timezone.localtime(d.paid_to_office_at).strftime('%d.%m.%Y')
                    if d.paid_to_office_at else ''
                ),
                'receipt_number': d.receipt.number if d.receipt else '',
            })

        return Response({
            'total': round(total, 2),
            'count': len(pending),
            'pending': pending,
            'submitted': submitted,
        })

    # ── Касса: остаток и сдача генеральному директору ────────────────────

    @staticmethod
    def _period(request):
        """Период отчёта: date_from/date_to (по умолчанию — текущий месяц)."""
        from datetime import datetime as _dt
        today = timezone.localdate()
        date_from = (request.query_params.get('date_from') or '').strip()
        date_to = (request.query_params.get('date_to') or '').strip()
        try:
            d_from = _dt.strptime(date_from, '%Y-%m-%d').date() if date_from else today.replace(day=1)
            d_to = _dt.strptime(date_to, '%Y-%m-%d').date() if date_to else today
        except ValueError:
            d_from, d_to = today.replace(day=1), today
        if d_to < d_from:
            d_from, d_to = d_to, d_from
        return d_from, d_to

    @action(detail=False, methods=['get'], url_path='box')
    def box(self, request):
        """Состояние кассы: остаток наличных, ордера в кассе, история сдачи."""
        if not user_has(request.user, 'payments_view'):
            return Response({'error': 'Нет права «Финансы»'}, status=403)

        cash_receipts = CashReceipt.objects.filter(kind='cash_master')
        incoming_total = cash_receipts.aggregate(s=Sum('amount'))['s'] or 0
        handed_total = CashHandover.objects.aggregate(s=Sum('amount'))['s'] or 0
        balance = float(incoming_total) - float(handed_total)

        in_box_qs = (
            cash_receipts.filter(handover__isnull=True)
            .select_related('master__user', 'received_by')
            .order_by('created_at')
        )
        in_box = [_receipt_dict(r) for r in in_box_qs]

        handovers_qs = (
            CashHandover.objects.select_related('handed_by', 'received_by')
            .order_by('-created_at')[:100]
        )
        handovers = [_handover_dict(h) for h in handovers_qs]

        from django.contrib.auth.models import User as AuthUser
        recipients = []
        for u in AuthUser.objects.filter(is_active=True).select_related('profile').order_by('last_name', 'first_name'):
            role = getattr(getattr(u, 'profile', None), 'role', '')
            if role in ('general_director', 'admin'):
                recipients.append({
                    'id': u.id,
                    'name': (u.get_full_name() or u.username).strip(),
                    'role': role,
                    'role_display': 'Генеральный директор' if role == 'general_director' else 'Администратор',
                })

        return Response({
            'incoming_total': round(float(incoming_total), 2),
            'handed_total': round(float(handed_total), 2),
            'balance': round(balance, 2),
            'receipts_in_box': in_box,
            'receipts_in_box_count': len(in_box),
            'handovers': handovers,
            'recipients': recipients,
        })

    @action(detail=False, methods=['post'], url_path='handover')
    def make_handover(self, request):
        """Кассир сдаёт наличные из кассы генеральному директору (РКО)."""
        if not user_has(request.user, 'payments_manage'):
            return Response({'error': 'Нет права «Финансы: управление»'}, status=403)

        from django.contrib.auth.models import User as AuthUser

        received_by_id = request.data.get('received_by_id')
        recipient = None
        if received_by_id:
            try:
                recipient = AuthUser.objects.select_related('profile').filter(id=int(received_by_id)).first()
            except (TypeError, ValueError):
                recipient = None
        if not recipient:
            return Response({'error': 'Укажите получателя (генерального директора)'}, status=400)

        receipt_ids = request.data.get('receipt_ids')
        qs = CashReceipt.objects.filter(kind='cash_master', handover__isnull=True)
        if receipt_ids is not None:
            try:
                ids = [int(x) for x in receipt_ids]
            except (TypeError, ValueError):
                return Response({'error': 'Некорректный список ордеров'}, status=400)
            if not ids:
                return Response({'error': 'Не выбраны ордера для сдачи'}, status=400)
            qs = qs.filter(id__in=ids)

        receipts = list(qs.order_by('created_at'))
        if not receipts:
            return Response({'error': 'Нет наличных в кассе для сдачи'}, status=400)

        amount = sum(r.amount for r in receipts)
        numbers = [r.number for r in receipts]
        basis = 'Сдача наличных из кассы'
        if numbers:
            basis += ': ' + ', '.join(numbers[:30])
            if len(numbers) > 30:
                basis += f' и ещё {len(numbers) - 30}'
        recipient_name = (recipient.get_full_name() or recipient.username).strip()
        notes = (request.data.get('notes') or '').strip()

        with transaction.atomic():
            ho = CashHandover.objects.create(
                number=_next_number(CashHandover, 'РКО'),
                amount=amount,
                handed_by=request.user,
                received_by=recipient,
                recipient_name=recipient_name,
                basis=basis[:500],
                notes=notes,
            )
            CashReceipt.objects.filter(id__in=[r.id for r in receipts]).update(handover=ho)

        return Response({
            'ok': True,
            'amount': float(amount),
            'receipts_count': len(receipts),
            'handover': _handover_dict(ho),
        })

    @action(detail=False, methods=['get'], url_path='handovers')
    def handovers(self, request):
        """Журнал сдачи кассы (РКО)."""
        if not user_has(request.user, 'payments_view'):
            return Response({'error': 'Нет права «Финансы»'}, status=403)

        d_from, d_to = self._period(request)
        qs = CashHandover.objects.select_related('handed_by', 'received_by').filter(
            created_at__date__range=(d_from, d_to)
        )
        total = qs.aggregate(s=Sum('amount'))['s'] or 0
        items = [_handover_dict(h) for h in qs.order_by('-created_at')[:300]]
        return Response({
            'period': {'date_from': d_from.isoformat(), 'date_to': d_to.isoformat()},
            'count': qs.count(),
            'total': float(total),
            'items': items,
        })

    @action(detail=False, methods=['get'], url_path='handovers/(?P<handover_id>[^/.]+)/print')
    def print_handover(self, request, handover_id=None):
        """Печатная форма расходного кассового ордера (РКО)."""
        if not user_has(request.user, 'payments_view'):
            return HttpResponse('Нет права на печать РКО', status=403, content_type='text/html; charset=utf-8')

        ho = CashHandover.objects.select_related('handed_by', 'received_by').filter(pk=handover_id).first()
        if not ho:
            return HttpResponse('Ордер не найден', status=404, content_type='text/html; charset=utf-8')

        from .views import amount_in_words
        from html import escape

        le = LegalEntity.objects.filter(is_default=True).first() or LegalEntity.objects.first()
        org = ''
        if le:
            org = escape(le.name or '')
            requisites = []
            if le.inn:
                requisites.append(f'ИНН {escape(le.inn)}')
            if le.kpp:
                requisites.append(f'КПП {escape(le.kpp)}')
            if le.ogrn:
                requisites.append(f'ОГРН {escape(le.ogrn)}')
            if requisites:
                org += '<div class="small">' + ' · '.join(requisites) + '</div>'
        if not org:
            org = 'Видео Сервис'

        total = float(ho.amount)
        words = amount_in_words(total)
        dt = timezone.localtime(ho.created_at)
        date_str = dt.strftime('%d.%m.%Y')
        number = escape(ho.number)
        recipient = escape(ho.recipient_name or _user_name(ho.received_by) or '—')
        basis = escape(ho.basis or '—')
        cashier = escape(_user_name(ho.handed_by) or '—')
        notes = escape(ho.notes or '')

        html = f'''<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Расходный кассовый ордер {number}</title>
<style>
  @page {{ size: A4; margin: 15mm; }}
  body {{ font-family: 'Times New Roman', Times, serif; font-size: 14px; color: #000; }}
  .org {{ font-size: 15px; font-weight: bold; margin-bottom: 14px; border-bottom: 2px solid #000; padding-bottom: 8px; }}
  .small {{ font-weight: normal; font-size: 12px; }}
  .title {{ text-align: center; font-size: 18px; font-weight: bold; letter-spacing: 1px; margin: 18px 0 4px; }}
  .subtitle {{ text-align: center; font-size: 12px; margin-bottom: 14px; }}
  table.k {{ width: 100%; border-collapse: collapse; margin-bottom: 10px; }}
  table.k td {{ border: 1px solid #000; padding: 6px 8px; vertical-align: top; }}
  table.k td.lbl {{ width: 32%; font-size: 12px; background: #f3f3f3; }}
  .num {{ font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .line {{ border-bottom: 1px solid #000; display: inline-block; min-width: 150px; }}
  .signs {{ margin-top: 22px; display: flex; justify-content: space-between; font-size: 13px; }}
  .signs .sig {{ width: 45%; }}
  .muted {{ color: #555; font-size: 12px; }}
  .print-btn {{ margin-top: 18px; }}
  @media print {{ .no-print {{ display: none; }} }}
</style>
</head>
<body>
  <div class="org">{org}</div>

  <div class="title">РАСХОДНЫЙ КАССОВЫЙ ОРДЕР № {number}</div>
  <div class="subtitle">Форма по ОКУД 0310002 · от {date_str} г.</div>

  <table class="k">
    <tr><td class="lbl">Организация</td><td>{org}</td></tr>
    <tr><td class="lbl">Выдать</td><td><b>{recipient}</b></td></tr>
    <tr><td class="lbl">Основание</td><td>{basis}</td></tr>
    <tr><td class="lbl">Сумма</td><td class="num"><b>{_money(total)}</b></td></tr>
    <tr><td class="lbl">Сумма прописью</td><td>{escape(words)}</td></tr>
    {f'<tr><td class="lbl">Примечание</td><td>{notes}</td></tr>' if notes else ''}
  </table>

  <div class="signs">
    <div class="sig">Руководитель: <span class="line"></span> / {recipient} /</div>
    <div class="sig">Кассир: <span class="line"></span> / {cashier} /</div>
  </div>
  <div class="signs" style="margin-top: 14px;">
    <div class="sig">Получил: <span class="line"></span> / {recipient} /</div>
    <div class="sig">«___» ____________ 20___ г.</div>
  </div>

  <div class="no-print print-btn">
    <button onclick="window.print()" style="padding:10px 20px;font-size:14px;cursor:pointer;">🖨 Печать</button>
  </div>
</body>
</html>'''
        return HttpResponse(html, content_type='text/html; charset=utf-8')

    # ── Отчёт кассира по платежам на карту ───────────────────────────────

    @action(detail=False, methods=['get'], url_path='card_report')
    def card_report(self, request):
        """Отчёт по безналичным платежам, подтверждённым кассой за период."""
        if not user_has(request.user, 'payments_view'):
            return Response({'error': 'Нет права «Финансы»'}, status=403)

        d_from, d_to = self._period(request)
        qs = (
            Payment.objects.filter(
                is_received=True, cashier_confirmed=True, payment_method__in=CARD_METHODS,
            ).filter(
                Q(cashier_confirmed_at__date__range=(d_from, d_to)) |
                Q(cashier_confirmed_at__isnull=True, paid_at__date__range=(d_from, d_to))
            )
            .select_related('order', 'order__client', 'collected_by_master__user',
                            'cashier_confirmed_by', 'receipt')
            .order_by('cashier_confirmed_at', 'paid_at')
        )
        items = []
        total = 0.0
        by_method = {}
        for p in qs:
            item = _payment_dict(p)
            items.append(item)
            total += item['amount']
            by_method[item['method']] = round(by_method.get(item['method'], 0) + item['amount'], 2)

        pending_qs = (
            Payment.objects.filter(
                is_received=True, cashier_confirmed=False, payment_method__in=CARD_METHODS,
            )
            .select_related('order', 'order__client', 'collected_by_master__user')
            .order_by('paid_at')
        )
        pending = []
        pending_total = 0.0
        for p in pending_qs[:200]:
            item = _payment_dict(p)
            pending.append(item)
            pending_total += item['amount']

        return Response({
            'period': {'date_from': d_from.isoformat(), 'date_to': d_to.isoformat()},
            'count': len(items),
            'total': round(total, 2),
            'by_method': by_method,
            'items': items,
            'pending_count': len(pending),
            'pending_total': round(pending_total, 2),
            'pending': pending,
        })

    @action(detail=False, methods=['get'], url_path='card_report/print')
    def print_card_report(self, request):
        """Печатная форма отчёта кассира по платежам на карту."""
        if not user_has(request.user, 'payments_view'):
            return HttpResponse('Нет права на отчёт', status=403, content_type='text/html; charset=utf-8')

        d_from, d_to = self._period(request)
        qs = (
            Payment.objects.filter(
                is_received=True, cashier_confirmed=True, payment_method__in=CARD_METHODS,
            ).filter(
                Q(cashier_confirmed_at__date__range=(d_from, d_to)) |
                Q(cashier_confirmed_at__isnull=True, paid_at__date__range=(d_from, d_to))
            )
            .select_related('order', 'order__client', 'collected_by_master__user',
                            'cashier_confirmed_by', 'receipt')
            .order_by('cashier_confirmed_at', 'paid_at')
        )
        rows = []
        total = 0.0
        by_method = {}
        for p in qs:
            d = _payment_dict(p)
            total += d['amount']
            by_method[d['method']] = round(by_method.get(d['method'], 0) + d['amount'], 2)
            rows.append(d)

        from html import escape
        from .views import amount_in_words

        user = request.user
        cashier_name = escape(_user_name(user) or '—')
        rows_html = ''.join(
            f"""<tr>
              <td class="num">{i}</td>
              <td>{escape(r['confirmed_at_display'] or r['paid_at_display'])}</td>
              <td>{escape(r['order_number'])}</td>
              <td>{escape(r['client_name'] or '—')}</td>
              <td>{escape(r['master_name'] or '—')}</td>
              <td>{escape(r['method_display'])}</td>
              <td class="num">{_money(r['amount'])}</td>
              <td>{escape(r['receipt_number'] or '—')}</td>
            </tr>"""
            for i, r in enumerate(rows, start=1)
        )
        if not rows_html:
            rows_html = '<tr><td colspan="8" style="text-align:center;padding:16px;">Платежей за период нет</td></tr>'

        by_method_html = ' · '.join(
            f'{escape(METHOD_LABELS.get(m, m))}: {_money(s)}' for m, s in by_method.items()
        ) or '—'

        html = f'''<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Отчёт кассира по платежам на карту</title>
<style>
  @page {{ size: A4 landscape; margin: 12mm; }}
  body {{ font-family: 'Times New Roman', Times, serif; font-size: 13px; color: #000; }}
  h1 {{ font-size: 18px; margin: 0 0 4px; }}
  .sub {{ font-size: 13px; margin-bottom: 12px; color: #333; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th, td {{ border: 1px solid #000; padding: 5px 7px; }}
  th {{ background: #f0f0f0; font-size: 12px; }}
  .num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
  .totals {{ margin-top: 14px; font-size: 14px; }}
  .words {{ font-size: 13px; margin-top: 4px; }}
  .signs {{ margin-top: 30px; display: flex; justify-content: space-between; font-size: 13px; }}
  .signs .sig {{ width: 45%; }}
  .line {{ border-bottom: 1px solid #000; display: inline-block; min-width: 160px; }}
  .print-btn {{ margin-top: 16px; }}
  @media print {{ .no-print {{ display: none; }} }}
</style>
</head>
<body>
  <h1>Отчёт кассира по платежам на карту</h1>
  <div class="sub">Период: {d_from.strftime('%d.%m.%Y')} — {d_to.strftime('%d.%m.%Y')} · Платежей: {len(rows)}</div>

  <table>
    <thead>
      <tr>
        <th style="width:36px;">№</th>
        <th>Дата поступления</th>
        <th>Заявка</th>
        <th>Клиент</th>
        <th>Мастер</th>
        <th>Способ</th>
        <th style="width:110px;">Сумма</th>
        <th>Ордер (ПКО)</th>
      </tr>
    </thead>
    <tbody>
      {rows_html}
    </tbody>
  </table>

  <div class="totals">
    <b>Итого: {_money(total)}</b> ({len(rows)} платежей)<br/>
    <span>По способам: {by_method_html}</span>
  </div>
  <div class="words">{escape(amount_in_words(total)) if total else '—'}</div>

  <div class="signs">
    <div class="sig">Кассир: <span class="line"></span> / {cashier_name} /</div>
    <div class="sig">Проверил (гл. бухгалтер/директор): <span class="line"></span></div>
  </div>

  <div class="no-print print-btn">
    <button onclick="window.print()" style="padding:10px 20px;font-size:14px;cursor:pointer;">🖨 Печать отчёта</button>
  </div>
</body>
</html>'''
        return HttpResponse(html, content_type='text/html; charset=utf-8')
