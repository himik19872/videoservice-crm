from rest_framework import viewsets, status, filters
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAdminUser
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from .permissions import ModulePermission
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from rest_framework.authtoken.models import Token
from django_filters.rest_framework import DjangoFilterBackend
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db.models import Sum, Count
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.http import HttpResponse
from datetime import date, datetime, timedelta
from decimal import Decimal
import threading
import re
from .models import Region, Master, Client, Equipment, Order, OrderHistory, Report, Building, TraccarSettings, TraccarDevice, SystemSettings, UserProfile, WorkShift, OrderMedia, PushToken, ClientCommentHistory
from .models import AuditLog
from .models import MaxBotSettings, MaxUserLink
from .models import InventoryItem, InventoryMovement, Payment, MasterSalary
from .models import MasterCashDebt, MasterInventoryDebt, OrderMaterial, Message
from .models import LegalEntity, EstimateService, CommercialEstimate, EstimateItem, Instruction
from .models import LegalEntityBankAccount
from .models import Supplier, SupplyInvoice, SupplyInvoiceItem
from .models import IssueOrder, IssueOrderItem, PurchaseRequest, PurchaseRequestItem
from .models import OrderComment
from .models import Tool, ToolMovement
from .models import ErcAccount, ErcBillingRecord
from .models import StorageLocation
from .models import OutgoingInvoice, OutgoingInvoiceItem
from .models import CallLog
from .models import AsteriskSipPeer, AsteriskTrunk, AsteriskRoute, AsteriskIvr, AsteriskIvrOption
from .models import AsteriskVoicemail, AsteriskCallRecording
from .models import BuildingEntrance, ManagementCompany, Tariff, PaymentRecord, BewardDevice, BuildingSystem, Apartment
from .models import BuildingDuplicateIgnore
from .models import MCContact, MCPayment, MCComment, MCContract
from .models import MasterFuelRecord
from .models import ReturnRequest, ReturnOrder, ReturnOrderItem
from .models import AppVersion  # noqa
from django.db.models import Q
from .serializers import (
    RegionSerializer, MasterSerializer, ClientSerializer,
    EquipmentSerializer, OrderSerializer, OrderCreateSerializer,
    OrderStatusUpdateSerializer, OrderUpdateSerializer, ReportSerializer, UserSerializer, LoginSerializer,
    BuildingSerializer, BuildingDetailSerializer, TraccarSettingsSerializer, TraccarDeviceSerializer,
    SystemSettingsSerializer, UserProfileSerializer, WorkShiftSerializer, OrderMediaSerializer, PushTokenSerializer
)
from .serializers import InventoryItemSerializer, InventoryMovementSerializer, PaymentSerializer, MasterSalarySerializer, MessageSerializer
from .serializers import LegalEntitySerializer, LegalEntityBankAccountSerializer, EstimateServiceSerializer, CommercialEstimateSerializer, EstimateItemSerializer, InstructionSerializer
from .serializers import SupplierSerializer, SupplyInvoiceSerializer, SupplyInvoiceCreateSerializer, SupplyInvoiceReceiveSerializer
from .serializers import SupplyInvoiceItemSerializer
from .serializers import IssueOrderSerializer, IssueOrderCreateSerializer, IssueOrderItemSerializer
from .serializers import PurchaseRequestSerializer, PurchaseRequestItemSerializer
from .serializers import OrderCommentSerializer
from .serializers import ErcAccountSerializer, ErcBillingRecordSerializer
from .serializers import StorageLocationSerializer, StorageLocationDetailSerializer
from .serializers import OutgoingInvoiceSerializer, OutgoingInvoiceCreateSerializer
from .serializers import CallLogSerializer
from .serializers import ToolSerializer, ToolMovementSerializer
from .serializers import AsteriskSipPeerSerializer, AsteriskTrunkSerializer, AsteriskRouteSerializer
from .serializers import AsteriskIvrSerializer, AsteriskIvrOptionSerializer
from .serializers import AsteriskVoicemailSerializer, AsteriskCallRecordingSerializer
from .serializers import BuildingEntranceSerializer, ManagementCompanySerializer, TariffSerializer, PaymentRecordSerializer, BewardDeviceSerializer
from .serializers import BuildingSystemSerializer
from .serializers import MCContactSerializer, MCPaymentSerializer, MCCommentSerializer, MCContractSerializer
from .serializers import MasterFuelRecordSerializer
from .serializers import ApartmentSerializer, ApartmentDetailSerializer
from .serializers import AuditLogSerializer
from .serializers import ReturnRequestSerializer, ReturnOrderSerializer, ReturnOrderItemSerializer
from .serializers import AppVersionSerializer  # noqa


def run_in_background(func, *args, **kwargs):
    """Выполнить уведомление в фоне, чтобы не задерживать ответ API.

    Отправка push/Telegram/Max может занимать десятки секунд (внешние API),
    из-за чего мобильное приложение получало таймаут и показывало ошибку,
    хотя заявка уже была сохранена.
    """
    def _runner():
        from django.db import close_old_connections
        close_old_connections()
        try:
            func(*args, **kwargs)
        except Exception as e:
            print(f'[BG] {getattr(func, "__name__", "task")} error: {e}')
        finally:
            close_old_connections()

    threading.Thread(target=_runner, daemon=True).start()


class RegionViewSet(viewsets.ModelViewSet):
    queryset = Region.objects.all()
    serializer_class = RegionSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'description']


class MasterViewSet(viewsets.ModelViewSet):
    queryset = Master.objects.all()
    serializer_class = MasterSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['region', 'is_available']
    search_fields = ['user__username', 'user__first_name', 'user__last_name', 'phone']

    def perform_update(self, serializer):
        """При смене нормы расхода / цены топлива / наличия авто — пересчитать пробег."""
        old = Master.objects.filter(pk=serializer.instance.pk).values(
            'fuel_consumption', 'fuel_price', 'has_vehicle'
        ).first() or {}
        master = serializer.save()
        changed = (
            float(old.get('fuel_consumption') or 0) != float(master.fuel_consumption or 0)
            or float(old.get('fuel_price') or 0) != float(master.fuel_price or 0)
            or bool(old.get('has_vehicle')) != bool(master.has_vehicle)
        )
        if not changed:
            return master
        from .models import MasterDailyMileage
        rows = list(MasterDailyMileage.objects.filter(master=master))
        for row in rows:
            if not master.has_vehicle:
                row.fuel_liters = 0
                row.fuel_cost = 0
                continue
            liters = round(float(row.distance_km or 0) * float(master.fuel_consumption or 0) / 100.0, 2)
            row.fuel_liters = liters
            row.fuel_cost = round(liters * float(master.fuel_price or 0), 2)
        if rows:
            MasterDailyMileage.objects.bulk_update(rows, ['fuel_liters', 'fuel_cost'])
        return master

    # ══════════════════ Пробег и топливо (Traccar) ══════════════════
    @staticmethod
    def _period_start(day, period):
        if period == 'week':
            return day - timedelta(days=6)
        if period == 'month':
            return day.replace(day=1)
        return day

    @action(detail=False, methods=['get'])
    def mileage_ranking(self, request):
        """Топ мастеров по пробегу за день/неделю/месяц"""
        from django.utils.dateparse import parse_date
        from .models import MasterDailyMileage

        period = request.query_params.get('period', 'day')
        day = parse_date(request.query_params.get('date') or '') or timezone.localdate()
        start = self._period_start(day, period)

        totals = {
            row['master']: row for row in MasterDailyMileage.objects.filter(
                date__gte=start, date__lte=day,
            ).values('master').annotate(
                km=Sum('distance_km'), app_km=Sum('app_distance_km'),
            )
        }

        masters = Master.objects.select_related('user', 'region', 'traccar_device').all()
        from .shift_service import working_km as _working_km, fuel_norm as _fuel_norm, master_has_vehicle
        rows = []
        for master in masters:
            agg = totals.get(master.id, {})
            device = getattr(master, 'traccar_device', None)
            km = round(float(agg.get('km') or 0), 2)
            cons = float(master.fuel_consumption or 0)
            price = float(master.fuel_price or 0)
            has_vehicle = master_has_vehicle(master)
            wk = _working_km(master, start, day)
            # Топливо считается от «к учёту» пробега: в рабочее время,
            # либо за всё время — если топливо платится «от дома и до дома»
            billable = wk['billable_km']
            liters, fuel_cost = _fuel_norm(master, billable)
            rows.append({
                'master_id': master.id,
                'master_name': master.user.get_full_name() or master.user.username,
                'phone': master.phone,
                'region': master.region.name if master.region else '',
                'vehicle_name': master.vehicle_name,
                'has_vehicle': has_vehicle,
                'fuel_type': master.get_fuel_type_display(),
                'fuel_consumption': cons,
                'fuel_price': price,
                'distance_km': km,
                'work_distance_km': wk['work_km'],
                'billable_km': billable,
                'mileage_all_time': wk['all_time'],
                'app_distance_km': round(float(agg.get('app_km') or 0), 2),
                'fuel_liters': liters,
                'fuel_cost': fuel_cost,
                'has_tracker': device is not None,
                'is_online': bool(device and device.is_online),
                'last_update': device.last_update.isoformat() if device and device.last_update else None,
            })

        rows.sort(key=lambda r: r['distance_km'], reverse=True)
        for idx, row in enumerate(rows, 1):
            row['rank'] = idx

        return Response({
            'period': period,
            'date': str(day),
            'from': str(start),
            'total_distance_km': round(sum(r['distance_km'] for r in rows), 2),
            'total_fuel_liters': round(sum(r['fuel_liters'] for r in rows), 2),
            'total_fuel_cost': round(sum(r['fuel_cost'] for r in rows), 2),
            'rows': rows,
        })

    @action(detail=True, methods=['get'])
    def mileage(self, request, pk=None):
        """Пробег и топливо мастера по дням + точки трека для карты"""
        from django.utils.dateparse import parse_date
        from .models import MasterDailyMileage
        from .traccar_service import sync_master_day, track_for_day, get_active_settings

        master = self.get_object()
        period = request.query_params.get('period', 'week')
        day = parse_date(request.query_params.get('date') or '') or timezone.localdate()
        start = self._period_start(day, period)

        if str(request.query_params.get('sync', '')).lower() in ('1', 'true', 'yes'):
            try:
                sync_master_day(master, day, get_active_settings())
            except Exception as e:
                return Response({'error': 'Ошибка синхронизации с Traccar: {}'.format(e)}, status=500)

        rows = list(MasterDailyMileage.objects.filter(
            master=master, date__gte=start, date__lte=day,
        ).order_by('-date').values(
            'date', 'distance_km', 'app_distance_km', 'points_count',
            'fuel_liters', 'fuel_cost', 'first_point_at', 'last_point_at',
        ))
        cons = float(master.fuel_consumption or 0)
        price = float(master.fuel_price or 0)
        # Пробег в рабочее время (по графику мастера) и «к учёту» для топлива
        from .shift_service import working_km as _working_km, fuel_norm as _fuel_norm, master_has_vehicle
        has_vehicle = master_has_vehicle(master)
        wk = _working_km(master, start, day, per_day=True)
        per_day = wk.get('per_day') or {}
        all_time = wk['all_time']
        for row in rows:
            row['date'] = str(row['date'])
            work_km = round(float(per_day.get(row['date'], 0)), 2)
            row['work_distance_km'] = work_km
            # К учёту: весь пробег (топливо «от дома и до дома») или только рабочее время
            billable = float(row['distance_km'] or 0) if all_time else work_km
            row['billable_km'] = round(billable, 2)
            liters, cost = _fuel_norm(master, billable)
            row['fuel_liters'] = liters
            row['fuel_cost'] = cost

        device = getattr(master, 'traccar_device', None)
        return Response({
            'master_id': master.id,
            'master_name': master.user.get_full_name() or master.user.username,
            'period': period,
            'date': str(day),
            'from': str(start),
            'vehicle_name': master.vehicle_name,
            'has_vehicle': has_vehicle,
            'fuel_type': master.get_fuel_type_display(),
            'fuel_consumption': float(master.fuel_consumption or 0),
            'fuel_price': float(master.fuel_price or 0),
            'mileage_all_time': all_time,
            'total_distance_km': round(sum(float(r['distance_km'] or 0) for r in rows), 2),
            'total_work_distance_km': round(sum(float(r['work_distance_km'] or 0) for r in rows), 2),
            'total_billable_km': round(sum(float(r['billable_km'] or 0) for r in rows), 2),
            'total_app_distance_km': round(sum(float(r['app_distance_km'] or 0) for r in rows), 2),
            'total_fuel_liters': round(sum(float(r['fuel_liters'] or 0) for r in rows), 2),
            'total_fuel_cost': round(sum(float(r['fuel_cost'] or 0) for r in rows), 2),
            'days': rows,
            'points': track_for_day(master, day),
            'traccar_device': {
                'internal_device_id': device.internal_device_id,
                'is_online': device.is_online,
                'last_latitude': device.last_latitude,
                'last_longitude': device.last_longitude,
                'last_update': device.last_update.isoformat() if device.last_update else None,
            } if device else None,
        })

    @action(detail=True, methods=['get'])
    def shifts(self, request, pk=None):
        """История смен мастера: когда открыл / закрыл, одометр, итоги."""
        master = self.get_object()
        qs = WorkShift.objects.filter(user=master.user).order_by('-started_at')[:90]

        def _row(s):
            ended = s.ended_at
            return {
                'id': s.id,
                'started_at': s.started_at.isoformat(),
                'started_at_display': timezone.localtime(s.started_at).strftime('%d.%m.%Y %H:%M'),
                'ended_at': ended.isoformat() if ended else None,
                'ended_at_display': timezone.localtime(ended).strftime('%d.%m.%Y %H:%M') if ended else '',
                'is_active': s.is_active,
                'hours_worked': round(float(s.hours_worked or 0), 1),
                'orders_total': s.orders_total,
                'orders_completed': s.orders_completed,
                'orders_postponed': s.orders_postponed,
                'orders_not_done': s.orders_not_done,
                'odometer_start': s.odometer_start,
                'odometer_end': s.odometer_end,
                'odometer_km': round(float(s.odometer_km or 0), 1),
                'gps_km': round(float(s.gps_km or 0), 1),
                'odometer_diff_km': (
                    round(float(s.odometer_km or 0) - float(s.gps_km or 0), 1)
                    if s.odometer_end is not None else None
                ),
                'auto_closed': bool(s.auto_closed),
                'auto_closed_at': s.auto_closed_at.isoformat() if s.auto_closed_at else None,
                'odometer_missing': bool(
                    s.odometer_start is not None and s.odometer_end is None
                ),
                'total_cost': float(s.total_cost or 0),
            }

        items = [_row(s) for s in qs]
        active = next((i for i in items if i['is_active']), None)
        return Response({
            'master_id': master.id,
            'master_name': str(master),
            'active_shift': active,
            'items': items,
        })

    # ══════════════════ Журнал заправок мастера ══════════════════
    @staticmethod
    def _can_edit_fuel(user, master):
        """Кто может вносить заправки: мастер (себе), диспетчер/руководство, бухгалтер."""
        from .permissions import user_has
        if getattr(user, 'is_superuser', False):
            return True
        if user_has(user, 'masters_view') or user_has(user, 'masters_manage'):
            return True
        if user_has(user, 'payments_view') or user_has(user, 'finance_export'):
            return True
        if master.user_id == getattr(user, 'id', None):
            return True
        return False

    @action(detail=True, methods=['get', 'post'], url_path='fuel_records')
    def fuel_records(self, request, pk=None):
        """Журнал заправок мастера: список и добавление заправки."""
        from django.utils.dateparse import parse_date
        master = self.get_object()

        if request.method == 'GET':
            qs = MasterFuelRecord.objects.filter(master=master).select_related('created_by')
            d_from = parse_date(request.query_params.get('date_from') or '')
            d_to = parse_date(request.query_params.get('date_to') or '')
            if d_from:
                qs = qs.filter(filled_at__gte=d_from)
            if d_to:
                qs = qs.filter(filled_at__lte=d_to)
            rows = list(qs.order_by('-filled_at', '-id')[:300])
            liters = round(sum(float(r.liters or 0) for r in rows), 2)
            cost = round(sum(float(r.total_cost or 0) for r in rows), 2)
            return Response({
                'master_id': master.id,
                'master_name': str(master),
                'count': len(rows),
                'total_liters': liters,
                'total_cost': cost,
                'items': MasterFuelRecordSerializer(rows, many=True).data,
                # Норма и цена по умолчанию из карточки мастера (для формы в приложении)
                'defaults': {
                    'fuel_type': master.fuel_type,
                    'fuel_type_display': master.get_fuel_type_display(),
                    'fuel_price': float(master.fuel_price or 0),
                    'fuel_consumption': float(master.fuel_consumption or 0),
                    'vehicle_name': master.vehicle_name,
                    'today': timezone.localdate().isoformat(),
                },
            })

        if not self._can_edit_fuel(request.user, master):
            return Response({'error': 'Недостаточно прав для внесения заправки'}, status=403)

        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        if not data.get('filled_at'):
            data['filled_at'] = timezone.localdate().isoformat()
        if not data.get('fuel_type'):
            data['fuel_type'] = master.fuel_type or 'ai95'
        # Цена по умолчанию — из карточки мастера
        if not data.get('price_per_liter') and master.fuel_price:
            data['price_per_liter'] = float(master.fuel_price)
        serializer = MasterFuelRecordSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        record = serializer.save(master=master, created_by=request.user,
                                 source=(request.data.get('source') or 'web'))
        return Response(MasterFuelRecordSerializer(record).data, status=201)

    @action(detail=True, methods=['patch', 'put', 'delete'],
            url_path='fuel_records/(?P<record_id>[^/.]+)')
    def fuel_record_detail(self, request, pk=None, record_id=None):
        """Изменение/удаление заправки мастера."""
        master = self.get_object()
        record = get_object_or_404(MasterFuelRecord, id=record_id, master=master)
        if not self._can_edit_fuel(request.user, master):
            return Response({'error': 'Недостаточно прав'}, status=403)
        if request.method == 'DELETE':
            record.delete()
            return Response({'ok': True})
        serializer = MasterFuelRecordSerializer(record, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    # ══════════════════ Печать отчёта по пробегу и топливу ══════════════════
    @staticmethod
    def _report_period(request):
        """Период печати: day | week | month (календарный месяц) + опорная дата."""
        from django.utils.dateparse import parse_date
        import calendar as _calendar

        period = (request.query_params.get('period') or 'week').strip()
        anchor = parse_date(request.query_params.get('date') or '') or timezone.localdate()
        if period == 'day':
            return anchor, anchor, 'За день'
        if period == 'month':
            first = anchor.replace(day=1)
            last_day = _calendar.monthrange(anchor.year, anchor.month)[1]
            last = anchor.replace(day=last_day)
            today = timezone.localdate()
            if last > today:
                last = today
            label = f'Месяц ({anchor.strftime("%m.%Y")})'
            return first, last, label
        return anchor - timedelta(days=6), anchor, 'Неделя (7 дней)'

    @action(detail=True, methods=['get'], url_path='mileage/print')
    def mileage_print(self, request, pk=None):
        """Печатная форма: пробег, топливо, одометр, GPS-маяки, заправки."""
        from html import escape
        from django.http import HttpResponse
        from .models import MasterDailyMileage
        from .shift_service import working_km as _working_km, master_schedule, fuel_norm as _fuel_norm

        master = self.get_object()
        d_from, d_to, period_label = self._report_period(request)

        cons = float(master.fuel_consumption or 0)
        price = float(master.fuel_price or 0)
        has_vehicle = bool(getattr(master, 'has_vehicle', True))
        wk = _working_km(master, d_from, d_to, per_day=True)
        per_day_work = wk.get('per_day') or {}
        all_time = wk['all_time']
        work_km = wk['work_km']
        all_km = wk['all_km']
        billable_km = wk['billable_km']

        # ── Пробег по дням (GPS-маяк / приложение) ──
        days = {}
        for r in MasterDailyMileage.objects.filter(
            master=master, date__gte=d_from, date__lte=d_to
        ).order_by('date'):
            days[r.date] = {
                'date': r.date,
                'traccar_km': round(float(r.distance_km or 0), 2),
                'app_km': round(float(r.app_distance_km or 0), 2),
                'work_km': round(float(per_day_work.get(r.date.isoformat(), 0)), 2),
                'points': r.points_count or 0,
                'odo_start': None,
                'odo_end': None,
                'odo_km': 0.0,
                'shift_gps_km': 0.0,
                'auto_closed': False,
                'fuel_liters': 0.0,
                'fuel_cost': 0.0,
                'filled_liters': 0.0,
            }

        # ── Смены: одометр мастера и GPS за смену ──
        shifts = WorkShift.objects.filter(
            user=master.user, started_at__date__range=(d_from, d_to)
        ).order_by('started_at')
        odo_total = 0.0
        shift_gps_total = 0.0
        odo_start_first = None
        odo_end_last = None
        odo_shifts = 0
        for s in shifts:
            d = timezone.localtime(s.started_at).date()
            row = days.setdefault(d, {
                'date': d, 'traccar_km': 0.0, 'app_km': 0.0, 'work_km': 0.0, 'points': 0,
                'odo_start': None, 'odo_end': None, 'odo_km': 0.0, 'shift_gps_km': 0.0,
                'auto_closed': False, 'fuel_liters': 0.0, 'fuel_cost': 0.0,
                'filled_liters': 0.0,
            })
            if s.odometer_start is not None:
                row['odo_start'] = s.odometer_start if row['odo_start'] is None else row['odo_start']
                if odo_start_first is None:
                    odo_start_first = s.odometer_start
            if s.odometer_end is not None:
                row['odo_end'] = s.odometer_end
                odo_end_last = s.odometer_end
                odo_shifts += 1
            row['odo_km'] = round(float(row['odo_km']) + float(s.odometer_km or 0), 1)
            row['shift_gps_km'] = round(float(row['shift_gps_km']) + float(s.gps_km or 0), 1)
            row['auto_closed'] = row['auto_closed'] or bool(s.auto_closed)
            if s.odometer_end is not None:
                odo_total += float(s.odometer_km or 0)
                shift_gps_total += float(s.gps_km or 0)

        odo_total = round(odo_total, 1)
        shift_gps_total = round(shift_gps_total, 1)
        odo_diff = round(odo_total - shift_gps_total, 1)
        odo_diff_percent = round(odo_diff / shift_gps_total * 100, 1) if shift_gps_total else None

        # ── Расход топлива по норме ──
        fuel_liters, fuel_cost = _fuel_norm(master, billable_km)
        for row in days.values():
            bill = float(row['traccar_km']) if all_time else float(row['work_km'])
            liters, cost = _fuel_norm(master, bill)
            row['fuel_liters'] = liters
            row['fuel_cost'] = cost

        # ── Заправки из журнала ──
        fuel_records = list(MasterFuelRecord.objects.filter(
            master=master, filled_at__gte=d_from, filled_at__lte=d_to
        ).order_by('filled_at', 'id'))
        filled_liters = round(sum(float(r.liters or 0) for r in fuel_records), 2)
        filled_cost = round(sum(float(r.total_cost or 0) for r in fuel_records), 2)
        for r in fuel_records:
            row = days.setdefault(r.filled_at, {
                'date': r.filled_at, 'traccar_km': 0.0, 'app_km': 0.0, 'work_km': 0.0,
                'points': 0, 'odo_start': None, 'odo_end': None, 'odo_km': 0.0,
                'shift_gps_km': 0.0, 'auto_closed': False, 'fuel_liters': 0.0,
                'fuel_cost': 0.0, 'filled_liters': 0.0,
            })
            row['filled_liters'] = round(float(row['filled_liters']) + float(r.liters or 0), 2)

        # ── Заявки за период (кратко) ──
        from . import sla as sla_module
        closed = Order.objects.filter(master=master, status__in=sla_module.DONE_STATUSES).filter(
            Q(completed_at__date__range=(d_from, d_to)) |
            Q(confirmed_at__date__range=(d_from, d_to))
        )
        closed_count = on_time = late = 0
        for o in closed:
            finished = o.confirmed_at or o.completed_at
            if not finished or not (d_from <= timezone.localtime(finished).date() <= d_to):
                continue
            closed_count += 1
            if o.sla_due_at:
                if finished <= o.sla_due_at:
                    on_time += 1
                else:
                    late += 1
        on_time_percent = round(on_time / (on_time + late) * 100, 1) if (on_time + late) else None

        # ── Печать ──
        def _n(v, digits=1):
            try:
                return f'{float(v or 0):,.{digits}f}'.replace(',', ' ')
            except (TypeError, ValueError):
                return '0'

        day_rows_html = ''
        for d in sorted(days.keys()):
            r = days[d]
            odo_cell = '—'
            if r['odo_start'] is not None or r['odo_end'] is not None:
                odo_cell = (
                    f"{_n(r['odo_start'], 0)} → {_n(r['odo_end'], 0)}"
                    if r['odo_end'] is not None
                    else f"{_n(r['odo_start'], 0)} → —"
                )
            day_rows_html += (
                '<tr>'
                f"<td>{d.strftime('%d.%m.%Y')}</td>"
                f"<td class=\"num\">{_n(r['work_km'])}</td>"
                f"<td class=\"num\">{_n(r['traccar_km'])}</td>"
                f"<td class=\"num\">{_n(r['odo_km'])}</td>"
                f"<td class=\"num\">{_n(r['shift_gps_km'])}</td>"
                f"<td>{odo_cell}</td>"
                f"<td class=\"num\">{_n(r['fuel_liters'], 2)}</td>"
                f"<td class=\"num\">{_n(r['fuel_cost'], 0)}</td>"
                f"<td class=\"num\">{_n(r['filled_liters'], 2) if r['filled_liters'] else '—'}</td>"
                '</tr>'
            )
        if not day_rows_html:
            day_rows_html = '<tr><td colspan="9" style="text-align:center;padding:14px;">Данных за период нет</td></tr>'

        fuel_rows_html = ''
        for r in fuel_records:
            fuel_rows_html += (
                '<tr>'
                f"<td>{r.filled_at.strftime('%d.%m.%Y')}</td>"
                f"<td>{escape(r.station or '—')}</td>"
                f"<td>{escape(r.get_fuel_type_display())}</td>"
                f"<td class=\"num\">{_n(r.liters, 2)}</td>"
                f"<td class=\"num\">{_n(r.price_per_liter, 2)}</td>"
                f"<td class=\"num\">{_n(r.total_cost, 0)}</td>"
                f"<td class=\"num\">{_n(r.odometer, 0) if r.odometer else '—'}</td>"
                f"<td>{escape(r.notes or '')}</td>"
                '</tr>'
            )
        fuel_block = ''
        if fuel_rows_html:
            fuel_block = f'''
  <h2>Заправки по журналу</h2>
  <table>
    <thead><tr>
      <th style="width:80px;">Дата</th><th>АЗС</th><th style="width:110px;">Топливо</th>
      <th style="width:70px;">Литры</th><th style="width:80px;">Цена, ₽/л</th>
      <th style="width:90px;">Сумма, ₽</th><th style="width:100px;">Одометр</th><th>Примечание</th>
    </tr></thead>
    <tbody>{fuel_rows_html}</tbody>
  </table>
  <div class="totals">Заправлено по журналу: <b>{_n(filled_liters, 2)} л</b> на сумму <b>{_n(filled_cost, 0)} ₽</b></div>
'''
        else:
            fuel_block = ('<h2>Заправки по журналу</h2>'
                          '<div class="muted">Записей о заправках за период нет '
                          '(вносятся в карточке мастера, раздел «Заправки»).</div>')

        try:
            sched_text = master_schedule(master).get('text') or '—'
        except Exception:
            sched_text = '—'

        master_name = escape(master.user.get_full_name() or master.user.username)
        if has_vehicle:
            fuel_mode = ('весь пробег (от дома до дома)' if all_time
                         else 'только в рабочее время')
            vehicle_html = (
                f'<b>Автомобиль:</b> {escape(master.vehicle_name or "—")} · '
                f'<b>Топливо:</b> {escape(master.get_fuel_type_display())}, '
                f'норма {_n(cons, 2)} л/100 км · цена {_n(price, 2)} ₽/л · '
                f'учёт: {fuel_mode}'
            )
        else:
            vehicle_html = ('<b>Автомобиля нет</b> — топливо не оплачивается '
                            '(расход по норме = 0), одометр в смене не требуется')
        odo_range = '—'
        if odo_start_first is not None and odo_end_last is not None:
            odo_range = f'{_n(odo_start_first, 0)} → {_n(odo_end_last, 0)} км'
        odo_diff_percent_text = f' ({_n(odo_diff_percent)}%)' if odo_diff_percent is not None else ''
        on_time_percent_text = f' ({_n(on_time_percent)}%)' if on_time_percent is not None else ''

        html = f'''<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>Пробег и топливо — {master_name}</title>
<style>
  @page {{ size: A4 landscape; margin: 10mm; }}
  body {{ font-family: 'Times New Roman', Times, serif; font-size: 13px; color: #000; }}
  h1 {{ font-size: 18px; margin: 0 0 4px; }}
  h2 {{ font-size: 15px; margin: 16px 0 6px; }}
  .sub {{ font-size: 13px; margin-bottom: 10px; color: #333; }}
  .info {{ margin-bottom: 10px; font-size: 13px; line-height: 1.5; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th, td {{ border: 1px solid #000; padding: 4px 6px; }}
  th {{ background: #f0f0f0; font-size: 12px; }}
  .num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
  .totals {{ margin-top: 10px; font-size: 13px; }}
  .muted {{ font-size: 12px; color: #555; }}
  .signs {{ margin-top: 26px; display: flex; justify-content: space-between; font-size: 13px; }}
  .signs .sig {{ width: 45%; }}
  .line {{ border-bottom: 1px solid #000; display: inline-block; min-width: 180px; }}
  @media print {{ .no-print {{ display: none; }} }}
  .print-btn {{ margin-top: 16px; }}
</style>
</head>
<body>
  <h1>Отчёт по пробегу, топливу и одометру мастера</h1>
  <div class="sub">Период: {d_from.strftime('%d.%m.%Y')} — {d_to.strftime('%d.%m.%Y')} ({period_label}) · сформировано {timezone.localtime().strftime('%d.%m.%Y %H:%M')}</div>
  <div class="info">
    <b>Мастер:</b> {master_name} · <b>Район:</b> {escape(master.region.name if master.region else '—')} · <b>Телефон:</b> {escape(master.phone or '—')}<br/>
    {vehicle_html}<br/>
    <b>График работы:</b> {escape(sched_text)}
  </div>

  <table>
    <thead><tr>
      <th>Показатель</th><th style="width:170px;">Значение</th><th>Показатель</th><th style="width:170px;">Значение</th>
    </tr></thead>
    <tbody>
      <tr>
        <td>Пробег в рабочее время</td><td class="num"><b>{_n(work_km)} км</b></td>
        <td>Пробег по GPS-маяку (за всё время)</td><td class="num"><b>{_n(all_km)} км</b></td>
      </tr>
      <tr>
        <td>Пробег к учёту для топлива</td><td class="num"><b>{_n(billable_km)} км</b></td>
        <td>Расход по норме ({_n(cons, 2)} л/100 км)</td><td class="num"><b>{_n(fuel_liters, 2)} л</b></td>
      </tr>
      <tr>
        <td>Стоимость топлива по норме</td><td class="num"><b>{_n(fuel_cost, 0)} ₽</b></td>
        <td>Заправлено по журналу</td><td class="num"><b>{_n(filled_liters, 2)} л / {_n(filled_cost, 0)} ₽</b></td>
      </tr>
      <tr>
        <td>Одометр автомобиля (по сменам)</td><td class="num"><b>{_n(odo_total)} км</b></td>
        <td>Пробег по GPS за смены</td><td class="num"><b>{_n(shift_gps_total)} км</b></td>
      </tr>
      <tr>
        <td>Расхождение одометр / GPS</td>
        <td class="num"><b>{_n(odo_diff)} км{odo_diff_percent_text}</b></td>
        <td>Показания одометра на начало / конец периода</td><td class="num"><b>{odo_range}</b></td>
      </tr>
      <tr>
        <td>Закрыто заявок за период</td><td class="num"><b>{closed_count}</b></td>
        <td>В срок / с опозданием</td>
        <td class="num"><b>{on_time} / {late}{on_time_percent_text}</b></td>
      </tr>
    </tbody>
  </table>

  <h2>Пробег и топливо по дням</h2>
  <table>
    <thead><tr>
      <th style="width:85px;">Дата</th>
      <th>В раб. время, км</th>
      <th>GPS-маяк, км</th>
      <th>Одометр, км</th>
      <th>GPS за смены, км</th>
      <th style="width:150px;">Одометр: начало → конец</th>
      <th>Топливо норма, л</th>
      <th>Стоимость норма, ₽</th>
      <th>Заправлено, л</th>
    </tr></thead>
    <tbody>{day_rows_html}</tbody>
  </table>
  <div class="totals">
    <b>Итого:</b> в рабочее время {_n(work_km)} км · по GPS-маяку {_n(all_km)} км ·
    одометр {_n(odo_total)} км · GPS за смены {_n(shift_gps_total)} км ·
    топливо по норме {_n(fuel_liters, 2)} л / {_n(fuel_cost, 0)} ₽
  </div>
  {fuel_block}
  <div class="muted" style="margin-top:10px;">
    Пробег «в рабочее время» считается по графику мастера, «GPS-маяк» — по данным трекера,
    «одометр» — по показаниям, которые мастер вводит при открытии и закрытии смены.
  </div>

  <div class="signs">
    <div class="sig">Мастер: <span class="line"></span> / {master_name} /</div>
    <div class="sig">Проверил (бухгалтер / руководитель): <span class="line"></span></div>
  </div>

  <div class="no-print print-btn">
    <button onclick="window.print()" style="padding:10px 20px;font-size:14px;cursor:pointer;">🖨 Печать отчёта</button>
  </div>
</body>
</html>'''
        return HttpResponse(html, content_type='text/html; charset=utf-8')

    @action(detail=True, methods=['post'])
    def report_location(self, request, pk=None):
        """Приложение мастера отбивает точку — сохраняем в трек как source='app'"""
        from .models import MasterTrackPoint
        from .traccar_service import recalc_daily_mileage

        master = self.get_object()
        try:
            lat = float(request.data.get('lat'))
            lon = float(request.data.get('lon'))
        except (TypeError, ValueError):
            return Response({'error': 'Нужны lat и lon'}, status=400)

        now = timezone.now().replace(microsecond=0)
        MasterTrackPoint.objects.get_or_create(
            master=master, source='app', recorded_at=now,
            defaults={'latitude': lat, 'longitude': lon,
                      'accuracy': request.data.get('accuracy')},
        )
        daily = recalc_daily_mileage(master, timezone.localdate())
        return Response({
            'ok': True,
            'distance_km': daily.distance_km,
            'app_distance_km': daily.app_distance_km,
            'fuel_liters': daily.fuel_liters,
        })

    @action(detail=True, methods=['get'])
    def zip_items(self, request, pk=None):
        """Список материалов в ЗИПе мастера (получено но не использовано)"""
        from django.db.models import F
        master = self.get_object()
        items = IssueOrderItem.objects.filter(
            issue_order__master=master,
            quantity_used__lt=F('quantity_issued'),
        ).exclude(issue_order__status='returned').select_related('inventory_item', 'issue_order__order')
        return Response([{
            'id': item.id,
            'inventory_item_id': item.inventory_item_id,
            'item_name': item.inventory_item.name,
            'item_barcode': item.inventory_item.barcode,
            'quantity_received': item.quantity_issued,
            'quantity_used': item.quantity_used,
            'quantity_remaining': item.remaining,
            'source': item.source,
            'source_display': item.get_source_display(),
            'issued_serials': item.issued_serials or [],
            'returned_serials': item.returned_serials or [],
            'order_id': item.issue_order.order_id,
            'order_number': item.issue_order.order.number if item.issue_order.order else 'Без заявки',
            'issued_at': item.issue_order.issued_at.isoformat(),
        } for item in items])

    @action(detail=True, methods=['get'])
    def inventory(self, request, pk=None):
        """Материалы, которые числятся за мастером (выдано, использовано, остаток)"""
        from django.db.models import F
        master = self.get_object()
        items = IssueOrderItem.objects.filter(
            issue_order__master=master,
        ).exclude(issue_order__status='returned').select_related('inventory_item', 'issue_order__order')

        # Группируем по номенклатуре, суммируем выданное/использованное/возвращённое
        aggregated = {}
        for item in items:
            key = item.inventory_item_id
            if key not in aggregated:
                aggregated[key] = {
                    'inventory_item_id': item.inventory_item_id,
                    'item_name': item.inventory_item.name,
                    'item_barcode': item.inventory_item.barcode,
                    'item_type': item.inventory_item.get_item_type_display(),
                    'unit': item.inventory_item.unit,
                    'quantity_issued': 0,
                    'quantity_used': 0,
                    'quantity_returned': 0,
                    'source_display': item.get_source_display(),
                }
            aggregated[key]['quantity_issued'] += item.quantity_issued
            aggregated[key]['quantity_used'] += item.quantity_used
            aggregated[key]['quantity_returned'] += item.quantity_returned

        result = []
        for key, data in aggregated.items():
            data['remaining'] = max(0, data['quantity_issued'] - data['quantity_used'] - data['quantity_returned'])
            data['order_number'] = '—'
            result.append(data)

        # Долги по возврату старого оборудования
        from .models import MasterInventoryDebt
        debts_qs = MasterInventoryDebt.objects.filter(master=master, is_returned=False).select_related('order', 'submitted_by', 'accepted_by')
        debts = []
        for d in debts_qs:
            debts.append({
                'id': d.id,
                'type': 'debt',
                'description': d.description,
                'serial_number': d.serial_number,
                'quantity': d.quantity,
                'is_returned': d.is_returned,
                'submitted_at': d.submitted_at.isoformat() if d.submitted_at else None,
                'order_number': d.order.number if d.order else '',
            })

        return Response({'items': result, 'debts': debts})

    @action(detail=True, methods=['post'])
    def return_zip(self, request, pk=None):
        """Мастер возвращает материал из ЗИП обратно на склад"""
        master = self.get_object()
        inv_item_id = request.data.get('inventory_item_id')
        qty = int(request.data.get('quantity', 1))

        if not inv_item_id:
            return Response({'error': 'Укажите inventory_item_id'}, status=400)

        try:
            inv_item = InventoryItem.objects.get(id=inv_item_id)
        except InventoryItem.DoesNotExist:
            return Response({'error': 'Материал не найден'}, status=404)

        # Находим IssueOrderItem, где у мастера есть этот материал
        from django.db.models import F
        issue_item = IssueOrderItem.objects.filter(
            issue_order__master=master,
            inventory_item=inv_item,
            quantity_used__lt=F('quantity_issued'),
        ).order_by('issue_order__issued_at').first()

        if not issue_item:
            return Response({'error': 'У вас нет этого материала в ЗИП или он уже полностью использован'}, status=404)

        # Увеличиваем used, чтобы освободить остаток
        issue_item.quantity_used = min(
            issue_item.quantity_issued,
            issue_item.quantity_used + qty
        )
        issue_item.save(update_fields=['quantity_used'])

        # Создаём движение возврата (остаток и статус обновит InventoryMovement.save)
        InventoryMovement.objects.create(
            item=inv_item, movement_type='return_from_master', quantity=qty,
            master=master, performed_by=request.user,
            notes=f'Возврат из ЗИП: {request.data.get("notes", "")}'
        )
        inv_item.refresh_from_db()

        return Response({'ok': True, 'message': f'Возвращено {qty} шт. {inv_item.name}'})

    @action(detail=True, methods=['post'])
    def submit_debt(self, request, pk=None):
        """Мастер сдаёт старое оборудование (долг) — серийник вписывается при сдаче"""
        master = self.get_object()
        debt_id = request.data.get('debt_id')
        debt = None
        if debt_id:
            debt = MasterInventoryDebt.objects.filter(id=debt_id, master=master, is_returned=False).first()
        if not debt:
            return Response({'error': 'Долг не найден'}, status=404)
        debt.submitted_at = timezone.now()
        debt.submitted_by = request.user
        debt.condition = request.data.get('condition', 'broken')
        if request.data.get('serial_number'):
            debt.serial_number = request.data.get('serial_number')
        debt.notes = request.data.get('notes', debt.notes or '')
        debt.save()

        # Уведомление кладовщикам
        dispatchers = User.objects.filter(profile__role__in=['admin', 'dispatcher'])
        for u in dispatchers:
            send_push_notification(u.id, '🔔 Мастер сдал старое оборудование',
                                   f'{debt.master.user.get_full_name()}: {debt.description}'
                                   + (f' (S/N: {debt.serial_number})' if debt.serial_number else '') + ' — ожидает приёмки',
                                   data={'type': 'debt_submitted', 'debt_id': debt.id})

        return Response({'ok': True, 'debt_id': debt.id, 'status': 'submitted'})

    @action(detail=True, methods=['get'])
    def zip_orders(self, request, pk=None):
        """Накладные (расходные ордера) мастера с материалами"""
        master = self.get_object()
        orders = IssueOrder.objects.filter(master=master).select_related('order').prefetch_related('items__inventory_item')
        return Response([{
            'id': io.id,
            'order_id': io.order_id,
            'order_number': io.order.number if io.order else 'Без заявки',
            'status': io.status,
            'status_display': io.get_status_display(),
            'issued_at': io.issued_at.isoformat(),
            'received_at': io.received_at.isoformat() if io.received_at else None,
            'confirmed_by_name': (io.confirmed_by.get_full_name() or io.confirmed_by.username) if io.confirmed_by else '',
            'issued_by_name': (io.issued_by.get_full_name() or io.issued_by.username) if io.issued_by else '',
            'items': [{
                'id': item.id,
                'inventory_item_id': item.inventory_item_id,
                'item_name': item.inventory_item.name,
                'item_barcode': item.inventory_item.barcode,
                'source': item.source,
                'source_display': item.get_source_display(),
                'quantity_issued': item.quantity_issued,
                'quantity_confirmed': item.quantity_confirmed,
                'quantity_used': item.quantity_used,
                'quantity_returned': item.quantity_returned,
                'remaining': item.remaining,
                'return_type': item.return_type,
                'issued_serials': item.issued_serials or [],
                'returned_serials': item.returned_serials or [],
                'need_return_old': item.need_return_old,
                'old_item_description': item.old_item_description,
                'old_item_returned': item.old_item_returned,
            } for item in io.items.all()]
        } for io in orders])

    def get_queryset(self):
        queryset = Master.objects.all()
        user = self.request.user

        if not user.is_authenticated:
            return Master.objects.none()

        # Исполнители (мастер/монтажник) видят только себя, остальные — всех
        from .permissions import is_executor
        if is_executor(user):
            try:
                master = user.master_profile
                return queryset.filter(id=master.id)
            except Master.DoesNotExist:
                return Master.objects.none()
        return queryset

    def create(self, request, *args, **kwargs):
        from django.contrib.auth.models import User
        import random

        full_name = request.data.get('full_name', '')
        name_parts = full_name.strip().split(' ', 1) if full_name else ['', '']
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ''

        # Берём пароль из запроса или генерируем
        password = request.data.get('password', '').strip()
        if not password:
            password = f"master{random.randint(100, 999)}"

        # Генерируем username из ФИО или случайный
        username = request.data.get('username', '').strip()
        if not username:
            base = (first_name[:1] + last_name).lower() if last_name else first_name.lower()
            username = base
            # Уникализируем, если такой username уже есть
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f"{base}{counter}"
                counter += 1

        user = User.objects.create_user(
            username=username,
            password=password,
            first_name=first_name,
            last_name=last_name
        )

        # Создаём UserProfile для роли
        UserProfile.objects.get_or_create(
            user=user,
            defaults={'role': 'master', 'phone': request.data.get('phone', '')}
        )

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        master = serializer.save(user=user)

        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=False, methods=['get'])
    def locations(self, request):
        """Координаты всех мастеров (телефон + Traccar-маяк)"""
        masters = Master.objects.select_related('traccar_device', 'user').all()
        user = request.user
        # Координаты всех мастеров нужны диспетчерам, а исполнитель — только себя
        from .permissions import is_executor
        if is_executor(user):
            try:
                masters = masters.filter(id=user.master_profile.id)
            except Master.DoesNotExist:
                masters = Master.objects.none()

        result = []
        for master in masters:
            lat = lon = speed = None
            is_online = False
            last_update = None
            loc_source = None

            try:
                device = master.traccar_device
                if device and device.last_latitude is not None:
                    lat, lon, speed = device.last_latitude, device.last_longitude, device.last_speed
                    is_online = device.is_online
                    last_update = device.last_update.isoformat() if device.last_update else None
                    loc_source = 'traccar'
            except Exception:
                pass

            if loc_source is None:
                last_hist = OrderHistory.objects.filter(
                    order__master=master, master_lat__isnull=False, master_lon__isnull=False
                ).order_by('-changed_at').first()
                if last_hist:
                    lat, lon = last_hist.master_lat, last_hist.master_lon
                    last_update = last_hist.changed_at.isoformat() if last_hist.changed_at else None
                    loc_source = 'phone'
                    is_online = (timezone.now() - last_hist.changed_at).total_seconds() < 3600

            if lat is not None and lon is not None:
                result.append({
                    'master_id': master.id, 'master_name': str(master),
                    'lat': lat, 'lon': lon, 'speed': speed,
                    'is_online': is_online, 'last_update': last_update, 'source': loc_source,
                })

        return Response(result)

    @action(detail=True, methods=['get'])
    def stats(self, request, pk=None):
        """Статистика мастера за период: заявки и деньги.

        Период: ?month=YYYY-MM или ?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD.
        • «Выполнено» считается по дате закрытия (подтверждения), а не создания.
          Закрытые статусы: completed и confirmed (как в отчётах и SLA).
        • «Просрочено» — активные заявки мастера, у которых истёк срок SLA.
        • Деньги: стоимость закрытых заявок, фактически принятые оплаты по способам,
          наличные на руках (к сдаче) и сданные в кассу за период.
        """
        from datetime import date, datetime as _dt, timedelta
        from . import sla as sla_module

        master = self.get_object()
        today = timezone.localdate()
        date_from = (request.query_params.get('date_from') or '').strip()
        date_to = (request.query_params.get('date_to') or '').strip()
        month = (request.query_params.get('month') or '').strip()

        if not date_from and not date_to:
            if not month:
                month = today.strftime('%Y-%m')
            try:
                y, m = map(int, month.split('-'))
                d_from = date(y, m, 1)
            except (ValueError, TypeError):
                d_from = today.replace(day=1)
            if d_from.month == 12:
                nxt = date(d_from.year + 1, 1, 1)
            else:
                nxt = date(d_from.year, d_from.month + 1, 1)
            d_to = nxt - timedelta(days=1)
        else:
            try:
                d_from = _dt.strptime(date_from, '%Y-%m-%d').date() if date_from else today.replace(day=1)
                d_to = _dt.strptime(date_to, '%Y-%m-%d').date() if date_to else today
            except ValueError:
                d_from, d_to = today.replace(day=1), today
            month = d_from.strftime('%Y-%m')
        if d_to < d_from:
            d_from, d_to = d_to, d_from

        now = timezone.now()
        cfg = sla_module.get_config()
        done_statuses = sla_module.DONE_STATUSES

        # ── Заявки, созданные за период ─────────────────────────────
        created_qs = Order.objects.filter(master=master, created_at__date__range=(d_from, d_to))
        total_orders = created_qs.count()

        by_type = {}
        for row in created_qs.values('order_type'):
            key = row['order_type'] or 'other'
            by_type[key] = by_type.get(key, 0) + 1
        for t in ('repair', 'connection', 'sale', 'maintenance', 'installation',
                  'contract_install', 'contract_service', 'inspection'):
            by_type.setdefault(t, 0)

        # ── Закрытые за период (по дате закрытия/подтверждения) ─────
        closed_candidates = Order.objects.filter(
            master=master, status__in=done_statuses,
        ).filter(
            Q(completed_at__date__range=(d_from, d_to)) |
            Q(confirmed_at__date__range=(d_from, d_to))
        ).select_related('master')

        closed = []
        for o in closed_candidates:
            finished = o.confirmed_at or o.completed_at
            if finished and d_from <= timezone.localtime(finished).date() <= d_to:
                closed.append(o)

        on_time = late = 0
        completion_hours = []
        accept_hours = []
        total_cost = 0.0
        for o in closed:
            finished = o.confirmed_at or o.completed_at
            if o.cost:
                total_cost += float(o.cost)
            if o.sla_due_at and finished:
                if finished <= o.sla_due_at:
                    on_time += 1
                else:
                    late += 1
            if o.created_at and finished:
                completion_hours.append(
                    sla_module.working_hours_between(o.created_at, finished, cfg)
                )
            if o.created_at and o.accepted_at:
                accept_hours.append(
                    sla_module.working_hours_between(o.created_at, o.accepted_at, cfg)
                )

        avg_hours = round(sum(completion_hours) / len(completion_hours), 1) if completion_hours else 0
        avg_accept_hours = round(sum(accept_hours) / len(accept_hours), 1) if accept_hours else None

        # ── В работе сейчас и просроченные ──────────────────────────
        active_qs = Order.objects.filter(master=master, status__in=sla_module.ACTIVE_STATUSES)
        in_work = active_qs.count()
        overdue_now = 0
        for o in active_qs:
            if sla_module.sla_state(o, now, cfg) == 'overdue':
                overdue_now += 1

        # ── Деньги: оплаты за период ────────────────────────────────
        payments_qs = Payment.objects.filter(is_received=True).filter(
            Q(order__master=master) | Q(collected_by_master=master)
        ).filter(paid_at__date__range=(d_from, d_to))
        paid_total = 0.0
        payments_by_method = {}
        for p in payments_qs.values('payment_method', 'amount'):
            amt = float(p['amount'] or 0)
            paid_total += amt
            method = p['payment_method'] or 'other'
            payments_by_method[method] = round(payments_by_method.get(method, 0) + amt, 2)

        # ── Наличные у мастера ──────────────────────────────────────
        pending_debts = MasterCashDebt.objects.filter(master=master, is_paid_to_office=False)
        cash_pending = 0.0
        cash_pending_count = 0
        for d in pending_debts:
            cash_pending += float(d.amount or 0)
            cash_pending_count += 1

        submitted_debts = MasterCashDebt.objects.filter(
            master=master, is_paid_to_office=True,
            paid_to_office_at__date__range=(d_from, d_to),
        )
        cash_submitted = 0.0
        cash_submitted_count = 0
        for d in submitted_debts:
            cash_submitted += float(d.amount or 0)
            cash_submitted_count += 1

        # ── Помощником в чужих заявках ──────────────────────────────
        as_helper = Order.objects.filter(
            helpers=master.user, created_at__date__range=(d_from, d_to)
        ).count()

        # ── Пробег и топливо за период ───────────────────────────────
        from .models import MasterDailyMileage
        mileage_agg = MasterDailyMileage.objects.filter(
            master=master, date__gte=d_from, date__lte=d_to,
        ).aggregate(
            km=Sum('distance_km'), app_km=Sum('app_distance_km'),
        )
        distance_km = round(float(mileage_agg['km'] or 0), 2)
        app_distance_km = round(float(mileage_agg['app_km'] or 0), 2)
        # Пробег в рабочее время (по графику мастера) и «к учёту» для топлива:
        # весь пробег — если топливо от дома и до дома, иначе — только рабочее время
        from .shift_service import working_km as _working_km, fuel_norm as _fuel_norm, master_has_vehicle
        wk = _working_km(master, d_from, d_to)
        work_distance_km = wk['work_km']
        billable_km = wk['billable_km']
        mileage_all_time = wk['all_time']
        has_vehicle = master_has_vehicle(master)
        # Топливо считаем от «к учёту» пробега и текущих нормы/цены из карточки.
        # Без автомобиля топливо не оплачивается — расход и стоимость нулевые.
        fuel_liters, fuel_cost = _fuel_norm(master, billable_km)
        cash_total = round(float(payments_by_method.get('cash', 0) or 0), 2)
        card_total = round(paid_total - cash_total, 2)

        # ── Одометр авто мастера (по закрытым сменам) + расхождение с GPS ──
        from .models import WorkShift
        odo_agg = WorkShift.objects.filter(
            user=master.user,
            started_at__date__range=(d_from, d_to),
            odometer_end__isnull=False,
        ).aggregate(odo=Sum('odometer_km'), gps=Sum('gps_km'), cnt=Count('id'))
        odometer_km = round(float(odo_agg['odo'] or 0), 1)
        shift_gps_km = round(float(odo_agg['gps'] or 0), 1)
        odometer_shifts = odo_agg['cnt'] or 0
        odometer_diff_km = round(odometer_km - shift_gps_km, 1)
        odometer_diff_percent = (
            round((odometer_km - shift_gps_km) / shift_gps_km * 100, 1)
            if shift_gps_km else None
        )

        # ── Заправки по журналу за период (вносит мастер/бухгалтер) ──
        fuel_rec_agg = MasterFuelRecord.objects.filter(
            master=master, filled_at__gte=d_from, filled_at__lte=d_to,
        ).aggregate(liters=Sum('liters'), cost=Sum('total_cost'), cnt=Count('id'))
        fuel_filled_liters = round(float(fuel_rec_agg['liters'] or 0), 2)
        fuel_filled_cost = round(float(fuel_rec_agg['cost'] or 0), 2)
        fuel_records_count = fuel_rec_agg['cnt'] or 0

        closed_count = len(closed)
        return Response({
            'master_id': master.id,
            'master_name': str(master),
            'month': month,
            'period': {'date_from': d_from.isoformat(), 'date_to': d_to.isoformat()},
            # Основные показатели
            'total_orders': total_orders,        # создано за период
            'completed_orders': closed_count,    # закрыто за период (completed + confirmed)
            'closed_orders': closed_count,
            'confirmed_orders': sum(1 for o in closed if o.confirmed_at),
            'overdue_orders': overdue_now,       # просрочено сейчас
            'in_work': in_work,                  # в работе сейчас
            'as_helper': as_helper,              # помощником в чужих заявках
            'on_time': on_time,
            'late': late,
            'on_time_percent': round(on_time / (on_time + late) * 100, 1) if (on_time + late) else None,
            'avg_completion_hours': avg_hours,
            'avg_accept_hours': avg_accept_hours,
            'total_cost': round(total_cost, 2),  # сумма стоимости закрытых заявок
            'paid_total': round(paid_total, 2),  # фактически принятые оплаты за период
            'payments_by_method': payments_by_method,
            'cash_pending': round(cash_pending, 2),      # наличные на руках сейчас
            'cash_pending_count': cash_pending_count,
            'cash_submitted': round(cash_submitted, 2),  # сдано в кассу за период
            'cash_submitted_count': cash_submitted_count,
            'by_type': by_type,
            # Пробег, топливо и разбивка денег по способам оплаты
            'distance_km': distance_km,
            'work_distance_km': work_distance_km,
            'billable_km': billable_km,
            'mileage_all_time': mileage_all_time,
            'app_distance_km': app_distance_km,
            'fuel_liters': fuel_liters,
            'fuel_cost': fuel_cost,
            'has_vehicle': has_vehicle,
            'fuel_consumption': float(master.fuel_consumption or 0),
            'fuel_price': float(master.fuel_price or 0),
            'fuel_type': master.get_fuel_type_display(),
            'cash_total': cash_total,   # наличные за период
            'card_total': card_total,   # карта / безнал за период
            # Одометр авто (вводит мастер в смене) — отдельная строка отчёта
            'odometer_km': odometer_km,
            'odometer_shifts': odometer_shifts,
            'shift_gps_km': shift_gps_km,
            'odometer_diff_km': odometer_diff_km,
            'odometer_diff_percent': odometer_diff_percent,
            # Заправки по журналу мастера за период
            'fuel_filled_liters': fuel_filled_liters,
            'fuel_filled_cost': fuel_filled_cost,
            'fuel_records_count': fuel_records_count,
        })

    @action(detail=True, methods=['get'])
    def orders(self, request, pk=None):
        """История заявок мастера за период (кликабельные строки в карточке).

        Параметры: ?period=day|week|month|prev_month|year|all
                    ?date_from=&date_to= (произвольный период)
                    ?date=YYYY-MM-DD (опорная дата), ?status=all|done|active
        """
        from datetime import date as _date, timedelta
        from django.utils.dateparse import parse_date
        from . import sla as sla_module

        master = self.get_object()
        today = timezone.localdate()
        period = (request.query_params.get('period') or '').strip()
        date_from = (request.query_params.get('date_from') or '').strip()
        date_to = (request.query_params.get('date_to') or '').strip()
        base = parse_date(request.query_params.get('date') or '') or today

        if not date_from and not date_to:
            if period == 'day':
                d_from = d_to = base
            elif period == 'week':
                d_from, d_to = base - timedelta(days=6), base
            elif period == 'month':
                d_from, d_to = base.replace(day=1), base
            elif period == 'prev_month':
                first = base.replace(day=1)
                d_to = first - timedelta(days=1)
                d_from = d_to.replace(day=1)
            elif period == 'year':
                d_from, d_to = base.replace(month=1, day=1), base
            elif period == 'all':
                d_from, d_to = _date(2020, 1, 1), base
            else:
                d_from, d_to = base.replace(day=1), base
        else:
            d_from = parse_date(date_from) or today.replace(day=1)
            d_to = parse_date(date_to) or today
        if d_to < d_from:
            d_from, d_to = d_to, d_from

        DONE = sla_module.DONE_STATUSES
        qs = Order.objects.filter(
            master=master, created_at__date__range=(d_from, d_to),
        ).select_related('client').prefetch_related('payments')
        status_filter = (request.query_params.get('status') or 'all').strip()
        if status_filter == 'done':
            qs = qs.filter(status__in=DONE)
        elif status_filter == 'active':
            qs = qs.filter(status__in=sla_module.ACTIVE_STATUSES)
        elif status_filter == 'cancelled':
            qs = qs.filter(status='cancelled')

        total = qs.count()
        items = []
        total_cost = 0.0
        total_paid = 0.0
        for o in qs.order_by('-created_at')[:500]:
            finished = o.confirmed_at or o.completed_at
            on_time = None
            if o.sla_due_at and finished:
                on_time = finished <= o.sla_due_at
            paid = 0.0
            for p in o.payments.all():
                if p.is_received:
                    paid += float(p.amount or 0)
            total_cost += float(o.cost or 0)
            total_paid += paid
            items.append({
                'id': o.id,
                'number': o.number,
                'order_type': o.order_type,
                'order_type_display': o.get_order_type_display(),
                'status': o.status,
                'status_display': o.get_status_display(),
                'is_done': o.status in DONE,
                'client_id': o.client_id,
                'client_name': o.client.name if o.client_id else '',
                'phone': o.client.phone if o.client_id else '',
                'address': o.address or (o.client.address if o.client_id else ''),
                'description': (o.description or '')[:200],
                'cost': float(o.cost or 0),
                'paid': round(paid, 2),
                'is_paid': bool(o.is_paid),
                'is_problem': bool(o.is_problem),
                'on_time': on_time,
                'created_at': o.created_at.isoformat(),
                'created_at_display': timezone.localtime(o.created_at).strftime('%d.%m.%Y %H:%M'),
                'completed_at_display': (
                    timezone.localtime(finished).strftime('%d.%m.%Y %H:%M') if finished else ''
                ),
                'sla_due_display': (
                    timezone.localtime(o.sla_due_at).strftime('%d.%m.%Y %H:%M')
                    if o.sla_due_at else ''
                ),
            })

        return Response({
            'master_id': master.id,
            'master_name': str(master),
            'period': {'date_from': d_from.isoformat(), 'date_to': d_to.isoformat()},
            'status': status_filter,
            'count': total,
            'total_cost': round(total_cost, 2),
            'total_paid': round(total_paid, 2),
            'items': items,
        })

    @action(detail=False, methods=['get'])
    def performance(self, request):
        """Отчёт по производительности: сравнение мастеров за период.

        Заявки (закрыто, в работе, в срок), пробег, топливо, деньги
        (наличные / карта), стоимость закрытых заявок.
        Параметры: ?period=day|week|month|prev_month|year|all,
                    ?date_from=&date_to=,
                    ?date=YYYY-MM-DD
        """
        from datetime import date as _date, timedelta
        from django.utils.dateparse import parse_date
        from . import sla as sla_module
        from .models import MasterDailyMileage
        from .permissions import is_executor, region_scope

        today = timezone.localdate()
        period = (request.query_params.get('period') or '').strip()
        date_from = (request.query_params.get('date_from') or '').strip()
        date_to = (request.query_params.get('date_to') or '').strip()
        base = parse_date(request.query_params.get('date') or '') or today

        if not date_from and not date_to:
            if period == 'day':
                d_from = d_to = base
            elif period == 'week':
                d_from, d_to = base - timedelta(days=6), base
            elif period == 'month':
                d_from, d_to = base.replace(day=1), base
            elif period == 'prev_month':
                first = base.replace(day=1)
                d_to = first - timedelta(days=1)
                d_from = d_to.replace(day=1)
            elif period == 'year':
                d_from, d_to = base.replace(month=1, day=1), base
            elif period == 'all':
                d_from, d_to = _date(2020, 1, 1), base
            else:
                d_from, d_to = base.replace(day=1), base
        else:
            d_from = parse_date(date_from) or today.replace(day=1)
            d_to = parse_date(date_to) or today
        if d_to < d_from:
            d_from, d_to = d_to, d_from

        DONE = sla_module.DONE_STATUSES
        ACTIVE = sla_module.ACTIVE_STATUSES
        cfg = sla_module.get_config()
        now = timezone.now()

        region = region_scope(request.user)
        masters_qs = Master.objects.select_related('user', 'region').all()
        if is_executor(request.user):
            try:
                masters_qs = masters_qs.filter(id=request.user.master_profile.id)
            except Master.DoesNotExist:
                masters_qs = Master.objects.none()
        elif region:
            masters_qs = masters_qs.filter(region=region)

        rows = {}
        for m in masters_qs:
            rows[m.id] = {
                'master_id': m.id,
                'master_name': m.user.get_full_name() or m.user.username,
                'region': m.region.name if m.region_id else '',
                'vehicle_name': m.vehicle_name or '',
                'fuel_type': m.get_fuel_type_display(),
                'fuel_consumption': float(m.fuel_consumption or 0),
                'fuel_price': float(m.fuel_price or 0),
                'created_orders': 0,
                'closed_orders': 0,
                'confirmed_orders': 0,
                'in_work': 0,
                'overdue_now': 0,
                'on_time': 0,
                'late': 0,
                'cost_total': 0.0,
                'distance_km': 0.0,
                'fuel_liters': 0.0,
                'fuel_cost': 0.0,
                'cash_total': 0.0,
                'card_total': 0.0,
                'paid_total': 0.0,
                'cash_on_hand': 0.0,
                'odometer_km': 0.0,
                'shift_gps_km': 0.0,
                'odometer_shifts': 0,
                'odometer_diff_km': 0.0,
                'odometer_diff_percent': None,
                'work_distance_km': 0.0,
                'billable_km': 0.0,
                'mileage_all_time': bool(getattr(m, 'mileage_all_time', False)),
                '_hours': [],
            }

        # Создано за период
        for mid, cnt in Order.objects.filter(
            created_at__date__range=(d_from, d_to), master__isnull=False,
        ).values_list('master_id').annotate(cnt=Count('id')):
            if mid in rows:
                rows[mid]['created_orders'] = cnt

        # Закрытые за период (по дате завершения/подтверждения)
        done_qs = Order.objects.filter(status__in=DONE).filter(
            Q(completed_at__date__range=(d_from, d_to)) |
            Q(confirmed_at__date__range=(d_from, d_to))
        ).select_related('master')
        for o in done_qs:
            if not o.master_id or o.master_id not in rows:
                continue
            finished = o.confirmed_at or o.completed_at
            if not finished:
                continue
            if not (d_from <= timezone.localtime(finished).date() <= d_to):
                continue
            row = rows[o.master_id]
            row['closed_orders'] += 1
            if o.confirmed_at:
                row['confirmed_orders'] += 1
            row['cost_total'] += float(o.cost or 0)
            if o.sla_due_at:
                if finished <= o.sla_due_at:
                    row['on_time'] += 1
                else:
                    row['late'] += 1
            if o.created_at:
                row['_hours'].append(
                    sla_module.working_hours_between(o.created_at, finished, cfg)
                )

        # В работе сейчас / просрочено сейчас
        for o in Order.objects.filter(status__in=ACTIVE).select_related('master'):
            if not o.master_id or o.master_id not in rows:
                continue
            rows[o.master_id]['in_work'] += 1
            if sla_module.sla_state(o, now, cfg) == 'overdue':
                rows[o.master_id]['overdue_now'] += 1

        # Пробег и топливо (литры и стоимость — от «к учёту» пробега:
        # в рабочее время, либо за всё время — если топливо «от дома и до дома»)
        from .shift_service import working_km as _working_km
        for mid in rows:
            master = Master.objects.filter(id=mid).first()
            if master is not None:
                wk = _working_km(master, d_from, d_to)
                rows[mid]['work_distance_km'] = wk['work_km']
                rows[mid]['billable_km'] = wk['billable_km']
                rows[mid]['mileage_all_time'] = wk['all_time']
                rows[mid]['has_vehicle'] = bool(getattr(master, 'has_vehicle', True))
        for mid, km in MasterDailyMileage.objects.filter(
            date__gte=d_from, date__lte=d_to,
        ).values_list('master_id').annotate(km=Sum('distance_km')):
            if mid in rows:
                row = rows[mid]
                km_val = round(float(km or 0), 2)
                row['distance_km'] = km_val
        for row in rows.values():
            if row.get('has_vehicle', True) is False:
                # Без автомобиля топливо не оплачивается
                row['fuel_liters'] = 0.0
                row['fuel_cost'] = 0.0
                continue
            billable = row.get('billable_km') or 0
            liters = round(billable * row['fuel_consumption'] / 100.0, 2)
            row['fuel_liters'] = liters
            row['fuel_cost'] = round(liters * row['fuel_price'], 2)

        # Одометр авто мастера (по закрытым сменам) + расхождение с GPS
        from .models import WorkShift
        odo_rows = WorkShift.objects.filter(
            started_at__date__range=(d_from, d_to), odometer_end__isnull=False,
        ).values('user__master_profile__id').annotate(
            odo=Sum('odometer_km'), gps=Sum('gps_km'), cnt=Count('id'),
        )
        for r in odo_rows:
            mid = r['user__master_profile__id']
            if mid in rows:
                odo = round(float(r['odo'] or 0), 1)
                gps = round(float(r['gps'] or 0), 1)
                rows[mid]['odometer_km'] = odo
                rows[mid]['shift_gps_km'] = gps
                rows[mid]['odometer_shifts'] = r['cnt'] or 0
                rows[mid]['odometer_diff_km'] = round(odo - gps, 1)
                rows[mid]['odometer_diff_percent'] = (
                    round((odo - gps) / gps * 100, 1) if gps else None
                )

        # Деньги за период (по дате оплаты)
        pay_qs = Payment.objects.filter(
            is_received=True, paid_at__date__range=(d_from, d_to),
        ).values_list('payment_method', 'order__master_id', 'collected_by_master_id', 'amount')
        for method, order_mid, collected_mid, amount in pay_qs:
            mid = order_mid or collected_mid
            if not mid or mid not in rows:
                continue
            amt = float(amount or 0)
            rows[mid]['paid_total'] += amt
            if method == 'cash':
                rows[mid]['cash_total'] += amt
            else:
                rows[mid]['card_total'] += amt

        # Наличные на руках сейчас
        for mid, s in MasterCashDebt.objects.filter(
            is_paid_to_office=False,
        ).values_list('master_id').annotate(s=Sum('amount')):
            if mid in rows:
                rows[mid]['cash_on_hand'] = round(float(s or 0), 2)

        result = []
        for row in rows.values():
            hours = row.pop('_hours')
            row['avg_completion_hours'] = round(sum(hours) / len(hours), 1) if hours else None
            total_sla = row['on_time'] + row['late']
            row['on_time_percent'] = (
                round(row['on_time'] / total_sla * 100, 1) if total_sla else None
            )
            row['cost_total'] = round(row['cost_total'], 2)
            row['paid_total'] = round(row['paid_total'], 2)
            row['cash_total'] = round(row['cash_total'], 2)
            row['card_total'] = round(row['card_total'], 2)
            result.append(row)

        result.sort(key=lambda r: (-r['closed_orders'], r['master_name']))

        def _sum(key):
            return round(sum(float(r.get(key) or 0) for r in result), 2)

        total_on_time = sum(r['on_time'] for r in result)
        total_late = sum(r['late'] for r in result)

        return Response({
            'period': {'date_from': d_from.isoformat(), 'date_to': d_to.isoformat()},
            'rows': result,
            'totals': {
                'masters': len(result),
                'created_orders': sum(r['created_orders'] for r in result),
                'closed_orders': sum(r['closed_orders'] for r in result),
                'in_work': sum(r['in_work'] for r in result),
                'overdue_now': sum(r['overdue_now'] for r in result),
                'on_time': total_on_time,
                'late': total_late,
                'on_time_percent': (
                    round(total_on_time / (total_on_time + total_late) * 100, 1)
                    if (total_on_time + total_late) else None
                ),
                'cost_total': _sum('cost_total'),
                'paid_total': _sum('paid_total'),
                'cash_total': _sum('cash_total'),
                'card_total': _sum('card_total'),
                'cash_on_hand': _sum('cash_on_hand'),
                'distance_km': _sum('distance_km'),
                'work_distance_km': _sum('work_distance_km'),
                'billable_km': _sum('billable_km'),
                'fuel_liters': _sum('fuel_liters'),
                'fuel_cost': _sum('fuel_cost'),
                'odometer_km': _sum('odometer_km'),
                'shift_gps_km': _sum('shift_gps_km'),
                'odometer_diff_km': _sum('odometer_diff_km'),
            },
        })

    @action(detail=True, methods=['post'])
    def update_gps(self, request, pk=None):
        """Запросить актуальные GPS-координаты мастера из Traccar"""
        import requests
        master = self.get_object()
        try:
            device = master.traccar_device
        except Exception:
            return Response({'error': 'У мастера не привязан GPS-трекер'}, status=400)

        settings = TraccarSettings.objects.first()
        if not settings or not settings.is_active:
            return Response({'error': 'Интеграция Traccar не активна'}, status=400)

        try:
            resp = requests.get(
                f"{settings.server_url.rstrip('/')}/api/positions",
                auth=(settings.username, settings.password),
                params={'deviceId': device.internal_device_id},
                timeout=10
            )
            if resp.status_code == 200 and resp.json():
                pos = resp.json()[0]
                device.last_latitude = pos.get('latitude')
                device.last_longitude = pos.get('longitude')
                device.last_speed = round(pos.get('speed', 0) * 1.852, 1) if pos.get('speed') else None
                device.last_update = timezone.now()
                device.is_online = True
                device.save()
                return Response({
                    'ok': True,
                    'latitude': device.last_latitude,
                    'longitude': device.last_longitude,
                    'speed': device.last_speed,
                    'is_online': device.is_online,
                    'last_update': device.last_update.isoformat() if device.last_update else None,
                })
            return Response({'error': 'Нет данных с устройства', 'is_online': False}, status=404)
        except Exception as e:
            return Response({'error': f'Ошибка связи с Traccar: {e}'}, status=500)

    @action(detail=False, methods=['post'])
    def update_all_gps(self, request):
        """Запросить координаты ВСЕХ мастеров из Traccar (массовый refresh)."""
        import requests

        settings = TraccarSettings.objects.first()
        if not settings or not settings.is_active:
            return Response({'error': 'Интеграция Traccar не активна'}, status=400)

        devices = TraccarDevice.objects.filter(master__isnull=False)
        if not devices:
            return Response({'error': 'Нет привязанных устройств'}, status=404)

        try:
            resp = requests.get(
                f"{settings.server_url.rstrip('/')}/api/positions",
                auth=(settings.username, settings.password),
                timeout=15
            )
        except Exception as e:
            return Response({'error': f'Ошибка связи с Traccar: {e}'}, status=500)

        updated = 0
        errors = 0
        if resp.status_code == 200:
            positions = {p['deviceId']: p for p in resp.json()}
            for device in devices:
                pos = positions.get(device.internal_device_id)
                if pos:
                    device.last_latitude = pos.get('latitude')
                    device.last_longitude = pos.get('longitude')
                    device.last_speed = round(pos.get('speed', 0) * 1.852, 1) if pos.get('speed') else None
                    device.last_update = timezone.now()
                    device.is_online = True
                    device.save()
                    updated += 1
                else:
                    device.is_online = False
                    device.save()
                    errors += 1

        return Response({'ok': True, 'updated': updated, 'errors': errors})


class ClientViewSet(viewsets.ModelViewSet):
    queryset = Client.objects.all()
    serializer_class = ClientSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['region', 'is_legal', 'legal_type']
    search_fields = ['name', 'phone', 'email', 'address', 'inn', 'apartment',
                     'personal_account_number',
                     # чтобы находились клиенты из деревень/посёлков и по улице дома
                     'building__city', 'building__street_name']

    def get_queryset(self):
        from django.db.models import OuterRef, Subquery
        from .models import ErcBillingRecord

        latest = ErcBillingRecord.objects.filter(
            account__account_number=OuterRef('personal_account_number')
        ).order_by('-period')
        queryset = Client.objects.select_related(
            'region', 'building', 'entrance', 'management_company', 'tariff',
            'erc_debt_paid_by',
        ).annotate(
            erc_balance_end=Subquery(latest.values('balance_end')[:1]),
            erc_charged=Subquery(latest.values('charged')[:1]),
            erc_paid=Subquery(latest.values('paid')[:1]),
            erc_period=Subquery(latest.values('period')[:1]),
            erc_record_id=Subquery(latest.values('id')[:1]),
        )
        user = self.request.user

        # Фильтр по источнику
        source = self.request.query_params.get('source', '').strip()
        if source:
            queryset = queryset.filter(source=source)

        # Фильтр «без дома»
        no_building = self.request.query_params.get('no_building', '').strip()
        if no_building == 'true':
            queryset = queryset.filter(building__isnull=True)

        # Фильтр по району
        region_id = self.request.query_params.get('region_id', '').strip()
        if region_id:
            queryset = queryset.filter(region_id=int(region_id))

        # Фильтр по управляющей компании
        mc_id = self.request.query_params.get('management_company_id', '').strip()
        if mc_id:
            queryset = queryset.filter(management_company_id=int(mc_id))

        # Поиск по лицевому счёту
        personal_account = self.request.query_params.get('personal_account', '').strip()
        if personal_account:
            queryset = queryset.filter(personal_account_number__icontains=personal_account)

        # Фильтр по конкретному дому (building_id) — точный поиск, не текстовый
        building_id = self.request.query_params.get('building_id', '').strip()
        if building_id:
            queryset = queryset.filter(building_id=int(building_id))

        # Фильтр по номеру квартиры (точный)
        apartment = self.request.query_params.get('apartment', '').strip()
        if apartment:
            queryset = queryset.filter(apartment=apartment)

        # Фильтр по населённому пункту (город дома)
        city = self.request.query_params.get('city', '').strip()
        if city:
            queryset = queryset.filter(building__city__icontains=city)

        # Ограничение по району — только для исполнителей (мастер/монтажник).
        # Остальным сотрудникам клиенты видны в рамках выданного права clients_view.
        from .permissions import region_scope
        region = region_scope(user)
        if region:
            queryset = queryset.filter(region=region)

        # Фильтр «только должники по ЕРЦ» (?debt_only=true):
        # просроченный долг = сальдо больше текущего начисления (> 1 месяца),
        # при этом текущее начисление не оплачено
        if self.request.query_params.get('debt_only', '').strip() == 'true':
            from django.db.models import F
            queryset = queryset.filter(erc_balance_end__gt=F('erc_charged'))
            queryset = queryset.exclude(erc_paid__gte=F('erc_charged'))

        return queryset

    @action(detail=False, methods=['get'])
    def settlements(self, request):
        """Населённые пункты (города домов) с количеством клиентов."""
        from django.db.models import Count
        rows = (
            Client.objects.exclude(building__isnull=True)
            .values('building__city')
            .annotate(cnt=Count('id'))
            .order_by('-cnt')
        )
        out = []
        seen = set()
        for r in rows:
            city = (r['building__city'] or '').strip()
            if not city or city in seen:
                continue
            seen.add(city)
            out.append({'value': city, 'label': city, 'count': r['cnt']})
        return Response(out)

    @action(detail=False, methods=['get'])
    def autocomplete(self, request):
        """
        Быстрый поиск клиентов для автокомплита.
        Ищет по: адресу, названию юрлица, ИНН, ФИО, телефону.
        Параметр: ?q=поисковый_запрос (минимум 2 символа)
        Возвращает до 15 результатов.
        """
        q = request.query_params.get('q', '').strip()
        if len(q) < 2:
            return Response([])

        from django.db.models import Q

        clients = Client.objects.filter(
            Q(name__icontains=q) |
            Q(phone__icontains=q) |
            Q(address__icontains=q) |
            Q(inn__icontains=q) |
            Q(legal_address__icontains=q)
        ).order_by('name')[:15]

        # Возвращаем только нужные поля для автокомплита
        data = []
        for c in clients:
            label = c.name
            sub = c.address or c.phone or ''
            if c.is_legal:
                label = f'{c.name} (ИНН {c.inn})' if c.inn else c.name
                sub = c.legal_address or c.address or ''

            data.append({
                'id': c.id,
                'label': label,
                'sub': sub,
                'name': c.name,
                'phone': c.phone,
                'address': c.address,
                'inn': c.inn,
                'is_legal': c.is_legal,
                'personal_account_number': c.personal_account_number,
            })

        return Response(data)

    @action(detail=True, methods=['post'], url_path='comment')
    def update_comment(self, request, pk=None):
        """Сохранить комментарий по клиенту и записать изменение в историю."""
        client = self.get_object()
        text = (request.data.get('comment') or '').strip()
        old_text = (client.comment or '').strip()

        if text == old_text:
            return Response({'ok': True, 'changed': False, 'comment': old_text})

        client.comment = text
        client.save(update_fields=['comment'])
        ClientCommentHistory.objects.create(
            client=client,
            changed_by=request.user,
            old_text=old_text,
            new_text=text,
        )
        try:
            from .middleware import log_manual_action
            log_manual_action(
                request.user, 'update', 'Клиент',
                object_repr=client.name, object_id=client.id,
                details={'field': 'comment', 'old': old_text[:200], 'new': text[:200]},
                request=request,
            )
        except Exception:
            pass

        return Response({'ok': True, 'changed': True, 'comment': text})

    @action(detail=True, methods=['get'], url_path='comment_history')
    def comment_history(self, request, pk=None):
        """История изменений комментария: кто, когда, что было и стало."""
        client = self.get_object()
        rows = client.comment_history.select_related('changed_by').all()[:200]
        return Response([{
            'id': h.id,
            'changed_by': h.changed_by_id,
            'changed_by_name': (
                (h.changed_by.get_full_name() or h.changed_by.username)
                if h.changed_by else 'Система'
            ),
            'old_text': h.old_text,
            'new_text': h.new_text,
            'created_at': h.created_at.isoformat(),
        } for h in rows])

    @action(detail=False, methods=['post'], url_path='check_duplicates')
    def check_duplicates(self, request):
        """
        Поиск дублей клиента перед созданием — ТОЛЬКО по адресу (дом + квартира).
        ФИО и телефон не используются: в базе слишком много тёзок.
        Возвращает до 10 кандидатов.
        """
        def norm_flat(value):
            """Номер квартиры: без пробелов, в нижнем регистре, без ведущих нулей."""
            v = re.sub(r'\s+', '', (value or '')).lower()
            m = re.match(r'^0*(\d+)(.*)$', v)
            return (m.group(1) + m.group(2)) if m else v

        def flat_from_address(value):
            m = re.search(r'(?:кв\.?|квартира|кв-ра)\s*([0-9]+[а-яa-z]?)', value or '', re.I)
            return norm_flat(m.group(1)) if m else ''

        def norm_text(value):
            return re.sub(r'\s+', ' ', (value or '')).strip().lower().replace('ё', 'е')

        def norm_base(value):
            """Базовый адрес без квартиры, пунктуации и служебных слов."""
            v = re.sub(r'[^0-9a-zа-я]+', ' ', (value or '').lower().replace('ё', 'е')).strip()
            v = re.sub(r'\b(ул|улица|д|дом|кв|квартира|корп|корпус|стр|строение|пом|помещение)\b', ' ', v)
            return re.sub(r'\s+', ' ', v).strip()

        def addr_key(address, apartment, building_id):
            flat = norm_flat(apartment) or flat_from_address(address)
            if not flat:
                return '', flat
            if building_id:
                return f'b{int(building_id)}|{flat}', flat
            base = re.sub(r'(?:,?\s*)(?:кв\.?|квартира|кв-ра)\s*[0-9]+[а-яa-z]?', '', address or '', flags=re.I)
            base = norm_base(base)
            return (f'a{base}|{flat}' if base else ''), flat

        address = request.data.get('address') or ''
        apartment = request.data.get('apartment') or ''
        building_id = request.data.get('building_id') or None

        key, flat = addr_key(address, apartment, building_id)
        if not key:
            return Response({'count': 0, 'duplicates': []})

        if building_id:
            candidates = Client.objects.filter(building_id=building_id)
        else:
            base = key[1:].split('|')[0]
            tokens = [t for t in re.split(r'[^0-9a-zа-я]+', base) if len(t) >= 3]
            probe = max(tokens, key=len) if tokens else ''
            candidates = (Client.objects.filter(address__icontains=probe)
                          if probe else Client.objects.none())

        duplicates = []
        seen = set()
        for client in candidates:
            if client.id in seen:
                continue
            c_key, _ = addr_key(client.address, client.apartment, client.building_id)
            if c_key and c_key == key:
                seen.add(client.id)
                duplicates.append({
                    'id': client.id,
                    'name': client.name,
                    'phone': client.phone,
                    'address': client.address,
                    'apartment': client.apartment,
                    'building_id': client.building_id,
                    'personal_account_number': client.personal_account_number,
                    'source': client.source,
                    'created_at': client.created_at.isoformat(),
                    'reasons': ['адрес и квартира'],
                })
            if len(duplicates) >= 10:
                break

        return Response({'count': len(duplicates), 'duplicates': duplicates})

    @action(detail=False, methods=['get'], url_path='duplicates')
    def duplicates(self, request):
        """
        Отчёт по дублям клиентов — ТОЛЬКО по адресу (дом + квартира).
        Доступен только администратору.
        ФИО/телефон не используются: слишком много ложных совпадений.
        """
        user = request.user
        role = getattr(getattr(user, 'profile', None), 'role', None)
        if not (getattr(user, 'is_superuser', False) or role == 'admin'):
            return Response({'error': 'Доступ только для администратора'}, status=403)

        def norm_flat(value):
            v = re.sub(r'\s+', '', (value or '')).lower()
            m = re.match(r'^0*(\d+)(.*)$', v)
            return (m.group(1) + m.group(2)) if m else v

        def flat_from_address(value):
            m = re.search(r'(?:кв\.?|квартира|кв-ра)\s*([0-9]+[а-яa-z]?)', value or '', re.I)
            return norm_flat(m.group(1)) if m else ''

        def norm_text(value):
            return re.sub(r'\s+', ' ', (value or '')).strip().lower().replace('ё', 'е')

        def norm_base(value):
            """Базовый адрес без квартиры, пунктуации и служебных слов."""
            v = re.sub(r'[^0-9a-zа-я]+', ' ', (value or '').lower().replace('ё', 'е')).strip()
            v = re.sub(r'\b(ул|улица|д|дом|кв|квартира|корп|корпус|стр|строение|пом|помещение)\b', ' ', v)
            return re.sub(r'\s+', ' ', v).strip()

        def addr_key(address, apartment, building_id):
            flat = norm_flat(apartment) or flat_from_address(address)
            if not flat:
                return '', ''
            if building_id:
                return f'b{int(building_id)}|{flat}', flat
            base = re.sub(r'(?:,?\s*)(?:кв\.?|квартира|кв-ра)\s*[0-9]+[а-яa-z]?', '', address or '', flags=re.I)
            base = norm_base(base)
            return (f'a{base}|{flat}' if base else ''), flat

        search = norm_text(request.query_params.get('q'))

        rows = list(Client.objects.all().values(
            'id', 'name', 'phone', 'address', 'apartment', 'building_id',
            'personal_account_number', 'created_at', 'source',
        ))

        # Число заявок по клиентам — чтобы подсказать, какую карточку оставить
        order_counts = dict(
            Order.objects.exclude(client__isnull=True)
            .values_list('client_id')
            .annotate(cnt=Count('id'))
            .values_list('client_id', 'cnt')
        )

        groups = {}
        skipped_no_flat = 0
        for c in rows:
            key, flat = addr_key(c['address'], c['apartment'], c['building_id'])
            if not key:
                if not flat:
                    skipped_no_flat += 1
                continue
            groups.setdefault(key, []).append(c)

        result = []
        for key, clients in groups.items():
            if len(clients) < 2:
                continue
            if search:
                haystack = ' '.join(norm_text(str(c.get(f) or '')) for c in clients
                                    for f in ('name', 'phone', 'address'))
                if search not in haystack:
                    continue
            items = []
            for c in sorted(clients, key=lambda x: x['id']):
                c = dict(c)
                c['orders_count'] = order_counts.get(c['id'], 0)
                c['created_at'] = c['created_at'].isoformat() if c['created_at'] else None
                items.append(c)
            # Рекомендация: оставляем карточку с большим числом заявок, при равенстве — самую старую
            best = sorted(items, key=lambda x: (-x['orders_count'], x['id']))[0]
            first = items[0]
            label = first['address'] or ''
            if first['apartment']:
                label += f', кв. {first["apartment"]}'
            result.append({
                'reason': 'адрес и квартира',
                'key': key,
                'label': label,
                'count': len(items),
                'recommended_id': best['id'],
                'clients': items,
            })

        # Сортировка: больше дублей — выше, затем по адресу
        result.sort(key=lambda g: (-g['count'], g['label']))

        total_clients = sum(g['count'] for g in result)
        return Response({
            'type': 'address',
            'total_groups': len(result),
            'total_clients': total_clients,
            'extra_clients': sum(g['count'] - 1 for g in result),
            'groups': result,
            'scanned': len(rows),
            'skipped_no_flat': skipped_no_flat,
        })

    @action(detail=False, methods=['get'])
    def street_autocomplete(self, request):
        """Умный поиск: улица → номера домов из базы.
        ?q=Стрельнин — вернёт улицы; ?q=Стрельнинское&house=6 — дома.
        ?city=Низино — только улицы этого населённого пункта (деревни, посёлки)."""
        q = request.query_params.get('q', '').strip()
        house_filter = request.query_params.get('house', '').strip()
        city = request.query_params.get('city', '').strip()
        if not q or len(q) < 2:
            return Response([])

        base = Building.objects.all()
        if city:
            base = base.filter(city__icontains=city)

        if house_filter:
            buildings = base.filter(
                street_name__icontains=q, house_number__icontains=house_filter
            ).order_by('street_name', 'house_number').distinct('street_name', 'house_number', 'building_number')[:20]
            result, seen = [], set()
            for b in buildings:
                key = f'{b.house_number}|{b.building_number}'
                if key not in seen:
                    seen.add(key)
                    label = f'д. {b.house_number}'
                    if b.building_number:
                        label += f' корп. {b.building_number}'
                    result.append({'id': b.id, 'label': label, 'sub': f'{b.street_name}'})
            return Response(result)

        buildings = base.filter(street_name__icontains=q).order_by('street_name').distinct('street_name')[:12]
        result, seen = [], set()
        for b in buildings:
            if b.street_name not in seen:
                seen.add(b.street_name)
                cnt = base.filter(street_name=b.street_name).count()
                result.append({'id': b.id, 'label': b.street_name, 'sub': f'{cnt} домов', 'street': b.street_name, 'city': b.city})
        return Response(result)

    @action(detail=False, methods=['get'])
    def house_autocomplete(self, request):
        """Дома на выбранной улице или в населённом пункте (деревни, посёлки).

        ?street=Ленина — вернёт все дома на этой улице
        ?city=Малое Верёво — вернёт все дома насёленного пункта (если ?street не задан)
        """
        street = request.query_params.get('street', '').strip()
        city = request.query_params.get('city', '').strip()
        if len(street) < 2 and not city:
            return Response([])

        qs = Building.objects.all()
        if street:
            qs = qs.filter(street_name__icontains=street)
        if city:
            qs = qs.filter(city__icontains=city)
        buildings = qs.order_by('street_name', 'house_number', 'building_number').distinct(
            'street_name', 'house_number', 'building_number'
        )[:150]

        result, seen = [], set()
        for b in buildings:
            key = f'{b.city}|{b.street_name}|{b.house_number}|{b.building_number or ""}'
            if key in seen:
                continue
            seen.add(key)
            label = f'д. {b.house_number}'
            if b.building_number:
                label += f' корп. {b.building_number}'
            result.append({
                'id': b.id,
                'label': label,
                'sub': b.street_name or b.city,
                'house': b.house_number,
                'building': b.building_number or '',
                'street': b.street_name,
                'city': b.city,
            })

        def house_sort_key(item):
            # Если список по насёленному пункту — группируем по улицам
            street_key = '' if street else (item.get('street') or '')
            try:
                return (street_key, int(re.match(r'\d+', item['house']).group()) if re.match(r'\d+', item['house']) else 0, item['building'])
            except (ValueError, AttributeError):
                return (street_key, 0, item['house'])
        result.sort(key=house_sort_key)

        return Response(result)

    @action(detail=False, methods=['get'])
    def flat_autocomplete(self, request):
        """Квартиры в выбранном доме.
        ?building_id=123 — вернёт все квартиры клиентов в этом доме."""
        building_id = request.query_params.get('building_id', '').strip()
        if not building_id:
            return Response([])

        try:
            building_id = int(building_id)
        except ValueError:
            return Response([])

        # Ищем квартиры клиентов в этом доме
        flats = Client.objects.filter(
            building_id=building_id
        ).exclude(
            Q(apartment='') | Q(apartment__isnull=True)
        ).values_list('apartment', flat=True).distinct()

        # Сортируем как числа (544 после 543, а не после 4999)
        def sort_key(v):
            try:
                return (0, int(v))
            except ValueError:
                return (1, v.lower(), 0)

        sorted_flats = sorted(set(flats), key=sort_key)

        result = []
        for f in sorted_flats:
            c = Client.objects.filter(building_id=building_id, apartment=f).first()
            result.append({
                'id': c.id if c else 0,
                'label': f,
                'sub': c.name if c else '',
            })
        return Response(result)


    @action(detail=True, methods=['get'])
    def erc_payments(self, request, pk=None):
        """Возвращает историю платежей ЕРЦ для клиента (по personal_account_number)."""
        client = self.get_object()
        if not client.personal_account_number:
            return Response([])

        from .models import ErcBillingRecord
        records = ErcBillingRecord.objects.filter(
            account__account_number=client.personal_account_number
        ).order_by('-period')

        from .serializers import ErcBillingRecordSerializer
        return Response(ErcBillingRecordSerializer(records, many=True).data)

    @staticmethod
    def _can_mark_debt(user):
        """Отметить «долг оплачен» может диспетчер, кассир, бухгалтер, руководство."""
        if not getattr(user, 'is_authenticated', False):
            return False
        if getattr(user, 'is_superuser', False):
            return True
        role = getattr(getattr(user, 'profile', None), 'role', '')
        if role in ('admin', 'dispatcher', 'cashier', 'accountant',
                    'general_director', 'executive_director', 'tech_director',
                    'supervisor', 'secretary'):
            return True
        from .permissions import user_has
        return user_has(user, 'payments_view') or user_has(user, 'clients_edit')

    @action(detail=True, methods=['post'], url_path='mark_debt_paid')
    def mark_debt_paid(self, request, pk=None):
        """Отметить, что долг по ЕРЦ оплачен (с комментарием и суммой)."""
        client = self.get_object()
        if not self._can_mark_debt(request.user):
            return Response({'error': 'Отмечать оплату долга могут диспетчер, кассир или бухгалтер'},
                            status=403)

        from .finance_service import debt_info
        info = debt_info(client)
        comment = (request.data.get('comment') or '').strip()
        if not comment:
            return Response({'error': 'Укажите комментарий: когда и сколько оплачено'}, status=400)

        amount = request.data.get('amount')
        if amount in (None, ''):
            amount = info.get('debt') or None
        try:
            amount_val = Decimal(str(amount).replace(',', '.')) if amount not in (None, '') else None
        except Exception:
            amount_val = None

        client.erc_debt_paid_at = timezone.now()
        client.erc_debt_paid_by = request.user
        client.erc_debt_paid_comment = comment
        client.erc_debt_paid_amount = amount_val
        client.save(update_fields=[
            'erc_debt_paid_at', 'erc_debt_paid_by', 'erc_debt_paid_comment',
            'erc_debt_paid_amount',
        ])
        return Response({'ok': True, 'debt': debt_info(client)})

    @action(detail=True, methods=['post'], url_path='reset_debt_paid')
    def reset_debt_paid(self, request, pk=None):
        """Снять отметку «долг оплачен»."""
        client = self.get_object()
        if not self._can_mark_debt(request.user):
            return Response({'error': 'Недостаточно прав'}, status=403)
        client.erc_debt_paid_at = None
        client.erc_debt_paid_by = None
        client.erc_debt_paid_comment = ''
        client.erc_debt_paid_amount = None
        client.save(update_fields=[
            'erc_debt_paid_at', 'erc_debt_paid_by', 'erc_debt_paid_comment',
            'erc_debt_paid_amount',
        ])
        from .finance_service import debt_info
        return Response({'ok': True, 'debt': debt_info(client)})


    @action(detail=False, methods=['get'])
    def address_suggest(self, request):
        """Адресные подсказки через DaData. Параметр: ?q=улица Ленина"""
        import requests
        q = request.query_params.get('q', '').strip()
        if len(q) < 3:
            return Response([])

        settings = SystemSettings.objects.first()
        token = settings.dadata_token if settings else ''
        if not token:
            return Response([])

        try:
            resp = requests.post(
                'https://suggestions.dadata.ru/suggestions/api/4_1/rs/suggest/address',
                json={'query': q, 'count': 7},
                headers={
                    'Content-Type': 'application/json',
                    'Accept': 'application/json',
                    'Authorization': f'Token {token}'
                },
                timeout=5
            )
            data = resp.json()
            suggestions = []
            for s in data.get('suggestions', []):
                suggestions.append({
                    'value': s.get('value', ''),
                    'unrestricted_value': s.get('unrestricted_value', ''),
                    'data': {
                        'city': s.get('data', {}).get('city', ''),
                        'street': s.get('data', {}).get('street', ''),
                        'house': s.get('data', {}).get('house', ''),
                        'flat': s.get('data', {}).get('flat', ''),
                    }
                })
            return Response(suggestions)
        except Exception:
            return Response([])



class EquipmentViewSet(viewsets.ModelViewSet):
    queryset = Equipment.objects.all()
    serializer_class = EquipmentSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['client', 'status', 'equipment_type']
    search_fields = ['name', 'serial_number']

    def get_queryset(self):
        queryset = Equipment.objects.all()
        user = self.request.user

        # Ограничение по району — только для мастеров и монтажников
        from .permissions import region_scope
        region = region_scope(user)
        if region:
            return queryset.filter(client__region=region)

        return queryset


class OrderViewSet(viewsets.ModelViewSet):
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'order_type', 'priority', 'master', 'region', 'client', 'is_problem']
    search_fields = ['number', 'address', 'description', 'city', 'street_name', 'client__name']
    ordering_fields = ['created_at', 'priority', 'status', 'cost', 'master__user__last_name', 'region__name', 'address', 'city', 'street_name', 'number', 'order_type']

    @action(detail=True, methods=['post'])
    def geocode(self, request, pk=None):
        """Определить координаты адреса заявки (DaData) для навигатора.

        Возвращает lat/lon и сохраняет их в заявке, чтобы мастеру не приходилось
        ждать геокодирования при каждом нажатии «Маршрут».
        """
        order = self.get_object()
        force = str(request.data.get('force', '')).lower() in ('1', 'true', 'yes')

        if order.latitude and order.longitude and not force:
            return Response({'success': True, 'latitude': order.latitude,
                             'longitude': order.longitude, 'cached': True})

        raw = (order.address or '').strip()
        if not raw:
            parts = [order.city, order.street_name]
            if order.house_number:
                parts.append(f'д. {order.house_number}')
                if order.building_number:
                    parts.append(f'к{order.building_number}')
            raw = ', '.join([p for p in parts if p])

        if not raw:
            return Response({'success': False, 'error': 'У заявки не заполнен адрес'}, status=400)

        from .geocode_service import geocode_address, extract_hints
        client_addr = ''
        try:
            client_addr = (order.client.address if order.client else '') or ''
        except Exception:
            client_addr = ''
        hints = extract_hints(order.address or '', client_addr)
        found = geocode_address(
            city=order.city or '',
            street=order.street_name or '',
            house=order.house_number or '',
            building=order.building_number or '',
            full_address=order.address or client_addr,
            hints=hints,
        )
        if not found:
            return Response({
                'success': False,
                'error': 'Не удалось точно определить координаты адреса. '
                         'Проверьте город, улицу, номер дома и район.',
                'address': raw,
            })

        lat, lon, normalized = found
        order.latitude = lat
        order.longitude = lon
        order.save(update_fields=['latitude', 'longitude'])
        return Response({
            'success': True, 'latitude': lat, 'longitude': lon,
            'normalized': normalized, 'cached': False,
        })

    @action(detail=True, methods=['get'])
    def same_address(self, request, pk=None):
        """Другие заявки по тому же дому — предупреждение мастеру."""
        order = self.get_object()
        qs = Order.objects.exclude(id=order.id).exclude(status__in=['cancelled', 'confirmed'])

        if order.building_id:
            qs = qs.filter(building_id=order.building_id)
        elif order.address:
            qs = qs.filter(address__iexact=order.address.strip())
        else:
            return Response({'count': 0, 'orders': []})

        total = qs.count()
        items = []
        for o in qs.select_related('master__user').order_by('-created_at')[:20]:
            items.append({
                'id': o.id,
                'number': o.number,
                'status': o.status,
                'status_display': o.get_status_display(),
                'apartment': o.apartment,
                'master_name': (o.master.user.get_full_name() or o.master.user.username) if o.master else '',
                'created_at': o.created_at.isoformat(),
            })
        return Response({'count': total, 'orders': items})

    def get_queryset(self):
        from django.db.models import Prefetch
        queryset = Order.objects.select_related(
            'client', 'client__building', 'client__entrance', 'master__user',
            'region', 'equipment', 'building',
            'building_entrance__building__management_company_fk',
            'management_company', 'problem_by', 'control_by', 'controller',
            'postponed_by', 'created_by', 'confirmed_by', 'parent_order',
        ).prefetch_related(
            'helpers',
            Prefetch('media', queryset=OrderMedia.objects.select_related('uploaded_by')),
            Prefetch('history', queryset=OrderHistory.objects.select_related('changed_by')),
            'estimates', 'linked_orders',
            Prefetch('issue_orders',
                     queryset=IssueOrder.objects.select_related('master__user')
                     .prefetch_related('items__inventory_item')),
            Prefetch('inventory_debts',
                     queryset=MasterInventoryDebt.objects.select_related(
                         'master__user', 'submitted_by', 'accepted_by')),
            Prefetch('ordermaterial_set', queryset=OrderMaterial.objects.select_related('item')),
        )
        user = self.request.user

        if not user.is_authenticated:
            return Order.objects.none()

        try:
            profile = user.profile
        except UserProfile.DoesNotExist:
            return Order.objects.none()

        role = profile.role

        # ИСПОЛНИТЕЛЬ (мастер/монтажник) видит только свои заявки.
        # Проверяется до любых прав: иначе выданное когда-то право
        # orders_view_all открывает мастеру чужие заявки.
        from .permissions import effective_permissions, is_executor
        if is_executor(user):
            try:
                master = user.master_profile
                queryset = queryset.filter(Q(master=master) | Q(helpers=user)).distinct()
            except Master.DoesNotExist:
                return Order.objects.none()
        # Право «видеть все заявки» — базовое у роли или выданное персонально
        elif 'orders_view_all' in effective_permissions(user):
            pass
        # Инженер без права «все заявки» — заявки где нужна помощь, он мастер или помощник
        elif role == 'engineer':
            queryset = queryset.filter(
                Q(status='need_help') | Q(master__user=user) | Q(helpers=user)
            )
        else:
            # Помощники в любых ролях видят свои заявки
            queryset = queryset.filter(Q(helpers=user) | Q(master__user=user)).distinct()

        return self._apply_tab_filter(queryset)

    def _apply_tab_filter(self, queryset):
        """Вкладки списка заявок: active | closed | problem | control."""
        tab = (self.request.query_params.get('tab') or '').strip()
        if tab == 'closed':
            return queryset.filter(status__in=['confirmed', 'cancelled'])
        if tab == 'problem':
            return queryset.filter(is_problem=True)
        if tab == 'control':
            return queryset.filter(is_on_control=True)
        if tab == 'active':
            return queryset.exclude(status__in=['confirmed', 'cancelled']) \
                           .exclude(is_problem=True).exclude(is_on_control=True)
        return queryset

    @action(detail=False, methods=['get'], url_path='tab_counts')
    def tab_counts(self, request):
        """Счётчики вкладок списка заявок."""
        base = self.get_queryset()
        date_from = (request.query_params.get('date_from') or '').strip()
        date_to = (request.query_params.get('date_to') or '').strip()
        if date_from:
            base = base.filter(created_at__date__gte=date_from)
        if date_to:
            base = base.filter(created_at__date__lte=date_to)
        return Response({
            'active': base.exclude(status__in=['confirmed', 'cancelled'])
                            .exclude(is_problem=True).exclude(is_on_control=True).count(),
            'closed': base.filter(status__in=['confirmed', 'cancelled']).count(),
            'problem': base.filter(is_problem=True).count(),
            'control': base.filter(is_on_control=True).count(),
        })

    @action(detail=True, methods=['post'], url_path='set_control')
    def set_control(self, request, pk=None):
        """Поставить заявку на контроль (ждём документы/оплату/решение)."""
        order = self.get_object()
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            return Response({'error': 'Укажите, что контролируем'}, status=400)

        controller = None
        controller_id = request.data.get('controller_id')
        if controller_id:
            try:
                controller = User.objects.filter(id=int(controller_id)).first()
            except (TypeError, ValueError):
                controller = None
        if not controller:
            controller = request.user

        order.is_on_control = True
        order.control_reason = reason
        order.control_at = timezone.now()
        order.control_by = request.user
        order.controller = controller
        order.control_reminder_sent_at = None
        order.save(update_fields=[
            'is_on_control', 'control_reason', 'control_at', 'control_by',
            'controller', 'control_reminder_sent_at',
        ])
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=order.status, new_status=order.status,
            notes=f'🟡 Поставлена на контроль: {reason} '
                  f'(контролирует: {controller.get_full_name() or controller.username})',
        )
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'], url_path='remove_control')
    def remove_control(self, request, pk=None):
        """Снять заявку с контроля."""
        order = self.get_object()
        if not order.is_on_control:
            return Response({'error': 'Заявка не на контроле'}, status=400)
        order.is_on_control = False
        order.control_reason = ''
        order.control_at = None
        order.control_by = None
        order.controller = None
        order.control_reminder_sent_at = None
        order.save(update_fields=[
            'is_on_control', 'control_reason', 'control_at', 'control_by',
            'controller', 'control_reminder_sent_at',
        ])
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=order.status, new_status=order.status,
            notes='Снята с контроля',
        )
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'], url_path='postpone')
    def postpone(self, request, pk=None):
        """Перенести заявку на другую дату с указанием причины."""
        order = self.get_object()
        reason = (request.data.get('reason') or '').strip()
        scheduled_raw = request.data.get('scheduled_at')
        if not scheduled_raw:
            return Response({'error': 'Укажите новую дату'}, status=400)
        if not reason:
            return Response({'error': 'Укажите причину переноса'}, status=400)

        from django.utils.dateparse import parse_datetime
        from datetime import datetime
        scheduled = parse_datetime(str(scheduled_raw))
        if scheduled is None:
            try:
                scheduled = datetime.fromisoformat(str(scheduled_raw).replace('Z', '+00:00'))
            except ValueError:
                scheduled = None
        if scheduled is None:
            return Response({'error': 'Некорректная дата'}, status=400)
        if timezone.is_naive(scheduled):
            scheduled = timezone.make_aware(scheduled)

        old_scheduled = order.scheduled_at
        order.scheduled_at = scheduled
        order.postpone_reason = reason
        order.postponed_at = timezone.now()
        order.postponed_by = request.user
        order.save(update_fields=['scheduled_at', 'postpone_reason', 'postponed_at', 'postponed_by'])
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=order.status, new_status=order.status,
            notes=f'📅 Заявка перенесена на {timezone.localtime(scheduled).strftime("%d.%m.%Y %H:%M")}. '
                  f'Причина: {reason}',
        )
        return Response(OrderSerializer(order).data)

    def create(self, request, *args, **kwargs):
        # Долг по ЕРЦ больше не блокирует приём заявок —
        # в карточке клиента только показывается предупреждение
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = serializer.save(created_by=request.user)

        # Создаем запись в истории
        helper_names = ', '.join(
            u.get_full_name() or u.username for u in order.helpers.all()
        )
        OrderHistory.objects.create(
            order=order,
            changed_by=request.user,
            old_status='',
            new_status=order.status,
            notes=f'Помощники: {helper_names}' if helper_names else '',
        )

        # Уведомляем диспетчеров и админов о новой заявке (в фоне)
        initiator_id = request.user.id
        order_number = order.number
        order_type_label = order.get_order_type_display()
        order_address = order.address or order.full_address

        def _notify_new_order():
            from django.contrib.auth.models import User
            staff_users = User.objects.filter(
                profile__role__in=['admin', 'dispatcher', 'secretary', 'operator']
            ).exclude(id=initiator_id)
            for u in staff_users:
                try:
                    send_push_notification(
                        u.id,
                        '🆕 Новая заявка',
                        f'#{order_number} — {order_type_label}, {order_address}'
                    )
                except Exception:
                    pass

        run_in_background(_notify_new_order)

        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _reset_sla_after_reassign(order):
        """Смена мастера — регламентный срок начинается заново от момента назначения."""
        if not order.master_id:
            return None
        try:
            from . import sla as sla_module
            new_due = sla_module.compute_due_at(timezone.now(), order.priority)
            order.sla_due_at = new_due
            order.sla_reminder_sent_at = None
            order.sla_escalated_at = None
            order.save(update_fields=['sla_due_at', 'sla_reminder_sent_at', 'sla_escalated_at'])
            return new_due
        except Exception:
            return None

    @action(detail=True, methods=['post'])
    def extend_sla(self, request, pk=None):
        """Продлить регламентный срок заявки (диспетчер / руководитель).

        Тело: {hours: 24, reason: '...'} или {due_at: 'ISO-дата', reason: '...'}
        """
        order = self.get_object()
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            return Response({'error': 'Укажите причину продления срока'}, status=400)
        if order.status in ('completed', 'confirmed', 'cancelled'):
            return Response({'error': 'Заявка уже закрыта — срок продлить нельзя'}, status=400)

        from . import sla as sla_module
        cfg = sla_module.get_config()
        now = timezone.now()
        old_due = sla_module.ensure_due_at(order)

        hours_raw = request.data.get('hours')
        due_raw = request.data.get('due_at')
        new_due = None

        if due_raw:
            from django.utils.dateparse import parse_datetime
            from datetime import datetime as _dt
            parsed = parse_datetime(str(due_raw))
            if parsed is None:
                try:
                    parsed = _dt.fromisoformat(str(due_raw).replace('Z', '+00:00'))
                except ValueError:
                    parsed = None
            if parsed is None:
                return Response({'error': 'Некорректная дата срока'}, status=400)
            if timezone.is_naive(parsed):
                parsed = timezone.make_aware(parsed)
            new_due = parsed
        elif hours_raw not in (None, ''):
            try:
                hours = float(hours_raw)
            except (TypeError, ValueError):
                return Response({'error': 'Некорректное количество часов'}, status=400)
            if hours <= 0:
                return Response({'error': 'Часы должны быть больше нуля'}, status=400)
            base = old_due if (old_due and old_due > now) else now
            new_due = sla_module.add_working_hours(base, hours, cfg)
        else:
            return Response({'error': 'Укажите часы (hours) или новую дату (due_at)'}, status=400)

        if new_due <= now:
            return Response({'error': 'Новый срок должен быть в будущем'}, status=400)

        order.sla_due_at = new_due
        order.sla_reminder_sent_at = None
        order.sla_escalated_at = None
        order.save(update_fields=['sla_due_at', 'sla_reminder_sent_at', 'sla_escalated_at'])

        old_label = timezone.localtime(old_due).strftime('%d.%m.%Y %H:%M') if old_due else '—'
        new_label = timezone.localtime(new_due).strftime('%d.%m.%Y %H:%M')
        OrderHistory.objects.create(
            order=order,
            changed_by=request.user,
            old_status=order.status,
            new_status=order.status,
            notes=f'⏱ Срок по регламенту продлён: {old_label} → {new_label}. Причина: {reason}',
        )
        return Response(OrderSerializer(order).data)

    @staticmethod
    def _shift_check(request):
        """Мастер/монтажник может работать с заявкой только при открытой смене.

        Возвращает Response с ошибкой, если смена закрыта, иначе None.
        """
        from .permissions import is_executor
        if not is_executor(request.user):
            return None
        profile = getattr(request.user, 'profile', None)
        if profile is None or getattr(profile, 'is_on_shift', False):
            return None
        return Response(
            {
                'error': 'Смена не открыта. Откройте смену, чтобы приступить к заявке.',
                'shift_required': True,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = OrderUpdateSerializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)

        new_status = request.data.get('status', instance.status)
        user = request.user

        from .permissions import effective_permissions, is_executor
        has_confirm = 'orders_confirm' in effective_permissions(user)

        # Подтверждать заявку может любой сотрудник с правом «Подтверждение заявок»
        if new_status == 'confirmed' and not has_confirm:
            return Response(
                {'error': 'Нет права «Подтверждение заявок». Обратитесь к администратору.'},
                status=status.HTTP_403_FORBIDDEN
            )

        # Исполнитель не может редактировать выполненную заявку до подтверждения
        if instance.status == 'completed' and is_executor(user) and not has_confirm:
            return Response(
                {'error': 'Выполненная заявка недоступна для редактирования. Ожидайте подтверждения.'},
                status=status.HTTP_403_FORBIDDEN
            )

        old_status = instance.status
        old_master_id = instance.master_id
        old_priority = instance.priority
        notes = (request.data.get('notes') or '').strip()
        new_status_value = request.data.get('status') or instance.status

        # Работа по заявке (принять / начать / на паузу / выполнить) — только при открытой смене.
        # Смотреть заявки можно и без смены.
        if new_status_value != old_status and new_status_value in (
            'accepted', 'in_progress', 'paused', 'need_help', 'completed',
        ):
            shift_error = self._shift_check(request)
            if shift_error is not None:
                return shift_error

        # Проверки — ДО сохранения. Раньше статус уже записывался в БД,
        # а потом возвращалась ошибка 400: приложение показывало сбой,
        # хотя заявка фактически менялась.
        if new_status_value != old_status:
            if new_status_value == 'paused' and not notes:
                return Response(
                    {'error': 'Для статуса "На паузе" обязательно укажите причину (notes)'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if new_status_value == 'completed':
                if not notes:
                    return Response(
                        {'error': 'Для завершения заявки обязательно оставьте комментарий о проделанной работе'},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                if instance.photo_report_required and not instance.media.exists():
                    from .permissions import is_executor as _is_executor_photo
                    # Фотоотчёт обязателен для исполнителя; руководство/диспетчер
                    # может закрыть заявку без него (факт фиксируется в истории)
                    if _is_executor_photo(user):
                        return Response(
                            {'error': 'Для этой заявки требуется фото/видео отчёт. Прикрепите файлы перед завершением.'},
                            status=status.HTTP_400_BAD_REQUEST
                        )
                    notes = (notes + '\n⚠️ Закрыто без фотоотчёта (сотрудник с правом подтверждения)').strip()
                # Регламент: просроченную заявку мастер закрывает только с причиной
                late_reason = (request.data.get('late_reason') or '').strip()
                from .permissions import is_executor as _is_executor
                if not late_reason and _is_executor(user):
                    try:
                        from . import sla as sla_module
                        due = sla_module.ensure_due_at(instance)
                        if due and timezone.now() > due:
                            hours_late = round(sla_module.working_hours_between(due, timezone.now()), 1)
                            return Response({
                                'error': f'Заявка просрочена на {hours_late} раб. ч. Укажите причину просрочки.',
                                'require_late_reason': True,
                                'hours_late': hours_late,
                            }, status=status.HTTP_400_BAD_REQUEST)
                    except Exception:
                        pass

        order = serializer.save()

        # Смена приоритета меняет регламентный срок
        if order.priority != old_priority:
            try:
                from . import sla as sla_module
                order.sla_due_at = sla_module.compute_due_at(order.created_at, order.priority)
                order.save(update_fields=['sla_due_at'])
            except Exception:
                pass

        # Если статус изменился, создаем запись в истории
        if old_status != order.status:
            # Авто-захват GPS из трекера мастера, если не переданы явно
            master_lat = request.data.get('master_lat')
            master_lon = request.data.get('master_lon')
            if (not master_lat or not master_lon) and order.master:
                try:
                    device = order.master.traccar_device
                    if device and device.last_latitude is not None:
                        master_lat = device.last_latitude
                        master_lon = device.last_longitude
                except Exception:
                    pass

            OrderHistory.objects.create(
                order=order,
                changed_by=request.user,
                old_status=old_status,
                new_status=order.status,
                notes=(notes + (f'\n⏰ Причина просрочки: {order.late_reason}' if order.late_reason else '')).strip(),
                master_lat=master_lat,
                master_lon=master_lon,
            )

            # Отметка из мобильного приложения — сразу в трек мастера
            if master_lat and master_lon and order.master:
                try:
                    from .models import MasterTrackPoint
                    MasterTrackPoint.objects.get_or_create(
                        master=order.master, source='app',
                        recorded_at=timezone.now().replace(microsecond=0),
                        defaults={'latitude': float(master_lat), 'longitude': float(master_lon)},
                    )
                except (TypeError, ValueError):
                    pass

            # === Уведомления о смене статуса ===
            status_labels = {
                'assigned': '👨‍🔧 Назначена',
                'accepted': '✅ Принята',
                'in_progress': '🔧 В работе',
                'paused': '⏸️ На паузе',
                'need_help': '🆘 Требуется помощь',
                'completed': '✔️ Выполнена',
                'confirmed': '🎯 Подтверждена',
                'cancelled': '❌ Отменена',
            }
            status_label = status_labels.get(order.status, order.status)
            notification_title = f'Заявка #{order.number}: {status_label}'
            notification_body = f'{order.address or order.full_address}'
            if notes:
                notification_body += f' — {notes[:80]}'

            # Уведомления — в фоне: внешние API могут отвечать десятки секунд,
            # а ответ приложению нужен сразу после сохранения.
            staff_roles = ['admin', 'dispatcher', 'chief_engineer', 'tech_director',
                          'executive_director', 'general_director', 'supervisor',
                          'secretary', 'clerk']
            initiator_id = request.user.id
            order_id = order.id
            order_number = order.number
            order_status = order.status
            notif_title = notification_title
            notif_body = notification_body
            important = order.status in ('need_help',)
            notify_assigned_master_id = (
                order.master.user_id if order.status == 'assigned' and order.master_id else None
            )

            def _notify_status_change():
                from django.contrib.auth.models import User
                staff_users = User.objects.filter(
                    profile__role__in=staff_roles
                ).exclude(id=initiator_id)
                for u in staff_users:
                    try:
                        send_push_notification(
                            u.id, notif_title, notif_body,
                            data={
                                'type': 'order_status',
                                'order_id': order_id,
                                'order_number': order_number,
                                'status': order_status,
                                'important': important,
                            }
                        )
                    except Exception:
                        pass
                if notify_assigned_master_id:
                    try:
                        send_push_notification(
                            notify_assigned_master_id,
                            f'🔔 Вам назначена заявка #{order_number}',
                            notif_body,
                            data={'type': 'order_assigned', 'order_id': order_id, 'order_number': order_number}
                        )
                    except Exception:
                        pass

            run_in_background(_notify_status_change)

            now = timezone.now()
            status_time_map = {
                'assigned': 'assigned_at',
                'accepted': 'accepted_at',
                'in_progress': 'started_at',
                'paused': 'paused_at',
                'completed': 'completed_at',
                'confirmed': 'confirmed_at',
            }

            field = status_time_map.get(order.status)
            if field and not getattr(order, field):
                setattr(order, field, now)

            # GPS-позиция мастера при смене статуса
            master_lat = request.data.get('master_lat')
            master_lon = request.data.get('master_lon')

            # Если заявка подтверждена — запоминаем, кто подтвердил
            if order.status == 'confirmed' and not order.confirmed_by:
                order.confirmed_by = request.user

            order.save()

        # Каскадное закрытие: если заявка завершена/отменена/подтверждена → дочерние тоже
        if order.status in ('completed', 'confirmed', 'cancelled') and order.linked_orders.exists():
            linked = order.linked_orders.exclude(status__in=('completed', 'confirmed', 'cancelled'))
            for child in linked:
                child.status = order.status
                now = timezone.now()
                if order.status == 'completed':
                    child.completed_at = now
                elif order.status == 'confirmed':
                    child.confirmed_at = now
                    child.confirmed_by = request.user
                child.save()
                OrderHistory.objects.create(
                    order=child, changed_by=request.user,
                    old_status=old_status, new_status=order.status,
                    notes=f'Автоматически: главная заявка #{order.number} закрыта'
                )
            print(f'[Orders] Cascaded close: {linked.count()} children for #{order.number}')

        # Если переназначили мастера — регламентный срок начинается заново
        if order.master_id and order.master_id != old_master_id:
            try:
                old_master_name = str(Master.objects.get(id=old_master_id)) if old_master_id else '—'
            except Master.DoesNotExist:
                old_master_name = '—'
            note = f'Мастер переназначен: {old_master_name} → {order.master}'
            if old_master_id:
                new_due = self._reset_sla_after_reassign(order)
                if new_due:
                    note += ('\n⏱ Регламентный срок пересчитан: '
                             + timezone.localtime(new_due).strftime('%d.%m.%Y %H:%M'))
            OrderHistory.objects.create(
                order=order,
                changed_by=request.user,
                old_status=old_status,
                new_status=order.status,
                notes=note
            )

        return Response(OrderSerializer(order).data)

    @action(detail=False, methods=['get'])
    def print_view(self, request):
        """HTML-страница для печати заявок с фильтрами.
        Параметры: ?master_id=N&status=new,assigned&date_from=...&date_to=...
        """
        qs = Order.objects.select_related('master__user', 'client', 'region').all()

        master_id = request.query_params.get('master_id', '').strip()
        statuses = request.query_params.get('status', '').strip()
        date_from = request.query_params.get('date_from', '').strip()
        date_to = request.query_params.get('date_to', '').strip()

        if master_id:
            qs = qs.filter(master_id=int(master_id))
        if statuses:
            qs = qs.filter(status__in=statuses.split(','))
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        orders = qs.exclude(status__in=['cancelled', 'confirmed']).order_by('master__user__last_name', '-priority', '-created_at')

        master_name = ''
        if master_id:
            try:
                m = Master.objects.get(id=int(master_id))
                master_name = m.user.get_full_name() or m.user.username
            except Master.DoesNotExist:
                pass

        from datetime import date
        today = date.today().strftime('%d.%m.%Y')

        rows = ''
        for idx, o in enumerate(orders, 1):
            master_label = o.master.user.get_full_name() or o.master.user.username if o.master else '—'
            client_label = o.client.name if o.client else '—'
            client_phone = o.client.phone if o.client else (o.client_info if hasattr(o, 'client_info') else '')
            desc = (o.description or '')[:150]
            rows += f'''
            <tr>
                <td style="text-align:center;">{idx}</td>
                <td>{o.number}</td>
                <td>{client_label}<br><span style="color:#1677ff;">{client_phone}</span></td>
                <td>{o.address or o.full_address}</td>
                <td style="text-align:center;">{o.get_order_type_display()}</td>
                <td>{desc}</td>
                <td style="text-align:center;">{o.get_status_display()}</td>
                <td>{master_label}</td>
                <td style="text-align:right;">{o.cost or 0:.0f} ₽</td>
            </tr>'''

        title = f'Заявки на {today}'
        if master_name:
            title += f' — мастер: {master_name}'

        html = f'''<!DOCTYPE html>
<html lang="ru">
<head><meta charset="utf-8"><title>{title}</title>
<style>
@page {{ size: A4 landscape; margin: 8mm; }}
@media print {{
  body {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .no-print {{ display: none !important; }}
}}
body {{ font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 8pt; color: #333; }}
h1 {{ font-size: 13pt; margin: 0 0 8px; color: #1a3e60; }}
table {{ width: 100%; border-collapse: collapse; }}
th {{ background: #1a3e60; color: #fff; padding: 4px 3px; font-size: 7pt; }}
td {{ padding: 3px; border-bottom: 1px solid #ddd; font-size: 7pt; vertical-align: top; }}
tr:nth-child(even) {{ background: #f9f9f9; }}
.footer {{ margin-top: 12px; font-size: 7pt; color: #999; }}
.signature-row {{ margin-top: 24px; display: flex; justify-content: space-between; }}
.signature-row div {{ width: 45%; border-top: 1px solid #000; padding-top: 4px; font-size: 8pt; }}
.print-btn {{ position: fixed; top: 10px; right: 10px; padding: 8px 14px; background: #1a3e60; color: #fff; border: none; border-radius: 6px; cursor: pointer; font-size: 12px; z-index: 999; }}
.print-btn:hover {{ opacity: .9; }}
</style></head>
<body>
<button class="print-btn no-print" onclick="window.print()">🖨️ Печать</button>
<h1>{title}</h1>
<p style="color:#888;font-size:7pt;">Всего заявок: {len(orders)}</p>
<table>
    <tr><th>№</th><th>Номер</th><th>Клиент / Тел.</th><th>Адрес</th><th>Тип</th><th>Описание</th><th>Статус</th><th>Мастер</th><th>Сумма</th></tr>
    {rows}
</table>
<div class="signature-row">
    <div>Мастер: _____________________</div>
    <div>Диспетчер: _____________________</div>
</div>
<div class="footer">Дата печати: {today} · Видео Сервис CRM</div>
</body></html>'''

        return Response({'html': html, 'count': len(orders)})
        """Календарь: заявки с датой scheduled_at"""
        user = request.user
        qs = Order.objects.filter(scheduled_at__isnull=False).exclude(status__in=['cancelled', 'confirmed'])
        from .permissions import user_has
        if not user_has(user, 'orders_view_all'):
            try:
                master = user.master_profile
                qs = qs.filter(master=master)
            except Master.DoesNotExist:
                qs = qs.filter(helpers=user)
        return Response([{
            'id': o.id, 'number': o.number, 'order_type': o.order_type,
            'status': o.status,
            'address': o.address or o.full_address,
            'master': o.master.user.get_full_name() or o.master.user.username if o.master else None,
            'client': o.client.name if o.client else None,
            'scheduled_at': o.scheduled_at.isoformat() if o.scheduled_at else None,
            'priority': o.priority,
        } for o in qs.order_by('scheduled_at')])

    @action(detail=True, methods=['post'])
    def link_orders(self, request, pk=None):
        """Объединить дочерние заявки в эту (главную)."""
        order = self.get_object()
        child_ids = request.data.get('child_ids', [])
        reason = request.data.get('reason', '')
        if not child_ids:
            return Response({'error': 'Укажите child_ids — список ID заявок для объединения'}, status=400)

        # Привязываем заявки к этой
        linked = Order.objects.filter(id__in=child_ids).exclude(id=order.id).exclude(
            parent_order__isnull=False  # уже привязанные не трогаем
        )

        # Пишем историю в каждую дочернюю заявку
        for child in linked:
            OrderHistory.objects.create(
                order=child, changed_by=request.user,
                old_status=child.status, new_status=child.status,
                notes=f'🔗 Объединена с заявкой #{order.number}' + (f': {reason}' if reason else '')
            )
        # История в главной
        child_nums = ', '.join(f'#{o.number}' for o in linked)
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=order.status, new_status=order.status,
            notes=f'🔗 Объединены заявки: {child_nums}' + (f' — {reason}' if reason else '')
        )

        count = linked.update(parent_order=order)

        # Назначаем того же мастера, если у главной есть
        if order.master:
            linked.filter(master__isnull=True).update(master=order.master)

        return Response({'ok': True, 'linked_count': count})

    @action(detail=True, methods=['post'])
    def unlink_orders(self, request, pk=None):
        """Отвязать все дочерние заявки от этой."""
        order = self.get_object()
        children = list(order.linked_orders.all())
        for child in children:
            OrderHistory.objects.create(
                order=child, changed_by=request.user,
                old_status=child.status, new_status=child.status,
                notes=f'🔗 Отвязана от заявки #{order.number}'
            )
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=order.status, new_status=order.status,
            notes=f'🔗 Дочерние заявки отвязаны ({len(children)} шт.)'
        )
        count = order.linked_orders.update(parent_order=None)
        return Response({'ok': True, 'unlinked_count': count})

    @action(detail=False, methods=['get'])
    def find_similar(self, request):
        """Поиск похожих открытых заявок по дому/подъезду."""
        building_id = request.query_params.get('building_id')
        entrance = request.query_params.get('entrance', '')
        city = request.query_params.get('city', '')
        street = request.query_params.get('street_name', '')
        house = request.query_params.get('house_number', '')

        if not building_id and not (city and street and house):
            return Response([], status=200)

        qs = Order.objects.exclude(status__in=['completed', 'confirmed', 'cancelled']).exclude(
            parent_order__isnull=False
        )

        if building_id:
            qs = qs.filter(building_id=building_id)
        elif city and street and house:
            qs = qs.filter(city__iexact=city, street_name__iexact=street, house_number__iexact=house)

        if entrance:
            qs = qs.filter(entrance=entrance)

        results = qs.order_by('-created_at')[:10]
        return Response([{
            'id': o.id, 'number': o.number, 'status': o.status,
            'order_type': o.get_order_type_display(), 'address': o.address,
            'description': o.description[:100], 'apartment': o.apartment,
            'created_at': o.created_at.isoformat() if o.created_at else None,
        } for o in results])

    @action(detail=True, methods=['post'])
    def assign(self, request, pk=None):
        """Назначить заявку сотруднику (мастер, монтажник, инженер и др.)"""
        order = self.get_object()
        master_id = request.data.get('master_id')  # старый параметр
        user_id = request.data.get('user_id')  # новый параметр — любой сотрудник
        scheduled_at = request.data.get('scheduled_at')

        master = None
        assigned_name = 'Неизвестный'

        # Поддержка user_id (любой сотрудник)
        if user_id:
            try:
                assigned_user = User.objects.get(id=user_id)
                # Ищем или создаём Master для этого пользователя
                master, _ = Master.objects.get_or_create(
                    user=assigned_user,
                    defaults={'phone': getattr(assigned_user.profile, 'phone', ''), 'region': Region.objects.first()}
                )
                assigned_name = assigned_user.get_full_name() or assigned_user.username
            except User.DoesNotExist:
                return Response({'error': 'Сотрудник не найден'}, status=404)
        elif master_id:
            try:
                master = Master.objects.get(id=master_id)
                assigned_name = str(master)
            except Master.DoesNotExist:
                return Response({'error': 'Мастер не найден'}, status=404)
        else:
            return Response({'error': 'Не указан ID сотрудника (user_id или master_id)'}, status=400)

        old_status = order.status
        old_master_id = order.master_id
        order.master = master
        order.status = 'assigned'
        order.assigned_at = timezone.now()

        if scheduled_at:
            order.scheduled_at = scheduled_at

        if request.data.get('client_available_from'):
            order.client_available_from = request.data['client_available_from']
        if request.data.get('client_available_to'):
            order.client_available_to = request.data['client_available_to']
        order.save()

        assign_note = f'Заявка назначена: {assigned_name}'
        # Смена мастера на другого — регламентный срок начинается заново
        if old_master_id and old_master_id != order.master_id:
            try:
                old_master_name = str(Master.objects.get(id=old_master_id))
            except Master.DoesNotExist:
                old_master_name = '—'
            new_due = self._reset_sla_after_reassign(order)
            assign_note += f' (переназначение: {old_master_name} → {assigned_name})'
            if new_due:
                assign_note += ('\n⏱ Регламентный срок пересчитан: '
                                + timezone.localtime(new_due).strftime('%d.%m.%Y %H:%M'))

        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=old_status, new_status=order.status,
            notes=assign_note
        )

        # Уведомление сотруднику и клиенту — в фоне, чтобы не задерживать ответ
        notify_user_id = master.user_id if master else None
        notify_master_phone = master.phone if master else 'не указан'
        order_number = order.number
        order_type_label = order.get_order_type_display()
        order_address = order.address
        order_full_address = order.full_address
        client_id = order.client_id

        def _notify_assign():
            if notify_user_id:
                try:
                    send_push_notification(
                        notify_user_id,
                        'Новая заявка',
                        f'#{order_number} — {order_type_label}, {order_address}'
                    )
                except Exception:
                    pass
            if client_id:
                try:
                    from .max_service import notify_client_order_assigned
                    notify_client_order_assigned(
                        client_id=client_id,
                        order_number=order_number,
                        order_type=order_type_label,
                        address=order_full_address,
                        master_name=assigned_name,
                        master_phone=notify_master_phone,
                    )
                except Exception:
                    pass

        run_in_background(_notify_assign)

        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def notify_master(self, request, pk=None):
        """Повторно отправить уведомление мастеру (напоминание)."""
        order = self.get_object()
        if not order.master:
            return Response({'error': 'У заявки нет назначенного сотрудника'}, status=400)
        if order.status in ('completed', 'confirmed', 'cancelled'):
            return Response({'error': 'Заявка уже закрыта'}, status=400)

        send_push_notification(
            order.master.user_id,
            '📣 Напоминание о заявке',
            f'#{order.number} — {order.get_order_type_display()}, {order.address}',
            data={'order_id': order.id},
        )
        return Response({'ok': True, 'message': f'Уведомление отправлено мастеру {order.master}'})

    @action(detail=True, methods=['post'])
    def start(self, request, pk=None):
        """Начать выполнение заявки"""
        order = self.get_object()

        shift_error = self._shift_check(request)
        if shift_error is not None:
            return shift_error

        if order.status != 'assigned':
            return Response(
                {'error': 'Нельзя начать заявку, которая не назначена'},
                status=status.HTTP_400_BAD_REQUEST
            )

        old_status = order.status
        order.status = 'in_progress'
        order.started_at = timezone.now()
        order.save()

        OrderHistory.objects.create(
            order=order,
            changed_by=request.user,
            old_status=old_status,
            new_status=order.status,
            notes='Начато выполнение заявки'
        )

        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        """Завершить заявку"""
        order = self.get_object()

        shift_error = self._shift_check(request)
        if shift_error is not None:
            return shift_error

        if order.status not in ['assigned', 'in_progress']:
            return Response({'error': 'Нельзя завершить заявку в текущем статусе'}, status=400)

        old_status = order.status
        order.status = 'completed'
        order.completed_at = timezone.now()
        order.save()

        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=old_status, new_status=order.status,
            notes=request.data.get('notes', 'Заявка выполнена')
        )

        # Клиенту НЕ отправляем — ждём подтверждения диспетчером (confirm)

        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def receive_payment(self, request, pk=None):
        """Мастер принимает оплату от клиента (нал/безнал/перевод)"""
        order = self.get_object()
        amount = request.data.get('amount')
        method = request.data.get('payment_method', 'cash')
        if not amount:
            return Response({'error': 'Укажите amount'}, status=400)
        try:
            master = request.user.master_profile
        except Exception:
            return Response({'error': 'Только мастер может принимать оплату'}, status=403)
        # Создаём платёж
        payment = Payment.objects.create(
            order=order, amount=float(amount), payment_method=method,
            collected_by_master=master, collected_by_master_at=timezone.now(),
            is_submitted_to_office=False, received_by=request.user,
            cashier_confirmed=False,
        )
        # Наличные — деньги на руках у мастера до сдачи кассиру
        if method == 'cash':
            from .cash_views import ensure_cash_debt
            ensure_cash_debt(payment, master=master)
        return Response({'ok': True, 'payment_id': payment.id})

    @action(detail=True, methods=['post'])
    def submit_cash(self, request, pk=None):
        """Принять наличные по заявке в кассу (создаёт ПКО).'''"""
        from .permissions import user_has
        if not user_has(request.user, 'payments_manage'):
            return Response({'error': 'Принимать наличные может только кассир'}, status=403)
        debt = MasterCashDebt.objects.filter(order_id=pk, is_paid_to_office=False).select_related(
            'master', 'master__user', 'order', 'payment'
        ).first()
        if not debt:
            return Response({'error': 'Нет неоплаченного долга по этой заявке'}, status=404)
        from .cash_views import accept_master_debts
        receipt = accept_master_debts(debt.master, [debt], request.user,
                                      notes=(request.data.get('notes') or ''))
        return Response({'ok': True, 'receipt': receipt})

    @action(detail=True, methods=['post'])
    def return_item(self, request, pk=None):
        """Мастер сдаёт старое/сломанное оборудование на склад (ожидает приёмки кладовщиком)"""
        debt_id = request.data.get('debt_id')
        debt = None
        if debt_id:
            debt = MasterInventoryDebt.objects.filter(id=debt_id, is_returned=False).first()
        if not debt:
            debt = MasterInventoryDebt.objects.filter(order_id=pk, is_returned=False).first()
        if not debt:
            return Response({'error': 'Нет невозвращённого оборудования по этой заявке'}, status=404)
        debt.submitted_at = timezone.now()
        debt.submitted_by = request.user
        debt.condition = request.data.get('condition', 'broken')
        # Мастер вписывает серийный номер снятого оборудования при сдаче
        if request.data.get('serial_number'):
            debt.serial_number = request.data.get('serial_number')
        debt.notes = request.data.get('notes', debt.notes or '')
        debt.save()

        # Уведомление кладовщикам: мастер сдал старое оборудование
        dispatchers = User.objects.filter(profile__role__in=['admin', 'dispatcher'])
        for u in dispatchers:
            send_push_notification(u.id, '🔔 Мастер сдал старое оборудование',
                                   f'{debt.master.user.get_full_name()}: {debt.description}'
                                   + (f' (S/N: {debt.serial_number})' if debt.serial_number else '') + ' — ожидает приёмки',
                                   data={'type': 'debt_submitted', 'debt_id': debt.id})

        return Response({'ok': True, 'debt_id': debt.id, 'status': 'submitted'})

    @action(detail=True, methods=['post'])
    def accept_return(self, request, pk=None):
        """Кладовщик принимает сданное мастером оборудование — долг закрывается"""
        debt_id = request.data.get('debt_id')
        debt = MasterInventoryDebt.objects.filter(id=debt_id, is_returned=False).first() if debt_id else None
        if not debt:
            debt = MasterInventoryDebt.objects.filter(order_id=pk, is_returned=False).first()
        if not debt:
            return Response({'error': 'Нет оборудования к приёмке по этой заявке'}, status=404)
        debt.is_returned = True
        debt.returned_at = timezone.now()
        debt.accepted_by = request.user
        debt.condition = request.data.get('condition', debt.condition or 'broken')
        debt.save()
        # Отмечаем в IssueOrderItem, что старое возвращено
        IssueOrderItem.objects.filter(
            issue_order__order_id=pk,
            inventory_item=debt.item,
            need_return_old=True,
            old_item_returned=False,
        ).update(old_item_returned=True)

        # Перемещаем сданное оборудование: рабочее → на склад, остальное → в ремонт
        if debt.item:
            if debt.condition == 'working':
                InventoryMovement.objects.create(
                    item=debt.item, movement_type='return_from_master',
                    quantity=debt.quantity, master=debt.master,
                    performed_by=request.user,
                    notes=f'Приёмка старого оборудования по заявке {debt.order.number if debt.order else ""} (S/N: {debt.serial_number})'
                )
            else:
                # Сломанное/ремонтопригодное → в ремонт
                InventoryMovement.objects.create(
                    item=debt.item, movement_type='to_repair',
                    quantity=debt.quantity, master=debt.master,
                    performed_by=request.user,
                    notes=f'В ремонт: старое оборудование по заявке {debt.order.number if debt.order else ""} (S/N: {debt.serial_number})'
                )
        return Response({'ok': True, 'debt_id': debt.id, 'status': 'accepted'})

    @action(detail=True, methods=['post'])
    def add_material(self, request, pk=None):
        """Мастер добавляет материал, использованный из своего ЗИП, в заявку"""
        order = self.get_object()
        material_id = request.data.get('inventory_item_id')
        quantity = int(request.data.get('quantity', 1))
        source = request.data.get('source', 'master_zip')
        payment_type = request.data.get('payment_type', 'warranty')
        price = request.data.get('price')  # может быть null

        if not material_id:
            return Response({'error': 'Укажите inventory_item_id'}, status=400)

        try:
            inv_item = InventoryItem.objects.get(id=material_id)
        except InventoryItem.DoesNotExist:
            return Response({'error': 'Материал не найден'}, status=404)

        om, created = OrderMaterial.objects.get_or_create(
            order=order, item=inv_item,
            defaults={
                'quantity': quantity,
                'source': source,
                'payment_type': payment_type,
                'price': price,
            }
        )
        if not created:
            om.quantity += quantity
            om.source = source
            om.payment_type = payment_type
            if price is not None:
                om.price = price
            om.save()

        if source == 'master_zip' and order.master:
            from django.db.models import F
            issue_item = IssueOrderItem.objects.filter(
                issue_order__master=order.master,
                inventory_item=inv_item,
                quantity_used__lt=F('quantity_issued'),
            ).order_by('issue_order__issued_at').first()
            if issue_item:
                issue_item.quantity_used = min(
                    issue_item.quantity_issued,
                    issue_item.quantity_used + quantity
                )
                issue_item.save(update_fields=['quantity_used'])

        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def helpers(self, request, pk=None):
        """Добавить/убрать помощников к заявке"""
        order = self.get_object()
        if 'helper_ids' not in request.data:
            return Response({'error': 'Укажите helper_ids (список ID пользователей)'}, status=400)
        helper_ids = request.data.get('helper_ids') or []
        from django.contrib.auth.models import User as AuthUser
        users = AuthUser.objects.filter(id__in=helper_ids)
        old_names = ', '.join(u.get_full_name() or u.username for u in order.helpers.all()) or '—'
        order.helpers.set(users)
        new_names = ', '.join(u.get_full_name() or u.username for u in users) or '—'
        OrderHistory.objects.create(
            order=order,
            changed_by=request.user,
            old_status=order.status,
            new_status=order.status,
            notes=f'Помощники: {old_names} → {new_names}',
        )
        return Response({
            'ok': True,
            'helpers': [{'id': u.id, 'username': u.username, 'full_name': u.get_full_name() or u.username} for u in users]
        })

    @action(detail=True, methods=['post'])
    def mark_problem(self, request, pk=None):
        """Пометить заявку как проблемную (с причиной)."""
        order = self.get_object()
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            return Response({'error': 'Укажите причину проблемы'}, status=status.HTTP_400_BAD_REQUEST)
        if order.is_problem:
            return Response({'error': 'Заявка уже помечена как проблемная'}, status=status.HTTP_400_BAD_REQUEST)

        order.is_problem = True
        order.problem_reason = reason
        order.problem_at = timezone.now()
        order.problem_by = request.user
        order.problem_prev_status = order.status
        order.save(update_fields=[
            'is_problem', 'problem_reason', 'problem_at', 'problem_by',
            'problem_prev_status', 'updated_at',
        ])
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=order.status, new_status=order.status,
            notes=f'⚠️ Помечена как проблемная: {reason}',
        )
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def resolve_problem(self, request, pk=None):
        """Вернуть проблемную заявку в работу."""
        order = self.get_object()
        if not order.is_problem:
            return Response({'error': 'Заявка не помечена как проблемная'}, status=status.HTTP_400_BAD_REQUEST)

        notes = (request.data.get('notes') or '').strip()
        restore_status = request.data.get('restore_status') or order.problem_prev_status or 'in_progress'
        if restore_status not in dict(Order.STATUS_CHOICES):
            restore_status = 'in_progress'

        old_status = order.status
        order.is_problem = False
        order.problem_reason = ''
        order.problem_at = None
        order.problem_by = None
        order.problem_prev_status = ''
        order.status = restore_status
        order.save(update_fields=[
            'is_problem', 'problem_reason', 'problem_at', 'problem_by',
            'problem_prev_status', 'status', 'updated_at',
        ])
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=old_status, new_status=restore_status,
            notes='✅ Проблема решена, заявка возвращена в работу' + (f': {notes}' if notes else ''),
        )
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Отменить заявку"""
        order = self.get_object()
        if order.status == 'cancelled':
            return Response({'error': 'Заявка уже отменена'}, status=status.HTTP_400_BAD_REQUEST)

        old_status = order.status
        order.status = 'cancelled'
        order.save()
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status=old_status, new_status=order.status,
            notes=request.data.get('notes', 'Заявка отменена')
        )
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        """Сотрудник с правом «Подтверждение заявок» подтверждает выполнение"""
        order = self.get_object()
        from .permissions import effective_permissions
        if 'orders_confirm' not in effective_permissions(request.user):
            return Response({'error': 'Нет права «Подтверждение заявок». Обратитесь к администратору.'}, status=403)

        if order.status != 'completed':
            return Response({'error': 'Подтвердить можно только выполненную заявку'}, status=400)

        order.status = 'confirmed'
        order.confirmed_at = timezone.now()
        order.confirmed_by = request.user
        order.save()
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status='completed', new_status='confirmed',
            notes=request.data.get('notes', 'Заявка подтверждена диспетчером')
        )

        # Списываем материалы с мастера — закрываем расходные ордера по заявке
        from .models import IssueOrder, IssueOrderItem, InventoryItem, InventoryMovement
        for io in order.issue_orders.filter(status__in=['pending', 'received', 'partially_used']):
            for ioi in io.items.all():
                if ioi.quantity_used == 0:
                    ioi.quantity_used = ioi.quantity_issued
                    ioi.save()
                if ioi.quantity_used > 0:
                    ioi.inventory_item.status = 'installed'
                    ioi.inventory_item.save(update_fields=['status', 'updated_at'])
                    InventoryMovement.objects.create(
                        item=ioi.inventory_item,
                        movement_type='installed',
                        quantity=ioi.quantity_used,
                        master=io.master,
                        order=order,
                        performed_by=request.user,
                        notes=f'Списание по заявке #{order.number}'
                    )
            io.status = 'fully_used'
            io.completed_at = timezone.now()
            io.save()

        # Max-уведомление клиенту: заявка подтверждена диспетчером (в фоне)
        if order.client:
            client_id = order.client_id
            order_number = order.number
            order_type_label = order.get_order_type_display()
            order_address = order.full_address
            media_files = list(order.media.all())
            has_photos = any(m.file_type == 'image' for m in media_files)
            has_videos = any(m.file_type == 'video' for m in media_files)
            master_name = order.master.user.get_full_name() or order.master.user.username if order.master else '—'

            def _notify_client_confirmed():
                try:
                    from .max_service import notify_client_order_confirmed
                    notify_client_order_confirmed(
                        client_id=client_id,
                        order_number=order_number,
                        order_type=order_type_label,
                        address=order_address,
                        has_photos=has_photos,
                        has_videos=has_videos,
                        master_name=master_name,
                    )
                except Exception:
                    pass

            run_in_background(_notify_client_confirmed)

        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['post'])
    def rework(self, request, pk=None):
        """Сотрудник с правом «Подтверждение заявок» возвращает заявку в работу"""
        order = self.get_object()
        from .permissions import effective_permissions
        if 'orders_confirm' not in effective_permissions(request.user):
            return Response({'error': 'Нет права «Подтверждение заявок». Обратитесь к администратору.'}, status=403)

        if order.status != 'completed':
            return Response({'error': 'Вернуть можно только выполненную заявку'}, status=400)

        notes = request.data.get('notes', '')
        if not notes:
            return Response({'error': 'Укажите причину возврата (notes) — что нужно доделать'}, status=400)

        order.status = 'in_progress'
        order.completed_at = None
        order.save()
        OrderHistory.objects.create(
            order=order, changed_by=request.user,
            old_status='completed', new_status='in_progress',
            notes=f'Возвращено в работу. Причина: {notes}'
        )
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=['get'])
    def gps_history(self, request, pk=None):
        """GPS-история мастера по заявке (координаты на момент смены статусов)"""
        order = self.get_object()
        if not order.master:
            return Response({'error': 'У заявки нет назначенного мастера'}, status=400)

        # Собираем точки: координаты мастера на каждый момент истории
        history = OrderHistory.objects.filter(order=order).order_by('changed_at')
        result = []
        for h in history:
            result.append({
                'status': h.new_status,
                'changed_at': h.changed_at.isoformat() if h.changed_at else None,
                'lat': h.master_lat,
                'lon': h.master_lon,
            })

        # Текущая позиция: Traccar (если есть), иначе последняя точка из истории
        current = None
        source = None
        try:
            device = order.master.traccar_device
            if device and device.last_latitude is not None:
                current = {
                    'lat': device.last_latitude,
                    'lon': device.last_longitude,
                    'speed': device.last_speed,
                    'is_online': device.is_online,
                    'last_update': device.last_update.isoformat() if device.last_update else None,
                }
                source = 'traccar'
        except Exception:
            pass

        if current is None:
            last_hist = history.filter(master_lat__isnull=False, master_lon__isnull=False).last()
            if last_hist:
                current = {
                    'lat': last_hist.master_lat,
                    'lon': last_hist.master_lon,
                    'speed': None,
                    'is_online': (timezone.now() - last_hist.changed_at).total_seconds() < 3600,
                    'last_update': last_hist.changed_at.isoformat() if last_hist.changed_at else None,
                }
                source = 'phone'

        return Response({'history': result, 'current': current, 'source': source})

    @action(detail=True, methods=['get', 'post'])
    def comments(self, request, pk=None):
        """Комментарии/диалог внутри заявки"""
        order = self.get_object()

        if request.method == 'GET':
            qs = order.comments.select_related('author').order_by('created_at')
            return Response(OrderCommentSerializer(qs, many=True).data)

        # POST — добавить комментарий
        text = request.data.get('text', '').strip()
        if not text:
            return Response({'error': 'Текст комментария обязателен'}, status=status.HTTP_400_BAD_REQUEST)

        event_type = request.data.get('event_type', 'comment')
        comment = OrderComment.objects.create(
            order=order,
            author=request.user,
            text=text,
            event_type=event_type
        )

        # Уведомляем всех, кто вовлечён в заявку (кроме автора)
        recipients = set()
        if order.master and order.master.user_id != request.user.id:
            recipients.add(order.master.user_id)
        for h in order.helpers.exclude(id=request.user.id):
            recipients.add(h.id)
        # Диспетчеры и админы тоже получают уведомление
        from django.contrib.auth.models import User as AuthUser
        staff = AuthUser.objects.filter(
            profile__role__in=['admin', 'dispatcher']
        ).exclude(id=request.user.id).values_list('id', flat=True)
        recipients.update(staff)

        for uid in recipients:
            try:
                send_push_notification(
                    uid,
                    f'💬 Заявка #{order.number}',
                    f'{request.user.get_full_name() or request.user.username}: {text[:100]}'
                )
            except Exception:
                pass

        return Response(OrderCommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class ReportViewSet(viewsets.ModelViewSet):
    queryset = Report.objects.all()
    serializer_class = ReportSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['report_type', 'status']
    search_fields = ['title']

    def get_queryset(self):
        queryset = Report.objects.all()
        user = self.request.user

        # Все отчёты видят те, кто не исполнитель; мастер — только свои
        if user.is_authenticated:
            from .permissions import is_executor as _is_executor
            if not _is_executor(user):
                return queryset
            return queryset.filter(created_by=user)

        return queryset.none()

    @action(detail=False, methods=['post'])
    def generate_daily(self, request):
        """Сгенерировать ежедневный отчет"""
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)

        # Подсчет статистики
        orders_today = Order.objects.filter(created_at__date=today)
        orders_yesterday = Order.objects.filter(created_at__date=yesterday)
        completed_today = Order.objects.filter(status='completed', completed_at__date=today)
        new_orders = Order.objects.filter(status='new')
        in_progress = Order.objects.filter(status='in_progress')

        report_data = {
            'date': today.isoformat(),
            'summary': {
                'total_orders_today': orders_today.count(),
                'completed_today': completed_today.count(),
                'new_orders': new_orders.count(),
                'in_progress': in_progress.count(),
            },
            'orders': {
                'today': [
                    {
                        'number': order.number,
                        'type': order.get_order_type_display(),
                        'client': order.client.name,
                        'status': order.get_status_display()
                    }
                    for order in orders_today[:10]
                ],
                'completed_today': [
                    {
                        'number': order.number,
                        'completed_at': order.completed_at.isoformat() if order.completed_at else None
                    }
                    for order in completed_today
                ],
            }
        }

        report = Report.objects.create(
            title=f'Ежедневный отчет {today}',
            report_type='daily',
            period_start=today,
            period_end=today,
            data=report_data,
            created_by=request.user
        )

        return Response(ReportSerializer(report).data)

    @action(detail=False, methods=['post'])
    def generate_master_performance(self, request):
        """Сгенерировать отчет по производительности мастеров (со сроками)"""
        from datetime import date
        from . import sla as sla_module

        period_start = request.data.get('period_start', date.today().isoformat())
        period_end = request.data.get('period_end', date.today().isoformat())
        cfg = sla_module.get_config()

        master_stats = []
        for master in Master.objects.select_related('user').all():
            created = Order.objects.filter(
                master=master,
                created_at__date__gte=period_start,
                created_at__date__lte=period_end,
            )
            done_orders = list(Order.objects.filter(
                master=master,
                status__in=sla_module.DONE_STATUSES,
                completed_at__date__gte=period_start,
                completed_at__date__lte=period_end,
            ))

            total = created.count()
            completed = len(done_orders)
            on_time = sum(1 for o in done_orders if o.sla_due_at and o.completed_at and o.completed_at <= o.sla_due_at)
            late = completed - on_time
            work_hours = [
                sla_module.working_hours_between(o.created_at, o.completed_at, cfg)
                for o in done_orders if o.completed_at
            ]

            master_stats.append({
                'master_id': master.id,
                'master_name': str(master),
                'total_orders': total,
                'completed_orders': completed,
                'on_time_orders': on_time,
                'late_orders': late,
                'completion_rate': round(completed / total * 100, 1) if total else 0,
                'on_time_percent': round(on_time / completed * 100, 1) if completed else None,
                'avg_completion_time_hours': round(sum(work_hours) / len(work_hours), 1) if work_hours else None,
            })

        master_stats.sort(key=lambda r: -r['completed_orders'])

        report_data = {
            'period_start': period_start,
            'period_end': period_end,
            'work_schedule': {
                'start': cfg['start'].strftime('%H:%M'),
                'end': cfg['end'].strftime('%H:%M'),
                'sla_hours': cfg['sla_hours'],
            },
            'master_stats': master_stats,
        }

        report = Report.objects.create(
            title=f'Отчет по производительности мастеров ({period_start} - {period_end})',
            report_type='custom',
            period_start=period_start,
            period_end=period_end,
            data=report_data,
            created_by=request.user
        )

        return Response(ReportSerializer(report).data)

    @action(detail=False, methods=['post'])
    def generate_weekly(self, request):
        """
        Недельный отчёт по регламенту: сводка + просрочки по мастерам.
        По умолчанию — последние 7 дней (включая сегодня).
        """
        from . import sla as sla_module
        from datetime import date as _date, timedelta as _timedelta

        today = timezone.localdate()
        period_end_str = request.data.get('period_end') or today.isoformat()
        try:
            period_end = _date.fromisoformat(str(period_end_str))
        except ValueError:
            period_end = today
        period_start_str = request.data.get('period_start')
        try:
            period_start = _date.fromisoformat(str(period_start_str)) if period_start_str \
                else period_end - _timedelta(days=6)
        except ValueError:
            period_start = period_end - _timedelta(days=6)

        now = timezone.now()
        cfg = sla_module.get_config()

        created_qs = Order.objects.filter(created_at__date__range=(period_start, period_end))
        done_qs = Order.objects.filter(
            status__in=sla_module.DONE_STATUSES,
            completed_at__date__range=(period_start, period_end),
        ).select_related('master')
        active_overdue = Order.objects.filter(
            status__in=sla_module.ACTIVE_STATUSES, sla_due_at__lt=now
        ).select_related('master')

        orders_done = list(done_qs)
        overdue_list = list(active_overdue)

        master_rows = {}
        for master in Master.objects.select_related('user').all():
            master_rows[master.id] = {
                'master_id': master.id,
                'master_name': str(master),
                'assigned': 0,
                'completed': 0,
                'late': 0,
                'overdue_now': 0,
                '_late_hours': [],
                '_reasons': [],
            }

        for order in created_qs.values('master_id'):
            row = master_rows.get(order['master_id'])
            if row:
                row['assigned'] += 1

        for order in orders_done:
            row = master_rows.get(order.master_id)
            if not row:
                continue
            row['completed'] += 1
            if order.sla_due_at and order.completed_at and order.completed_at > order.sla_due_at:
                row['late'] += 1
                row['_late_hours'].append(
                    sla_module.working_hours_between(order.sla_due_at, order.completed_at, cfg)
                )
                if (order.late_reason or '').strip():
                    row['_reasons'].append(order.late_reason.strip())

        for order in overdue_list:
            row = master_rows.get(order.master_id)
            if row:
                row['overdue_now'] += 1

        master_stats = []
        for row in master_rows.values():
            hours = row.pop('_late_hours')
            reasons = row.pop('_reasons')
            row['avg_hours_late'] = round(sum(hours) / len(hours), 1) if hours else None
            row['late_percent'] = round(row['late'] / row['completed'] * 100, 1) if row['completed'] else None
            row['reasons'] = reasons[:5]
            if row['assigned'] or row['completed'] or row['overdue_now']:
                master_stats.append(row)
        master_stats.sort(key=lambda r: (-r['overdue_now'], -r['late'], -r['assigned']))

        total_completed = len(orders_done)
        total_late = sum(r['late'] for r in master_stats)

        report_data = {
            'period_start': period_start.isoformat(),
            'period_end': period_end.isoformat(),
            'work_schedule': {
                'start': cfg['start'].strftime('%H:%M'),
                'end': cfg['end'].strftime('%H:%M'),
                'sla_hours': cfg['sla_hours'],
            },
            'summary': {
                'created': created_qs.count(),
                'completed': total_completed,
                'late': total_late,
                'late_percent': round(total_late / total_completed * 100, 1) if total_completed else None,
                'overdue_now': len(overdue_list),
                'escalated': sum(1 for o in overdue_list
                                 if o.sla_due_at and now - o.sla_due_at >= _timedelta(hours=24)),
            },
            'master_stats': master_stats,
            'worst_masters': master_stats[:5],
        }

        report = Report.objects.create(
            title=f'Недельный отчёт по срокам ({period_start} - {period_end})',
            report_type='weekly',
            period_start=period_start,
            period_end=period_end,
            data=report_data,
            created_by=request.user,
        )

        return Response(ReportSerializer(report).data)

    @action(detail=False, methods=['get'])
    def dashboard(self, request):
        """
        Сводка для главной страницы: заявки, деньги, мастера.

        Все счётчики считаются на сервере. Раньше фронтенд тянул только первую
        страницу /orders/ и /payments/ (по 100 записей) и считал статистику из
        них — из-за этого цифры на главной были неверными.
        """
        from django.db.models import Q
        from . import sla as sla_module
        from .permissions import is_executor, region_scope

        today = timezone.localdate()
        week_start = today - timedelta(days=today.weekday())
        DONE = sla_module.DONE_STATUSES
        ACTIVE = sla_module.ACTIVE_STATUSES

        master_self = None
        if is_executor(request.user):
            master_self = getattr(request.user, 'master_profile', None)
        region = None if master_self is not None else region_scope(request.user)

        def scope(qs):
            if master_self is not None:
                return qs.filter(Q(master=master_self) | Q(helpers=master_self))
            if region:
                return qs.filter(region=region)
            return qs

        def by_master(qs):
            if master_self is not None:
                return {master_self.id: qs.distinct().count()}
            return {
                mid: c for mid, c in qs.exclude(master__isnull=True)
                .values_list('master_id').annotate(c=Count('id'))
            }

        # ── Заявки ───────────────────────────────────────────────────
        qs_all = scope(Order.objects.all())
        qs_active = scope(Order.objects.filter(status__in=ACTIVE))
        qs_done_today = scope(Order.objects.filter(status__in=DONE, completed_at__date=today))
        qs_done_week = scope(
            Order.objects.filter(status__in=DONE, completed_at__date__range=(week_start, today))
        )

        # ── Деньги ──────────────────────────────────────────────────
        debts_qs = MasterCashDebt.objects.filter(is_paid_to_office=False)
        if master_self is not None:
            debts_qs = debts_qs.filter(master=master_self)
        elif region:
            debts_qs = debts_qs.filter(master__region=region)
        cash_by_master = {
            mid: float(s or 0)
            for mid, s in debts_qs.values_list('master_id').annotate(s=Sum('amount'))
        }

        pay_qs = Payment.objects.filter(is_received=True)
        if master_self is not None:
            pay_qs = pay_qs.filter(Q(collected_by_master=master_self) | Q(order__master=master_self))
        elif region:
            pay_qs = pay_qs.filter(order__region=region)
        received_today = pay_qs.filter(paid_at__date=today).aggregate(s=Sum('amount'))['s'] or 0
        received_week = pay_qs.filter(
            paid_at__date__range=(week_start, today)
        ).aggregate(s=Sum('amount'))['s'] or 0

        # ── Мастера ──────────────────────────────────────────────────
        stats_response = self.statistics(request)
        data = getattr(stats_response, 'data', stats_response) or {}
        stat_masters = {r['master_id']: r for r in data.get('masters', [])}

        in_work_by = by_master(qs_active)
        done_today_by = by_master(qs_done_today)
        done_week_by = by_master(qs_done_week)

        masters_qs = Master.objects.select_related('user', 'user__profile', 'region')
        if master_self is not None:
            masters_qs = masters_qs.filter(id=master_self.id)
        elif region:
            masters_qs = masters_qs.filter(region=region)

        master_stats = []
        for master in masters_qs:
            row = stat_masters.get(master.id, {})
            profile = getattr(master.user, 'profile', None)
            mileage = 0
            try:
                from .models import TraccarMileage
                mileage = TraccarMileage.objects.filter(
                    master_id=master.id,
                    synced_at__date__gte=today.replace(day=1),
                ).aggregate(s=Sum('distance_km'))['s'] or 0
            except Exception:
                mileage = 0
            shift_started = getattr(profile, 'shift_started_at', None)
            master_stats.append({
                'master_id': master.id,
                'master_name': str(master),
                'region': master.region.name if master.region_id else '',
                'is_on_shift': bool(getattr(profile, 'is_on_shift', False)),
                'shift_started_at': shift_started.isoformat() if shift_started else None,
                # за текущий месяц (используется на странице «Отчёты»)
                'total_month': row.get('assigned', 0),
                'assigned': row.get('assigned', 0),
                'accepted': row.get('accepted', 0),
                'completed': row.get('completed', 0),
                'as_helper': row.get('as_helper', 0),
                'on_time_percent': row.get('on_time_percent'),
                'avg_completion_hours': row.get('avg_completion_hours'),
                'completion_rate': row.get('on_time_percent') or 0,
                'mileage_km': round(mileage, 1),
                # оперативные цифры для главной
                'in_work': in_work_by.get(master.id, 0),
                'done_today': done_today_by.get(master.id, 0),
                'done_week': done_week_by.get(master.id, 0),
                'cash_on_hand': round(cash_by_master.get(master.id, 0), 2),
            })

        master_stats.sort(key=lambda r: (-r['in_work'], -r['done_today'], r['master_name']))

        summary = {
            'total_orders': qs_all.distinct().count(),
            'new_orders': qs_all.filter(status='new').distinct().count(),
            'in_work': qs_active.distinct().count(),
            'completed_today': qs_done_today.distinct().count(),
            'completed_week': qs_done_week.distinct().count(),
            'cash_on_hand': round(sum(cash_by_master.values()), 2),
            'received_today': round(float(received_today), 2),
            'received_week': round(float(received_week), 2),
            'masters_on_shift': sum(1 for m in master_stats if m['is_on_shift']),
            'total_masters': len(master_stats),
        }

        dp_stats = [{
            'dispatcher_id': row['dispatcher_id'],
            'name': row['name'],
            'created_orders': row['created'],
            'assigned_orders': row['assigned'],
            'confirmed_orders': row['confirmed'],
            'problem_orders': row['problem'],
        } for row in data.get('dispatchers', [])]

        return Response({
            'date': today.isoformat(),
            'period': data.get('period'),
            'summary': summary,
            'masters': master_stats,
            'dispatchers': dp_stats,
        })

    @action(detail=False, methods=['get'])
    def statistics(self, request):
        """
        Полная статистика за период: мастера, диспетчеры, регламентные сроки, топы.

        Параметры: date_from, date_to (YYYY-MM-DD), по умолчанию — текущий месяц.
        Считается корректно:
          • «Выполнено» — по дате завершения (completed_at), а не по дате создания;
          • «Принято» — по accepted_at;
          • помощники учитываются отдельным счётчиком;
          • у диспетчеров «Создано» — реальный автор заявки (Order.created_by).
        """
        from . import sla as sla_module
        from datetime import datetime as _dt

        today = timezone.localdate()
        date_from = request.GET.get('date_from') or ''
        date_to = request.GET.get('date_to') or ''
        try:
            d_from = _dt.strptime(date_from, '%Y-%m-%d').date() if date_from else today.replace(day=1)
        except ValueError:
            d_from = today.replace(day=1)
        try:
            d_to = _dt.strptime(date_to, '%Y-%m-%d').date() if date_to else today
        except ValueError:
            d_to = today
        if d_to < d_from:
            d_from, d_to = d_to, d_from

        now = timezone.now()
        cfg = sla_module.get_config()

        created_qs = Order.objects.filter(created_at__date__range=(d_from, d_to))
        done_qs = Order.objects.filter(
            status__in=sla_module.DONE_STATUSES,
            completed_at__date__range=(d_from, d_to),
        )
        active_qs = Order.objects.filter(status__in=sla_module.ACTIVE_STATUSES)

        orders_created = list(created_qs.select_related('master', 'created_by'))
        orders_done = list(done_qs.select_related('master', 'confirmed_by').prefetch_related('helpers'))

        # ── Мастера ──────────────────────────────────────────────────
        masters_map = {}
        master_by_user = {}
        for master in Master.objects.select_related('user').all():
            masters_map[master.id] = {
                'master_id': master.id,
                'master_name': str(master),
                'assigned': 0,
                'accepted': 0,
                'completed': 0,
                'confirmed': 0,
                'cancelled': 0,
                'on_time': 0,
                'late': 0,
                'as_helper': 0,
                'in_work': 0,
                'overdue_now': 0,
                '_accept_hours': [],
                '_work_hours': [],
            }
            if master.user_id:
                master_by_user[master.user_id] = master.id

        for order in orders_created:
            row = masters_map.get(order.master_id)
            if row:
                row['assigned'] += 1
                if order.status == 'cancelled':
                    row['cancelled'] += 1

        for order in orders_done:
            row = masters_map.get(order.master_id)
            if row:
                row['completed'] += 1
                if order.confirmed_at:
                    row['confirmed'] += 1
                if order.sla_due_at and order.completed_at:
                    if order.completed_at <= order.sla_due_at:
                        row['on_time'] += 1
                    else:
                        row['late'] += 1
                if order.accepted_at:
                    row['_accept_hours'].append(
                        sla_module.working_hours_between(order.created_at, order.accepted_at, cfg)
                    )
                if order.completed_at:
                    row['_work_hours'].append(
                        sla_module.working_hours_between(order.created_at, order.completed_at, cfg)
                    )
            for helper in order.helpers.all():
                helper_row = masters_map.get(master_by_user.get(helper.id))
                if helper_row:
                    helper_row['as_helper'] += 1

        for order in active_qs.select_related('master'):
            row = masters_map.get(order.master_id)
            if row:
                row['in_work'] += 1

        accepted_qs = Order.objects.filter(accepted_at__date__range=(d_from, d_to))
        for order in accepted_qs.values('master_id'):
            row = masters_map.get(order['master_id'])
            if row:
                row['accepted'] += 1

        masters = []
        for row in masters_map.values():
            done = row['completed']
            accept = row['_accept_hours']
            work = row['_work_hours']
            row['avg_accept_hours'] = round(sum(accept) / len(accept), 1) if accept else None
            row['avg_completion_hours'] = round(sum(work) / len(work), 1) if work else None
            row['on_time_percent'] = round(row['on_time'] / done * 100, 1) if done else None
            row.pop('_accept_hours', None)
            row.pop('_work_hours', None)
            if row['assigned'] or row['completed'] or row['in_work'] or row['as_helper']:
                masters.append(row)
        masters.sort(key=lambda r: (-r['completed'], -r['as_helper'], r['master_name']))
        for i, row in enumerate(masters, start=1):
            row['rank'] = i

        # ── Диспетчеры ───────────────────────────────────────────────
        dispatchers_map = {}

        def _dispatcher_row(user):
            key = user.id
            if key not in dispatchers_map:
                dispatchers_map[key] = {
                    'dispatcher_id': user.id,
                    'name': user.get_full_name() or user.username,
                    'created': 0,
                    'assigned': 0,
                    'confirmed': 0,
                    'cancelled': 0,
                    'problem': 0,
                    '_confirm_hours': [],
                }
            return dispatchers_map[key]

        for order in orders_created:
            if order.created_by_id:
                _dispatcher_row(order.created_by)['created'] += 1

        for order in orders_done:
            if order.confirmed_by_id:
                _dispatcher_row(order.confirmed_by)['confirmed'] += 1
                if order.confirmed_at:
                    dispatchers_map[order.confirmed_by_id]['_confirm_hours'].append(
                        sla_module.working_hours_between(order.completed_at or order.created_at,
                                                         order.confirmed_at, cfg)
                    )

        history_rows = OrderHistory.objects.filter(
            changed_at__date__range=(d_from, d_to),
            changed_by__isnull=False,
        ).values('changed_by', 'new_status', 'order_id').distinct()

        seen = set()
        history_user_ids = {row['changed_by'] for row in history_rows}
        history_users = User.objects.in_bulk(list(history_user_ids)) if history_user_ids else {}
        for row in history_rows:
            key = (row['changed_by'], row['new_status'], row['order_id'])
            if key in seen:
                continue
            seen.add(key)
            user = history_users.get(row['changed_by'])
            if not user:
                continue
            if row['new_status'] == 'assigned':
                _dispatcher_row(user)['assigned'] += 1
            elif row['new_status'] == 'cancelled':
                _dispatcher_row(user)['cancelled'] += 1

        problem_qs = Order.objects.filter(problem_by__isnull=False, problem_at__date__range=(d_from, d_to))
        for order in problem_qs.select_related('problem_by'):
            _dispatcher_row(order.problem_by)['problem'] += 1

        dispatchers = []
        for row in dispatchers_map.values():
            hours = row.pop('_confirm_hours', [])
            row['avg_confirm_hours'] = round(sum(hours) / len(hours), 1) if hours else None
            row['total_actions'] = row['created'] + row['assigned'] + row['confirmed']
            dispatchers.append(row)
        dispatchers.sort(key=lambda r: (-r['created'], -r['confirmed'], -r['assigned'], r['name']))
        for i, row in enumerate(dispatchers, start=1):
            row['rank'] = i

        # ── Регламентные сроки ──────────────────────────────────────
        overdue_orders = []
        by_priority = {}
        for priority in ('urgent', 'high', 'medium', 'low'):
            by_priority[priority] = {
                'priority': priority,
                'label': sla_module.PRIORITY_LABELS.get(priority, priority),
                'sla_hours': cfg['sla_hours'].get(priority),
                'active': 0, 'overdue': 0, 'done': 0, 'late': 0,
            }

        warning_now = 0
        overdue_now = 0
        for order in active_qs.select_related('master'):
            state = sla_module.sla_state(order, now, cfg)
            bucket = by_priority.get(order.priority or 'medium')
            if bucket:
                bucket['active'] += 1
                if state == 'overdue':
                    bucket['overdue'] += 1
            if state == 'overdue':
                overdue_now += 1
                master_row = masters_map.get(order.master_id)
                if master_row:
                    master_row['overdue_now'] += 1
                if len(overdue_orders) < 20:
                    overdue_orders.append({
                        'id': order.id,
                        'number': order.number,
                        'priority': order.priority,
                        'priority_label': sla_module.PRIORITY_LABELS.get(order.priority, order.priority),
                        'master_name': str(order.master) if order.master_id else '',
                        'address': order.address,
                        'sla_due_at': order.sla_due_at.isoformat() if order.sla_due_at else None,
                        'hours_late': abs(round(sla_module.sla_left_hours(order, now, cfg) or 0, 1)),
                    })
            elif state == 'warning':
                warning_now += 1

        for order in orders_done:
            bucket = by_priority.get(order.priority or 'medium')
            if not bucket:
                continue
            bucket['done'] += 1
            if order.sla_due_at and order.completed_at and order.completed_at > order.sla_due_at:
                bucket['late'] += 1

        for bucket in by_priority.values():
            bucket['on_time'] = bucket['done'] - bucket['late']
            bucket['on_time_percent'] = round(bucket['on_time'] / bucket['done'] * 100, 1) if bucket['done'] else None

        total_done = sum(1 for _ in orders_done)
        total_late = sum(1 for o in orders_done if o.sla_due_at and o.completed_at and o.completed_at > o.sla_due_at)

        accept_all = [
            sla_module.working_hours_between(o.created_at, o.accepted_at, cfg)
            for o in orders_done if o.accepted_at
        ]
        work_all = [
            sla_module.working_hours_between(o.created_at, o.completed_at, cfg)
            for o in orders_done if o.completed_at
        ]

        # Причины просрочек — для разбора регламента
        late_reasons = []
        for o in orders_done:
            if o.sla_due_at and o.completed_at and o.completed_at > o.sla_due_at:
                late_reasons.append({
                    'id': o.id,
                    'number': o.number,
                    'priority': o.priority,
                    'master_name': str(o.master) if o.master_id else '',
                    'reason': (o.late_reason or '').strip() or '— не указана —',
                    'hours_late': round(sla_module.working_hours_between(o.sla_due_at, o.completed_at, cfg), 1),
                    'completed_at': o.completed_at.isoformat(),
                })
        late_reasons.sort(key=lambda r: -r['hours_late'])

        summary = {
            'created': len(orders_created),
            'done': total_done,
            'confirmed': sum(1 for o in orders_done if o.confirmed_at),
            'cancelled': sum(1 for o in orders_created if o.status == 'cancelled'),
            'in_work': active_qs.count(),
            'overdue_now': overdue_now,
            'warning_now': warning_now,
            'on_time': total_done - total_late,
            'late': total_late,
            'on_time_percent': round((total_done - total_late) / total_done * 100, 1) if total_done else None,
            'avg_accept_hours': round(sum(accept_all) / len(accept_all), 1) if accept_all else None,
            'avg_completion_hours': round(sum(work_all) / len(work_all), 1) if work_all else None,
            'late_without_reason': sum(1 for r in late_reasons if r['reason'].startswith('—')),
            'escalated_now': sum(
                1 for o in active_qs.filter(sla_due_at__lt=now - timedelta(hours=24))
            ),
        }

        return Response({
            'period': {'date_from': d_from.isoformat(), 'date_to': d_to.isoformat()},
            'config': {
                'workday_start': cfg['start'].strftime('%H:%M'),
                'workday_end': cfg['end'].strftime('%H:%M'),
                'workdays': sorted(cfg['workdays']),
                'sla_hours': cfg['sla_hours'],
            },
            'summary': summary,
            'masters': masters,
            'dispatchers': dispatchers,
            'top_masters': masters[:5],
            'top_dispatchers': dispatchers[:5],
            'sla_by_priority': list(by_priority.values()),
            'overdue_orders': overdue_orders,
            'late_reasons': late_reasons[:20],
        })



class BuildingViewSet(viewsets.ModelViewSet):
    """Дома (обслуживаемые адреса)"""
    queryset = Building.objects.all()
    serializer_class = BuildingSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['region', 'city', 'street_type', 'equipment_type']
    search_fields = ['street_name', 'house_number', 'building_number', 'city', 'notes', 'management_company', 'management_company_fk__name', 'management_company_fk__short_name']
    ordering_fields = ['street_name', 'house_number', 'created_at']
    pagination_class = None  # все 1825 домов сразу

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return BuildingDetailSerializer
        return BuildingSerializer

    def get_queryset(self):
        queryset = Building.objects.select_related('region', 'management_company_fk')
        user = self.request.user

        # Дома своего района видят только мастера/монтажники
        from .permissions import region_scope
        region = region_scope(user)
        if region:
            return queryset.filter(region=region)
        return queryset

    @action(detail=True, methods=['post'])
    def set_management_company(self, request, pk=None):
        """Сменить УК/ТСЖ для дома."""
        building = self.get_object()
        mc_id = request.data.get('management_company_fk')
        if mc_id:
            mc = get_object_or_404(ManagementCompany, id=mc_id)
            building.management_company_fk = mc
            building.management_company = mc.name
        else:
            building.management_company_fk = None
            building.management_company = request.data.get('management_company', building.management_company)
        building.save()
        return Response(BuildingSerializer(building).data)

    @action(detail=True, methods=['get', 'post'])
    def systems(self, request, pk=None):
        """Системы дома (домофон, видеонаблюдение...). GET/POST/PATCH."""
        building = self.get_object()
        if request.method == 'GET':
            qs = building.systems.filter(is_active=True)
            return Response(BuildingSystemSerializer(qs, many=True).data)
        
        data = request.data.copy()
        data['building'] = building.id
        system_type = data.get('system_type')
        tariff_id = data.get('tariff')
        system_id = data.get('id')

        monthly = data.get('monthly_amount')
        if tariff_id and (not monthly or float(monthly) == 0):
            tariff = get_object_or_404(Tariff, id=tariff_id)
            monthly = float(tariff.amount) * building.apartments_count
        elif not monthly:
            monthly = 0

        if system_id:
            bs = get_object_or_404(BuildingSystem, id=system_id, building=building)
            if tariff_id:
                bs.tariff_id = tariff_id
            bs.monthly_amount = monthly
            if data.get('notes') is not None:
                bs.notes = data['notes']
            bs.save()
            return Response(BuildingSystemSerializer(bs).data)

        if system_type:
            bs, _ = BuildingSystem.objects.update_or_create(
                building=building, system_type=system_type,
                defaults={'tariff_id': tariff_id, 'monthly_amount': monthly,
                          'notes': data.get('notes', ''), 'is_active': True}
            )
            return Response(BuildingSystemSerializer(bs).data)
        return Response({'error': 'Укажите system_type или id'}, status=400)

    @action(detail=True, methods=['delete'], url_path='systems/(?P<system_id>[^/.]+)')
    def delete_system(self, request, pk=None, system_id=None):
        """Отключить систему дома."""
        building = self.get_object()
        bs = get_object_or_404(BuildingSystem, id=system_id, building=building)
        bs.is_active = False
        bs.save()
        return Response({'ok': True})

    @action(detail=True, methods=['get'], url_path='tariff_summary')
    def tariff_summary(self, request, pk=None):
        """Суммы по тарифам дома: с квартиры, по подъездам и итого в месяц."""
        building = self.get_object()
        from .finance_service import building_summary
        return Response(building_summary(building))

    @action(detail=True, methods=['get'], url_path='payment_stats')
    def payment_stats(self, request, pk=None):
        """Начислено/оплачено за месяц по тарифу дома: сколько квартир платят, кто должен."""
        building = self.get_object()
        from .finance_service import building_payment_stats, parse_period
        period = parse_period(request.query_params.get('period'))
        return Response(building_payment_stats(building, period))

    @action(detail=True, methods=['post'])
    def auto_entrances(self, request, pk=None):
        """Авто-создание подъездов: разбивает квартиры поровну."""
        building = self.get_object()
        entrances_count = request.data.get('entrances_count', building.entrances_count)
        apartments_count = request.data.get('apartments_count', building.apartments_count)

        if entrances_count and apartments_count and entrances_count > 0:
            per_entrance = apartments_count // entrances_count
            remainder = apartments_count % entrances_count
            created = 0
            start = 1
            for i in range(1, entrances_count + 1):
                size = per_entrance + (1 if i <= remainder else 0)
                end = start + size - 1
                BuildingEntrance.objects.get_or_create(
                    building=building, number=i,
                    defaults={'apartment_from': start, 'apartment_to': end, 'apartments_count': size}
                )
                start = end + 1
                created += 1
            return Response({'ok': True, 'entrances_created': created})
        return Response({'error': 'Укажите entrances_count и apartments_count'}, status=400)

    @action(detail=True, methods=['get'])
    def resident_flats(self, request, pk=None):
        """
        Квартиры клиентов в этом доме (из поля apartment, не Apartment-модель).
        Работает для домов с 500+ квартирами.
        """
        building = self.get_object()
        flats = Client.objects.filter(
            building=building
        ).exclude(
            Q(apartment='') | Q(apartment__isnull=True)
        ).values_list('apartment', flat=True).distinct().order_by('apartment')

        # Интеллектуальная сортировка: 1, 2, 10, а не 1, 10, 2
        def sort_key(v):
            try:
                return (0, int(v), '')
            except ValueError:
                return (1, 0, v.lower())

        sorted_flats = sorted(set(flats), key=sort_key)

        result = []
        for f in sorted_flats:
            residents = Client.objects.filter(building=building, apartment=f)
            result.append({
                'number': f,
                'residents_count': residents.count(),
                'active_residents_count': residents.filter(is_active=True).count(),
                'residents': list(residents.values('id', 'name', 'phone', 'is_active')[:10]),
            })
        return Response(result)

    @action(detail=True, methods=['post'])
    def add_resident(self, request, pk=None):
        """Добавить жителя в квартиру дома.
        Поля: apartment (номер), name, phone, entrance_number."""
        building = self.get_object()
        apartment = request.data.get('apartment', '').strip()
        name = request.data.get('name', '').strip()
        phone = request.data.get('phone', '').strip()
        entrance_number = request.data.get('entrance_number', '').strip()

        if not apartment:
            return Response({'error': 'Укажите номер квартиры'}, status=400)
        if not name and not phone:
            return Response({'error': 'Укажите ФИО или телефон'}, status=400)

        # Формируем адрес
        street_type = building.get_street_type_display().lower()
        addr_parts = [f'{street_type} {building.street_name}', f'д. {building.house_number}']
        if building.building_number:
            addr_parts.append(f'корп. {building.building_number}')
        addr_parts.append(f'кв. {apartment}')
        address = ', '.join(addr_parts)

        entrance_obj = None
        if entrance_number:
            try:
                entrance_obj = BuildingEntrance.objects.get(
                    building=building, number=int(entrance_number)
                )
            except (BuildingEntrance.DoesNotExist, ValueError):
                pass

        client = Client.objects.create(
            name=name or f'Житель кв. {apartment}',
            phone=phone,
            address=address,
            building=building,
            apartment=apartment,
            entrance=entrance_obj,
            region=building.region,
            district=building.district,
            management_company=building.management_company_fk,
            source='manual',
        )

        # Возвращаем обновлённый список жителей квартиры
        residents = Client.objects.filter(building=building, apartment=apartment)
        return Response({
            'ok': True,
            'client_id': client.id,
            'apartment': apartment,
            'residents_count': residents.count(),
            'active_residents_count': residents.filter(is_active=True).count(),
            'residents': list(residents.values('id', 'name', 'phone', 'is_active')),
        })

    @action(detail=True, methods=['post'])
    def apply_to_residents(self, request, pk=None):
        """
        Кнопка «Применить ко всем квартирам»: переносит адрес дома
        на всех привязанных клиентов (address, region, district).
        """
        building = self.get_object()
        residents = Client.objects.filter(building=building)
        count = 0
        for client in residents:
            changed = False
            # Формируем адрес как в _build_client_address
            parts = [f'г. {building.city}' if building.city else 'Санкт-Петербург']
            if building.district and building.district != building.city:
                parts.append(building.district)
            if building.street_name:
                street = building.get_street_type_display().lower()
                parts.append(f'{street} {building.street_name}'.strip())
            house = f'д. {building.house_number}'
            if building.building_number:
                house += f' корп. {building.building_number}'
            if building.liter:
                house += f' лит. {building.liter}'
            parts.append(house)
            if client.apartment:
                parts.append(f'кв. {client.apartment}')
            new_address = ', '.join(parts)

            if client.address != new_address:
                client.address = new_address
                changed = True
            if building.region_id and client.region_id != building.region_id:
                client.region = building.region
                changed = True
            if building.district and client.district != building.district:
                client.district = building.district
                changed = True

            if changed:
                client.save(update_fields=['address', 'region', 'district'])
                count += 1

        return Response({'ok': True, 'residents_updated': count, 'total_residents': residents.count()})

    @action(detail=True, methods=['post'])
    def dadata_verify(self, request, pk=None):
        """
        Проверить/нормализовать адрес дома через Dadata.
        Принимает опционально address (строка) или использует full_address дома.
        Возвращает нормализованные поля.
        """
        building = self.get_object()
        raw = request.data.get('address', '') or str(building)

        from .dadata_service import normalize_address as dadata_normalize
        result = dadata_normalize(raw)

        if result['success']:
            # Обновляем дом
            if result['region']:
                from .models import Region
                region_name = result['region']
                region_code = '78' if 'спб' in region_name.lower() or 'санкт' in region_name.lower() or 'петербург' in region_name.lower() else ('47' if 'ленин' in region_name.lower() else '')
                region_obj = None
                if region_name:
                    region_obj, _ = Region.objects.get_or_create(
                        name=region_name,
                        defaults={'code': region_code, 'country': 'Россия'}
                    )
                    building.region = region_obj
            if result['district']:
                building.district = result['district']
            if result['city']:
                building.city = result['city']
            if result['street_name']:
                building.street_name = result['street_name']
            if result['street_type']:
                building.street_type = result['street_type']
            if result['house_number']:
                building.house_number = result['house_number']
            if result['building_number']:
                building.building_number = result['building_number']
            building.dadata_verified = True
            building.save()
            return Response({
                'success': True,
                'building': BuildingSerializer(building).data,
                'dadata': {
                    'city': result['city'], 'region': result['region'],
                    'district': result['district'], 'street_name': result['street_name'],
                    'street_type': result['street_type'], 'house_number': result['house_number'],
                    'building_number': result['building_number'],
                    'full_address': result['full_address'],
                }
            })
        return Response({'success': False, 'error': 'Не удалось нормализовать адрес через Dadata'}, status=400)


    # ── Дубли домов: поиск, «не дубли», объединение ──────────────────────

    @staticmethod
    def _b_norm(value):
        import re as _re
        return _re.sub(r'[^0-9a-zа-я]+', '', str(value or '').lower().replace('ё', 'е'))

    @staticmethod
    def _b_city(value):
        import re as _re
        v = _re.sub(r'[^0-9a-zа-я]+', ' ', str(value or '').lower().replace('ё', 'е')).strip()
        v = _re.sub(r'\b(г|город|спб|санкт|петербург)\b', ' ', v)
        return _re.sub(r'\s+', ' ', v).strip()

    def _building_stats(self, buildings):
        """Счётчики связей для списка домов одним запросом на связь."""
        ids = [b.id for b in buildings]
        from django.db.models import Count

        def counts(model, fk='building'):
            return dict(
                model.objects.filter(**{f'{fk}__in': ids})
                .values_list(fk)
                .annotate(c=Count('id'))
            )

        return {
            'clients': counts(Client),
            'orders': counts(Order),
            'apartments': counts(Apartment),
            'entrances': counts(BuildingEntrance),
            'systems': counts(BuildingSystem),
            'devices': counts(BewardDevice),
        }

    @action(detail=False, methods=['get'], url_path='duplicate_groups')
    def duplicate_groups(self, request):
        """Группы домов-дублей (одинаковый адрес с разным написанием)."""
        from .address_base_importer import street_key, street_similarity

        search = (request.query_params.get('search') or '').strip().lower()
        min_clients = int(request.query_params.get('min_clients') or 0)
        confidence_filter = (request.query_params.get('confidence') or '').strip()

        buildings = list(Building.objects.all())
        stats = self._building_stats(buildings)
        by_id = {b.id: b for b in buildings}

        # Отмеченные «не дубли» пары
        ignored_pairs = set()
        for ig in BuildingDuplicateIgnore.objects.all():
            ignored_pairs.add(frozenset((ig.building_a_id, ig.building_b_id)))

        # Группируем по городу + номеру дома (без корпуса) + похожей улице
        buckets = {}
        for b in buildings:
            city = self._b_city(b.city)
            house = self._b_norm(b.house_number)
            if not house:
                continue
            buckets.setdefault((city, house), []).append(b)

        groups = []
        for (city, house), items in buckets.items():
            if len(items) < 2:
                continue

            # Кластеры по похожести улиц
            clusters = []
            for b in items:
                key = street_key(b.street_name)
                placed = False
                for cl in clusters:
                    if street_similarity(street_key(cl[0].street_name), key) >= 3:
                        cl.append(b)
                        placed = True
                        break
                if not placed:
                    clusters.append([b])

            for cl in clusters:
                if len(cl) < 2:
                    continue
                # Если какую-то пару отметили «не дубли» — группу не показываем
                skip = False
                for i in range(len(cl)):
                    for j in range(i + 1, len(cl)):
                        if frozenset((cl[i].id, cl[j].id)) in ignored_pairs:
                            skip = True
                            break
                    if skip:
                        break
                if skip:
                    continue

                streets_exact = len({street_key(b.street_name) for b in cl}) == 1
                variants = {(self._b_norm(b.building_number), self._b_norm(b.liter) if hasattr(b, 'liter') else '') for b in cl}
                same_korp = len(variants) == 1

                if streets_exact and same_korp:
                    confidence = 'high'
                    reason = 'Полное совпадение адреса: город, улица, дом и корпус/литера'
                elif streets_exact:
                    confidence = 'medium'
                    reason = 'Совпадают улица и номер дома, отличаются корпус/литера'
                elif same_korp:
                    confidence = 'medium'
                    reason = 'Похожее написание улицы, совпадает дом и корпус'
                else:
                    confidence = 'low'
                    reason = 'Похожее написание улицы и дома — проверьте вручную'

                items_out = []
                for b in cl:
                    items_out.append({
                        'id': b.id,
                        'full_address': str(b),
                        'street_name': b.street_name,
                        'house_number': b.house_number,
                        'city': b.city,
                        'district': b.district,
                        'management_company': b.management_company or '',
                        'apartments_count': b.apartments_count,
                        'entrances_count': b.entrances_count,
                        'clients_count': stats['clients'].get(b.id, 0),
                        'orders_count': stats['orders'].get(b.id, 0),
                        'systems_count': stats['systems'].get(b.id, 0),
                        'devices_count': stats['devices'].get(b.id, 0),
                        'notes': b.notes,
                        'equipment_list': b.equipment_list,
                        'created_at': b.created_at.isoformat() if b.created_at else None,
                    })

                total_clients = sum(x['clients_count'] for x in items_out)
                total_orders = sum(x['orders_count'] for x in items_out)
                # Рекомендуем оставить дом с большим числом жителей/заявок
                recommended = sorted(items_out, key=lambda x: (-x['clients_count'], -x['orders_count'], x['id']))[0]

                if min_clients and total_clients < min_clients:
                    continue
                if confidence_filter and confidence != confidence_filter:
                    continue
                if search:
                    hay = ' '.join(x['full_address'].lower() for x in items_out)
                    if search not in hay:
                        continue

                groups.append({
                    'key': f'{city}|{street_key(cl[0].street_name)}|{house}',
                    'confidence': confidence,
                    'reason': reason,
                    'recommended_id': recommended['id'],
                    'total_clients': total_clients,
                    'total_orders': total_orders,
                    'buildings': items_out,
                })

        groups.sort(key=lambda g: (-g['total_clients'], -g['total_orders'], g['key']))
        return Response({'count': len(groups), 'groups': groups})

    @action(detail=False, methods=['post'], url_path='ignore_duplicates')
    def ignore_duplicates(self, request):
        """Отметить группу домов как «не дубли» (больше не предлагать)."""
        ids = request.data.get('ids') or []
        try:
            ids = [int(x) for x in ids]
        except (TypeError, ValueError):
            return Response({'error': 'Некорректный список домов'}, status=400)
        ids = sorted(set(ids))
        if len(ids) < 2:
            return Response({'error': 'Нужно минимум два дома'}, status=400)

        created = 0
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = sorted((ids[i], ids[j]))
                _, was_created = BuildingDuplicateIgnore.objects.get_or_create(
                    building_a_id=a, building_b_id=b,
                    defaults={'created_by': request.user if request.user.is_authenticated else None},
                )
                if was_created:
                    created += 1
        return Response({'ok': True, 'created': created})

    @action(detail=False, methods=['post'], url_path='reset_duplicate_ignores')
    def reset_duplicate_ignores(self, request):
        """Сбросить все отметки «не дубли»."""
        deleted, _ = BuildingDuplicateIgnore.objects.all().delete()
        return Response({'ok': True, 'deleted': deleted})

    @action(detail=True, methods=['get'], url_path='similar')
    def similar(self, request, pk=None):
        """Похожие дома для ручного объединения (из карточки дома)."""
        from .address_base_importer import street_key, street_similarity

        building = self.get_object()
        my_street = street_key(building.street_name)
        my_house = self._b_norm(building.house_number)
        my_city = self._b_city(building.city)

        candidates = []
        for b in Building.objects.exclude(id=building.id):
            if my_city and self._b_city(b.city) != my_city:
                continue
            sim = street_similarity(my_street, street_key(b.street_name))
            if sim < 3:
                continue
            if self._b_norm(b.house_number) != my_house:
                continue
            score = sim * 2
            if self._b_norm(b.building_number) == self._b_norm(building.building_number):
                score += 3
            if self._b_norm(getattr(b, 'liter', '')) == self._b_norm(getattr(building, 'liter', '')):
                score += 1
            candidates.append((score, b))

        candidates.sort(key=lambda x: (-x[0], x[1].id))
        top = [b for _, b in candidates[:50]]
        stats = self._building_stats(top + [building])

        out = []
        for score, b in candidates[:50]:
            out.append({
                'id': b.id,
                'full_address': str(b),
                'clients_count': stats['clients'].get(b.id, 0),
                'apartments_count': b.apartments_count,
                'orders_count': stats['orders'].get(b.id, 0),
                'score': score,
            })
        return Response(out)

    @action(detail=True, methods=['post'], url_path='merge')
    def merge(self, request, pk=None):
        """Объединить дома-дубли: перенести всё на этот дом и удалить дубли."""
        from django.db import transaction
        from .client_merge import dedupe_clients

        keeper = self.get_object()
        source_ids = request.data.get('source_ids') or []
        try:
            source_ids = [int(x) for x in source_ids if int(x) != keeper.id]
        except (TypeError, ValueError):
            return Response({'error': 'Некорректный список домов'}, status=400)
        if not source_ids:
            return Response({'error': 'Не указаны дома для объединения'}, status=400)

        sources = list(Building.objects.filter(id__in=source_ids))
        if not sources:
            return Response({'error': 'Дома не найдены'}, status=404)

        merged = []
        clients_moved = orders_moved = apartments_moved = entrances_moved = 0

        with transaction.atomic():
            for src in sources:
                # Жители
                src_clients = Client.objects.filter(building=src)
                clients_moved += src_clients.update(building=keeper)

                # Заявки
                orders_moved += Order.objects.filter(building=src).update(building=keeper)

                # Подъезды (уникальны по дому + номер)
                entrance_map = {}
                for e in BuildingEntrance.objects.filter(building=src):
                    target, _ = BuildingEntrance.objects.get_or_create(
                        building=keeper, number=e.number,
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
                    entrance_map[e.id] = target.id
                    entrances_moved += 1

                # Квартиры (уникальны по дому + номер)
                for apt in Apartment.objects.filter(building=src):
                    new_entrance_id = entrance_map.get(apt.entrance_id) if apt.entrance_id else None
                    target, created = Apartment.objects.get_or_create(
                        building=keeper, number=apt.number,
                        defaults={'entrance_id': new_entrance_id},
                    )
                    if not created and new_entrance_id and not target.entrance_id:
                        target.entrance_id = new_entrance_id
                        target.save(update_fields=['entrance'])
                    apartments_moved += 1

                # Ссылки на подъезды и квартиры
                for old_id, new_id in entrance_map.items():
                    Client.objects.filter(entrance_id=old_id).update(entrance=new_id)
                    Order.objects.filter(building_entrance_id=old_id).update(building_entrance=new_id)

                # Устройства и системы
                BewardDevice.objects.filter(building=src).update(building=keeper)
                for sys in BuildingSystem.objects.filter(building=src):
                    existing = BuildingSystem.objects.filter(building=keeper, system_type=sys.system_type).first()
                    if existing:
                        if not existing.tariff_id and sys.tariff_id:
                            existing.tariff_id = sys.tariff_id
                            existing.save(update_fields=['tariff'])
                        sys.delete()
                    else:
                        sys.building = keeper
                        sys.save(update_fields=['building'])

                merged.append({'id': src.id, 'address': str(src)})
                src.delete()

            # Дубли жителей на оставшемся доме
            try:
                report = dedupe_clients(building=keeper, dry_run=False)
                clients_merged = report.get('clients_merged', 0)
            except Exception:
                clients_merged = 0

        return Response({
            'ok': True,
            'keeper_id': keeper.id,
            'merged': merged,
            'clients_moved': clients_moved,
            'orders_moved': orders_moved,
            'apartments_moved': apartments_moved,
            'entrances_moved': entrances_moved,
            'clients_merged': clients_merged,
        })

    @action(detail=True, methods=['post'], url_path='dedupe_clients')
    def dedupe_clients_action(self, request, pk=None):
        """Показать (dry_run) или объединить дубли жителей в доме."""
        from .client_merge import dedupe_clients

        building = self.get_object()
        dry_run = str(request.data.get('dry_run', 'true')).lower() in ('1', 'true', 'yes')
        report = dedupe_clients(building=building, dry_run=dry_run)
        report['building_id'] = building.id
        return Response(report)

    @action(detail=True, methods=['post'], url_path='generate_apartments')
    def generate_apartments(self, request, pk=None):
        """Создать квартиры (и карточки жителей) по диапазонам подъездов."""
        building = self.get_object()
        create_clients = str(request.data.get('create_clients', 'true')).lower() in ('1', 'true', 'yes')
        entrance_id = request.data.get('entrance_id')
        ap_from = request.data.get('apartment_from')
        ap_to = request.data.get('apartment_to')

        entrances = list(BuildingEntrance.objects.filter(building=building).order_by('number'))
        if entrance_id:
            entrances = [e for e in entrances if str(e.id) == str(entrance_id)]

        apartments_created = apartments_existed = clients_created = 0
        entrances_without_ranges = []

        def process_range(entrance, start, end):
            nonlocal apartments_created, apartments_existed, clients_created
            for num in range(int(start), int(end) + 1):
                number = str(num)
                apt, created = Apartment.objects.get_or_create(
                    building=building, number=number,
                    defaults={'entrance': entrance},
                )
                if created:
                    apartments_created += 1
                else:
                    apartments_existed += 1
                    if entrance and not apt.entrance_id:
                        apt.entrance = entrance
                        apt.save(update_fields=['entrance'])
                if create_clients:
                    exists = Client.objects.filter(building=building, apartment=number).exists()
                    if not exists:
                        address = str(building)
                        if number:
                            address += f', кв. {number}'
                        Client.objects.create(
                            name=f'Квартира {number}',
                            building=building,
                            apartment=number,
                            entrance=entrance,
                            region=building.region,
                            district=building.district,
                            management_company=building.management_company_fk,
                            address=address,
                            source='manual',
                        )
                        clients_created += 1

        if ap_from and ap_to:
            process_range(entrances[0] if entrances else None, ap_from, ap_to)
        else:
            for e in entrances:
                if not e.apartment_from or not e.apartment_to:
                    entrances_without_ranges.append(e.number)
                    continue
                process_range(e, e.apartment_from, e.apartment_to)

        return Response({
            'ok': True,
            'apartments_created': apartments_created,
            'apartments_existed': apartments_existed,
            'clients_created': clients_created,
            'entrances_without_ranges': entrances_without_ranges,
        })


class TraccarSettingsViewSet(viewsets.ModelViewSet):
    """Настройки интеграции с Traccar GPS (только один объект)"""
    queryset = TraccarSettings.objects.all()
    serializer_class = TraccarSettingsSerializer

    def list(self, request, *args, **kwargs):
        # Всегда возвращаем один объект настроек
        settings = TraccarSettings.objects.first()
        if not settings:
            settings = TraccarSettings.objects.create(
                server_url='http://localhost:8082',
                username='',
                password='',
                is_active=False,
                sync_interval_minutes=5
            )
        return Response(self.get_serializer(settings).data)

    @action(detail=False, methods=['post'])
    def test_connection(self, request):
        """Проверка соединения с сервером Traccar (с проверкой авторизации)"""
        import requests
        settings = TraccarSettings.objects.first()
        if not settings:
            return Response({'error': 'Настройки не найдены'}, status=400)

        base = settings.server_url.rstrip('/')
        try:
            resp = requests.get(f'{base}/api/server',
                                auth=(settings.username, settings.password),
                                timeout=8)
            version = ''
            try:
                version = resp.json().get('version', '')
            except Exception:
                pass
        except Exception as e:
            settings.last_error = f'Нет связи с сервером: {e}'
            settings.save(update_fields=['last_error', 'updated_at'])
            return Response({'ok': False, 'error': f'Нет связи с сервером Traccar: {e}'})

        # Проверяем именно авторизацию: /api/server доступен без логина
        try:
            auth_resp = requests.get(f'{base}/api/devices',
                                     auth=(settings.username, settings.password),
                                     timeout=12)
        except Exception as e:
            settings.last_error = f'Ошибка запроса устройств: {e}'
            settings.save(update_fields=['last_error', 'updated_at'])
            return Response({'ok': False, 'error': f'Ошибка запроса к API: {e}'})

        if auth_resp.status_code == 401:
            msg = ('Неверный логин или пароль Traccar (HTTP 401). '
                   'Проверьте учётную запись в настройках — без авторизации данные с маяков не поступают.')
            settings.last_error = msg
            settings.save(update_fields=['last_error', 'updated_at'])
            return Response({'ok': False, 'status': 401, 'error': msg,
                             'version': version})
        if auth_resp.status_code != 200:
            msg = f'Traccar вернул HTTP {auth_resp.status_code}'
            settings.last_error = msg
            settings.save(update_fields=['last_error', 'updated_at'])
            return Response({'ok': False, 'status': auth_resp.status_code, 'error': msg})

        devices = auth_resp.json()
        settings.last_error = ''
        settings.save(update_fields=['last_error', 'updated_at'])
        return Response({'ok': True, 'status': 200, 'version': version,
                         'devices': len(devices)})

    @action(detail=False, methods=['post'])
    def discover(self, request):
        """Поиск устройств в Traccar и авто-заполнение internal_device_id"""
        import requests
        settings = TraccarSettings.objects.first()
        if not settings or not settings.is_active:
            return Response({'error': 'Интеграция не активна'}, status=400)

        try:
            resp = requests.get(
                f"{settings.server_url.rstrip('/')}/api/devices",
                auth=(settings.username, settings.password),
                timeout=10
            )
            if resp.status_code == 200:
                devices = resp.json()
                result = [{'id': d['id'], 'name': d['name'], 'uniqueId': d['uniqueId']} for d in devices]
                return Response({'count': len(result), 'devices': result})
            return Response({'error': f'Status {resp.status_code}'}, status=400)
        except Exception as e:
            return Response({'error': str(e)}, status=500)


class TraccarDeviceViewSet(viewsets.ModelViewSet):
    """GPS-устройства мастеров (привязка к Traccar)"""
    queryset = TraccarDevice.objects.all()
    serializer_class = TraccarDeviceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['master', 'is_online']
    search_fields = ['device_name', 'master__user__first_name', 'master__user__last_name']

    def create(self, request, *args, **kwargs):
        """Привязка GPS-устройства: по unique_id авто-находим internal_device_id"""
        import requests
        unique_id = str(request.data.get('unique_id', '')).strip()
        master_id = request.data.get('master_id')

        if not unique_id or not master_id:
            return Response({'error': 'unique_id и master_id обязательны'}, status=400)

        settings = TraccarSettings.objects.first()
        internal_id = None
        device_name = request.data.get('device_name', '')

        if settings and settings.is_active:
            try:
                resp = requests.get(
                    f"{settings.server_url.rstrip('/')}/api/devices",
                    auth=(settings.username, settings.password),
                    timeout=10
                )
                if resp.status_code == 200:
                    for dev in resp.json():
                        if str(dev.get('uniqueId', '')) == unique_id:
                            internal_id = dev['id']
                            device_name = device_name or dev.get('name', '')
                            break
            except Exception as e:
                return Response({'error': f'Ошибка связи с Traccar: {e}'}, status=400)

        if not internal_id:
            return Response(
                {'error': f'Устройство с uniqueId={unique_id} не найдено в Traccar. Проверьте настройки подключения.'},
                status=400
            )

        device = TraccarDevice.objects.create(
            master=Master.objects.get(id=master_id),
            internal_device_id=internal_id,
            unique_id=unique_id,
            device_name=device_name,
        )
        return Response(self.get_serializer(device).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def sync_position(self, request, pk=None):
        """Синхронизировать позицию устройства из Traccar"""
        import requests
        device = self.get_object()
        settings = TraccarSettings.objects.first()
        if not settings or not settings.is_active:
            return Response({'error': 'Интеграция не активна'}, status=400)

        try:
            resp = requests.get(
                f"{settings.server_url.rstrip('/')}/api/positions",
                auth=(settings.username, settings.password),
                params={'deviceId': device.internal_device_id},
                timeout=10
            )
            if resp.status_code == 200 and resp.json():
                pos = resp.json()[0]
                device.last_latitude = pos.get('latitude')
                device.last_longitude = pos.get('longitude')
                device.last_speed = round(pos.get('speed', 0) * 1.852, 1) if pos.get('speed') else None
                device.last_update = timezone.now()
                device.is_online = True
                device.save()
                return Response(self.get_serializer(device).data)
            return Response({'error': 'Нет данных с устройства'}, status=404)
        except Exception as e:
            return Response({'error': str(e)}, status=500)

    @action(detail=False, methods=['post'])
    def sync(self, request):
        """Скачать треки всех мастеров и посчитать дневной пробег
        Параметры: days=1 (сколько дней назад, включая сегодня)"""
        from .traccar_service import sync_days

        try:
            days = int(request.data.get('days') or request.query_params.get('days') or 1)
        except (TypeError, ValueError):
            days = 1
        days = max(1, min(days, 31))

        try:
            summary = sync_days(days)
        except Exception as e:
            return Response({'error': 'Ошибка синхронизации: {}'.format(e)}, status=500)

        return Response({
            'ok': True,
            'days': days,
            'distance_km': round(sum(d['distance_km'] for d in summary), 2),
            'summary': summary,
        })


class SystemSettingsViewSet(viewsets.ViewSet):
    """Системные настройки и операции"""
    # Чтение доступно всем авторизованным, запись — только с правом settings_system
    permission_classes = [IsAuthenticated, ModulePermission]

    def list(self, request):
        settings, _ = SystemSettings.objects.get_or_create()
        return Response(SystemSettingsSerializer(settings).data)

    def create(self, request):
        """Создать/обновить настройки (поддерживает multipart для логотипа/подписи)."""
        return self._save_settings(request)

    def update(self, request, pk=None):
        """Обновить настройки (поддерживает multipart для логотипа/подписи)."""
        return self._save_settings(request)

    def partial_update(self, request, pk=None):
        return self._save_settings(request)

    def _save_settings(self, request):
        settings = SystemSettings.objects.first()
        if not settings:
            settings = SystemSettings.objects.create()

        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)

        # Обрабатываем загрузку файлов
        if 'cp_logo_file' in request.FILES:
            settings.cp_logo_file = request.FILES['cp_logo_file']
        if 'cp_signature_file' in request.FILES:
            settings.cp_signature_file = request.FILES['cp_signature_file']

        serializer = SystemSettingsSerializer(settings, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        # Сбросить кеш SLA — новые нормативы должны примениться сразу
        try:
            from . import sla as sla_module
            sla_module._CONFIG_CACHE['value'] = None
            sla_module._CONFIG_CACHE['ts'] = 0.0
        except Exception:
            pass
        return Response(serializer.data)

    @action(detail=False, methods=['post'], url_path='recalc_sla')
    def recalc_sla(self, request):
        """Пересчитать регламентные сроки у активных заявок по текущим настройкам."""
        from . import sla as sla_module
        sla_module._CONFIG_CACHE['value'] = None
        sla_module._CONFIG_CACHE['ts'] = 0.0
        cfg = sla_module.get_config()
        updated = 0
        active = Order.objects.filter(status__in=sla_module.ACTIVE_STATUSES)
        for order in active:
            due = sla_module.compute_due_at(order.created_at, order.priority, cfg)
            if due and order.sla_due_at != due:
                order.sla_due_at = due
                order.sla_reminder_sent_at = None
                order.sla_escalated_at = None
                order.save(update_fields=['sla_due_at', 'sla_reminder_sent_at', 'sla_escalated_at'])
                updated += 1
        return Response({
            'ok': True,
            'updated': updated,
            'total_active': active.count(),
            'sla_hours': cfg['sla_hours'],
            'workday_start': cfg['start'].strftime('%H:%M'),
            'workday_end': cfg['end'].strftime('%H:%M'),
            'workdays': sorted(cfg['workdays']),
        })

    @action(detail=False, methods=['get'])
    def lookup_company_by_inn(self, request):
        """Поиск компании по ИНН через DaData API"""
        import requests
        inn = request.query_params.get('inn', '').strip()
        if not inn or len(inn) < 10:
            return Response({'error': 'Укажите ИНН (10 или 12 цифр)'}, status=400)

        settings = SystemSettings.objects.first()
        token = settings.dadata_token if settings else ''
        if not token:
            return Response({'error': 'Не настроен DaData API токен в системных настройках'}, status=400)

        try:
            resp = requests.post(
                'https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party',
                json={'query': inn},
                headers={
                    'Content-Type': 'application/json',
                    'Accept': 'application/json',
                    'Authorization': f'Token {token}'
                },
                timeout=10
            )
            data = resp.json()
            suggestions = data.get('suggestions', [])
            if not suggestions:
                return Response({'found': False, 'message': 'Компания не найдена'})

            s = suggestions[0]
            d = s.get('data')
            if not d or not isinstance(d, dict):
                return Response({'found': False, 'message': 'Данные компании недоступны (возможно, организация ликвидирована)'})

            return Response({
                'found': True,
                'name': (d.get('name') or {}).get('full_with_opf', '') or s.get('value', ''),
                'short_name': (d.get('name') or {}).get('short_with_opf', ''),
                'inn': d.get('inn', inn),
                'kpp': d.get('kpp', ''),
                'ogrn': d.get('ogrn', ''),
                'legal_address': (d.get('address') or {}).get('unrestricted_value', '') or (d.get('address') or {}).get('value', ''),
                'director': (d.get('management') or {}).get('name', ''),
                'director_post': (d.get('management') or {}).get('post', ''),
                'status': (d.get('state') or {}).get('status', ''),
            })
        except Exception as e:
            return Response({'error': f'Ошибка запроса к DaData: {str(e)}'}, status=500)

    @action(detail=False, methods=['get'])
    def check_update(self, request):
        """Проверить наличие обновлений: сравниваем origin/branch с GitHub."""
        import requests, re, os, subprocess
        settings = SystemSettings.objects.first()
        if not settings or not settings.git_repo_url:
            return Response({'has_update': False, 'error': 'Не настроен GitHub репозиторий'})

        repo_url = settings.git_repo_url.rstrip('/').replace('.git', '')
        branch = settings.git_branch or 'main'
        headers = {'Accept': 'application/vnd.github.v3+json'}
        if settings.git_token:
            headers['Authorization'] = f'Bearer {settings.git_token}'

        m = re.search(r'github\.com[:/]([^/]+)/([^/\s]+)', repo_url)
        if not m:
            return Response({'has_update': False, 'error': 'Неверный формат URL репозитория'})
        owner, repo = m.group(1), m.group(2)

        try:
            # Получаем последний коммит из GitHub API
            api_url = f'https://api.github.com/repos/{owner}/{repo}/commits/{branch}'
            resp = requests.get(api_url, headers=headers, timeout=15)
            if resp.status_code != 200:
                return Response({'has_update': False, 'error': f'GitHub API: {resp.status_code} {resp.json().get("message", "")}'})
            remote_full = resp.json().get('sha', '')
            remote_sha = remote_full[:7]

            # Получаем локальный origin/branch — то, что уже запушено
            local_sha = ''
            origin_ref = f'origin/{branch}'
            origin_path = os.path.join('/app/.git/refs/remotes/origin', branch)
            if os.path.exists(origin_path):
                with open(origin_path) as f:
                    local_sha = f.read().strip()[:7]
            else:
                # Пробуем через git rev-parse
                try:
                    r = subprocess.run(['git', 'rev-parse', '--short', origin_ref],
                        cwd='/app', capture_output=True, text=True, timeout=5)
                    if r.returncode == 0:
                        local_sha = r.stdout.strip()
                except:
                    pass

            has_update = bool(remote_full and local_sha and remote_full[:7] != local_sha[:7])

            settings.last_update_check = timezone.now()
            settings.latest_commit = local_sha or ''
            settings.save(update_fields=['last_update_check', 'latest_commit'])

            return Response({
                'has_update': has_update,
                'local': local_sha or '?',
                'remote': remote_sha,
                'checked_at': settings.last_update_check.isoformat(),
            })
        except Exception as e:
            return Response({'has_update': False, 'error': str(e)})

    @action(detail=False, methods=['post'])
    def update_now(self, request):
        """Обновить CRM через git pull + npm build (фронтенд)."""
        import subprocess, os, json

        settings = SystemSettings.objects.first()

        try:
            git_dir = '/app/.git'
            if not os.path.isdir(git_dir):
                return Response({'ok': False, 'error': '.git не найден в /app'})

            host_dir = '/app/host'
            has_host = os.path.isdir(host_dir) and os.path.exists(os.path.join(host_dir, 'frontend', 'package.json'))

            branch = settings.git_branch or 'main'
            steps = []

            # Шаг 1: git fetch
            steps.append('git fetch')
            r = subprocess.run(['git', 'fetch', 'origin'], cwd='/app', capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                return Response({'ok': False, 'error': f'git fetch failed: {r.stderr[-200:]}'})

            # Шаг 2: git reset --hard
            steps.append('git reset')
            r = subprocess.run(['git', 'reset', '--hard', f'origin/{branch}'], cwd='/app', capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                return Response({'ok': False, 'error': f'git reset failed: {r.stderr[-200:]}'})

            # Шаг 3: миграции
            steps.append('migrate')
            r = subprocess.run(['python', 'manage.py', 'migrate'], cwd='/app', capture_output=True, text=True, timeout=60)
            migrate_out = r.stdout[-300:]

            # Шаг 4: перезапуск Daphne (touch asgi.py)
            subprocess.run(['touch', '/app/crm/asgi.py'], timeout=5)

            # Новый HEAD
            r = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd='/app', capture_output=True, text=True, timeout=5)
            new_commit = r.stdout.strip()

            settings.latest_commit = new_commit
            settings.last_update_check = timezone.now()
            settings.save(update_fields=['latest_commit', 'last_update_check'])

            return Response({
                'ok': True,
                'commit': new_commit,
                'steps': steps,
                'migrate_output': migrate_out.strip(),
            })
        except Exception as e:
            return Response({'ok': False, 'error': str(e)})

    @action(detail=False, methods=['post'])
    def backup_db(self, request):
        """Ручной бэкап базы данных"""
        import subprocess
        import os
        settings = SystemSettings.objects.first()
        path = settings.backup_path if settings else '/var/backups/crm/'
        os.makedirs(path, exist_ok=True)
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        filename = f'{path}crm_backup_{timestamp}.sql'

        try:
            result = subprocess.run(
                ['pg_dump', '-h', 'localhost', '-U', 'crm_user', '-d', 'crm', '-f', filename],
                env={**os.environ, 'PGPASSWORD': 'crm_pass'},
                capture_output=True, text=True, timeout=60
            )
            if result.returncode == 0:
                return Response({'ok': True, 'file': filename, 'message': 'Бэкап создан'})
            return Response({'ok': False, 'error': result.stderr}, status=500)
        except Exception as e:
            return Response({'ok': False, 'error': str(e)}, status=500)

    @action(detail=False, methods=['get'])
    def export_data(self, request):
        """
        Экспорт всей базы в JSON для переноса на другой сервер.
        ?sections=clients,orders,users,buildings,tariffs,erc,equipment,inventory,settings,all
        """
        import json
        from django.core.serializers import serialize
        from django.contrib.auth.models import User as AuthUser

        sections = request.query_params.get('sections', 'all')
        sections = [s.strip() for s in sections.split(',') if s.strip()]
        if 'all' in sections:
            sections = ['clients', 'orders', 'users', 'buildings', 'tariffs', 'erc', 'equipment', 'inventory', 'settings']

        dump = {'version': '3.2.0', 'exported_at': timezone.now().isoformat(), 'sections': {}}

        models_map = {
            'clients': [Client, Building],
            'orders': [Order, OrderHistory, OrderComment, OrderMedia, Payment, MasterCashDebt],
            'users': [AuthUser, UserProfile, Master, WorkShift, PushToken],
            'buildings': [BuildingEntrance, ManagementCompany],
            'tariffs': [Tariff, PaymentRecord],
            'erc': [ErcAccount, ErcBillingRecord],
            'equipment': [Equipment, InventoryItem, InventoryMovement, Supplier,
                          SupplyInvoice, SupplyInvoiceItem, IssueOrder, IssueOrderItem,
                          LegalEntity, EstimateService, CommercialEstimate, EstimateItem,
                          StorageLocation, OutgoingInvoice, OutgoingInvoiceItem,
                          PurchaseRequest, PurchaseRequestItem],
            'inventory': [],  # уже в equipment
            'settings': [SystemSettings, TraccarSettings, TraccarDevice,
                         AsteriskSipPeer, AsteriskTrunk, AsteriskRoute,
                         AsteriskIvr, AsteriskIvrOption, AsteriskVoicemail, AsteriskCallRecording],
        }

        for section in sections:
            dump['sections'][section] = {}
            models = models_map.get(section, [])
            for model in models:
                try:
                    data = json.loads(serialize('json', model.objects.all()))
                    dump['sections'][section][model.__name__] = [obj['fields'] for obj in data]
                except Exception:
                    dump['sections'][section][model.__name__] = []

        # User — особый случай: экспортируем с паролями (хешами)
        if 'users' in sections:
            users = AuthUser.objects.all()
            dump['sections']['users']['User'] = [
                {'username': u.username, 'email': u.email, 'first_name': u.first_name,
                 'last_name': u.last_name, 'is_staff': u.is_staff, 'is_active': u.is_active,
                 'date_joined': u.date_joined.isoformat() if u.date_joined else None,
                 'password': u.password}
                for u in users
            ]

        # Считаем размер
        resp_data = json.dumps(dump, ensure_ascii=False, indent=2)
        size_kb = round(len(resp_data) / 1024, 1)

        return Response({
            'success': True,
            'size_kb': size_kb,
            'sections_exported': list(dump['sections'].keys()),
            'dump': dump,  # полный дамп — фронтенд скачает как файл
        })

    @action(detail=False, methods=['post'])
    def import_data(self, request):
        """
        Импорт базы из JSON-дампа (multipart: file).
        """
        import json
        from django.contrib.auth.models import User as AuthUser
        from django.db import transaction

        if 'file' not in request.FILES:
            return Response({'ok': False, 'error': 'Файл дампа не прикреплён (поле file)'}, status=400)

        try:
            raw = request.FILES['file'].read().decode('utf-8')
            dump = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            return Response({'ok': False, 'error': f'Ошибка чтения JSON: {str(e)}'}, status=400)

        sections_data = dump.get('sections', {})
        dry_run = request.data.get('dry_run', 'false') == 'true'

        stats = {'created': 0, 'updated': 0, 'errors': []}

        # Порядок важен: сначала справочники, потом зависимые
        import_order = [
            ('buildings', BuildingEntrance, ['building_id']),
            ('buildings', ManagementCompany, []),
            ('tariffs', Tariff, []),
            ('clients', Building, ['region_id']),
            ('clients', Client, ['region_id', 'building_id', 'management_company_id', 'entrance_id', 'tariff_id']),
            ('users', AuthUser, []),
            ('users', UserProfile, ['user_id']),
            ('users', Master, ['user_id', 'region_id']),
            ('users', WorkShift, ['user_id']),
            ('users', PushToken, ['user_id']),
            ('tariffs', PaymentRecord, ['client_id']),
            ('erc', ErcAccount, ['client_id']),
            ('erc', ErcBillingRecord, ['account_id']),
            ('equipment', Equipment, ['client_id']),
            ('equipment', InventoryItem, ['storage_location_id']),
            ('equipment', StorageLocation, []),
            ('equipment', Supplier, []),
            ('equipment', LegalEntity, []),
            ('equipment', EstimateService, []),
            ('equipment', CommercialEstimate, ['client_id', 'legal_entity_id', 'order_id']),
            ('equipment', EstimateItem, ['estimate_id', 'inventory_item_id', 'service_id']),
            ('orders', Order, ['client_id', 'master_id', 'region_id', 'building_id', 'confirmed_by_id']),
            ('orders', OrderHistory, ['order_id', 'changed_by_id']),
            ('orders', OrderComment, ['order_id', 'author_id']),
            ('orders', OrderMedia, ['order_id', 'uploaded_by_id']),
            ('orders', Payment, ['order_id', 'received_by_id']),
            ('orders', MasterCashDebt, ['master_id', 'order_id']),
            ('equipment', InventoryMovement, ['item_id', 'master_id', 'order_id', 'performed_by_id', 'supply_invoice_id']),
            ('equipment', SupplyInvoice, ['supplier_id', 'received_by_id']),
            ('equipment', SupplyInvoiceItem, ['invoice_id', 'inventory_item_id']),
            ('equipment', IssueOrder, ['order_id', 'master_id', 'issued_by_id']),
            ('equipment', IssueOrderItem, ['issue_order_id', 'inventory_item_id']),
            ('equipment', OutgoingInvoice, ['from_legal_id', 'to_client_id']),
            ('equipment', OutgoingInvoiceItem, ['invoice_id', 'inventory_item_id']),
            ('equipment', PurchaseRequest, ['estimate_id', 'order_id', 'created_by_id']),
            ('equipment', PurchaseRequestItem, ['purchase_request_id', 'inventory_item_id', 'supplier_id']),
            ('settings', SystemSettings, []),
            ('settings', TraccarSettings, []),
            ('settings', TraccarDevice, ['master_id']),
            ('settings', AsteriskSipPeer, []),
            ('settings', AsteriskTrunk, []),
            ('settings', AsteriskRoute, ['trunk_id']),
            ('settings', AsteriskIvr, []),
            ('settings', AsteriskIvrOption, ['ivr_id']),
            ('settings', AsteriskVoicemail, []),
            ('settings', AsteriskCallRecording, ['client_id']),
        ]

        with transaction.atomic():
            for section_name, model, fk_fields in import_order:
                rows = sections_data.get(section_name, {}).get(model.__name__, [])
                if not rows:
                    continue
                for row_data in rows:
                    try:
                        # Убираем поля, которые могут отсутствовать
                        clean_data = {}
                        for k, v in row_data.items():
                            # Пропускаем auto-поля
                            if k in ('id', 'created_at', 'updated_at', 'date_joined', 'last_login'):
                                continue
                            if k.endswith('_at') or k.endswith('_date'):
                                if v:
                                    clean_data[k] = v
                                continue
                            # FK-поля: None → пропускаем
                            if k in fk_fields:
                                if v is not None:
                                    clean_data[k] = v
                                continue
                            clean_data[k] = v

                        # User — особый случай (пароль уже хеширован)
                        if model is AuthUser:
                            pwd = clean_data.pop('password', None)
                            user, created = AuthUser.objects.get_or_create(
                                username=clean_data.get('username', ''),
                                defaults={**clean_data, 'password': pwd or ''}
                            )
                            if not created and pwd:
                                user.password = pwd
                                user.save()
                            if created:
                                stats['created'] += 1
                            else:
                                stats['updated'] += 1
                            continue

                        # ErcAccount — по account_number
                        if model is ErcAccount:
                            acc_num = clean_data.pop('account_number', None)
                            if acc_num:
                                obj, created = model.objects.update_or_create(
                                    account_number=acc_num, defaults=clean_data
                                )
                            else:
                                obj = model.objects.create(**clean_data)
                                created = True
                            if created: stats['created'] += 1
                            else: stats['updated'] += 1
                            continue

                        # SystemSettings — только один объект
                        if model is SystemSettings:
                            obj, created = model.objects.get_or_create(defaults=clean_data)
                            if not created:
                                for k, v in clean_data.items():
                                    setattr(obj, k, v)
                                obj.save()
                                stats['updated'] += 1
                            else:
                                stats['created'] += 1
                            continue

                        # ManagementCompany — по name
                        if model is ManagementCompany:
                            name = clean_data.pop('name', None)
                            if name:
                                obj, created = model.objects.update_or_create(name=name, defaults=clean_data)
                            else:
                                obj = model.objects.create(**clean_data)
                                created = True
                            if created: stats['created'] += 1
                            else: stats['updated'] += 1
                            continue

                        # По умолчанию: просто создаём
                        model.objects.create(**clean_data)
                        stats['created'] += 1
                    except Exception as e:
                        stats['errors'].append(f'{model.__name__}: {str(e)[:200]}')

            if dry_run:
                raise transaction.TransactionManagementError('DRY_RUN')

        # Пересчитываем счётчики
        try:
            from django.core.management import call_command
            call_command('update_counters', '--all')
        except Exception:
            pass

        return Response({
            'ok': True,
            'dry_run': dry_run,
            **stats,
            'message': f'Создано: {stats["created"]}, обновлено: {stats["updated"]}, ошибок: {len(stats["errors"])}',
        })

    @action(detail=False, methods=['post'])
    def delete_logo(self, request):
        """Удалить логотип из системных настроек КП"""
        settings = SystemSettings.objects.first()
        if settings and settings.cp_logo_file:
            settings.cp_logo_file.delete(save=False)
            settings.cp_logo_file = None
            settings.save(update_fields=['cp_logo_file'])
        return Response({'success': True})

    @action(detail=False, methods=['post'])
    def delete_signature(self, request):
        """Удалить подпись из системных настроек КП"""
        settings = SystemSettings.objects.first()
        if settings and settings.cp_signature_file:
            settings.cp_signature_file.delete(save=False)
            settings.cp_signature_file = None
            settings.save(update_fields=['cp_signature_file'])
        return Response({'success': True})


class UserProfileViewSet(viewsets.ModelViewSet):
    """Управление пользователями (админы/диспетчеры/мастера)"""
    queryset = UserProfile.objects.all()
    serializer_class = UserProfileSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['role', 'is_on_shift']
    search_fields = ['user__username', 'user__first_name', 'user__last_name']

    @action(detail=False, methods=['post'], url_path='me/photo',
            parser_classes=[MultiPartParser, FormParser])
    def upload_my_photo(self, request):
        """Загрузить/сменить своё фото (из мобильного приложения)."""
        profile = getattr(request.user, 'profile', None)
        if not profile:
            return Response({'error': 'Профиль не найден'}, status=404)
        photo = request.FILES.get('photo') or request.FILES.get('file')
        if not photo:
            return Response({'error': 'Передайте файл в поле photo'}, status=400)
        if profile.photo:
            profile.photo.delete(save=False)
        profile.photo = photo
        profile.save(update_fields=['photo'])
        return Response({'ok': True, 'photo': profile.photo.url})

    @action(detail=False, methods=['get'], url_path='me/permissions')
    def my_permissions(self, request):
        """Фактические права текущего сотрудника: роль + персональные + подразумеваемые."""
        from .permissions import effective_permissions
        return Response({
            'role': getattr(getattr(request.user, 'profile', None), 'role', None),
            'permissions': sorted(effective_permissions(request.user)),
        })

    @action(detail=True, methods=['get'], url_path='effective_permissions')
    def effective_permissions_list(self, request, pk=None):
        """Диагностика: какие права реально действуют у сотрудника и почему."""
        from .permissions import ROLE_PERMISSIONS, effective_permissions, IMPLIED_PERMISSIONS
        profile = self.get_object()
        role = profile.role
        base = set(ROLE_PERMISSIONS.get(role, frozenset()))
        custom = dict(profile.permissions or {})
        effective = set(effective_permissions(profile.user))
        added = sorted(p for p, v in custom.items() if v is True or v == 'true')
        removed = sorted(p for p, v in custom.items() if v is False or v == 'false')
        return Response({
            'user_id': profile.user_id,
            'username': profile.user.username,
            'full_name': profile.user.get_full_name(),
            'role': role,
            'is_staff': profile.user.is_staff,
            'base_permissions': sorted(base),
            'custom_added': added,
            'custom_removed': removed,
            'implied': {k: v for k, v in IMPLIED_PERMISSIONS.items()},
            'effective': sorted(effective),
        })

    @action(detail=True, methods=['post'], url_path='verify_permission')
    def verify_permission(self, request, pk=None):
        """Диагностика: может ли сотрудник выполнить конкретное действие."""
        from .permissions import effective_permissions
        profile = self.get_object()
        perm = (request.data.get('permission') or '').strip()
        if not perm:
            return Response({'error': 'Укажите permission'}, status=400)
        effective = effective_permissions(profile.user)
        return Response({
            'permission': perm,
            'allowed': perm in effective,
            'role': profile.role,
            'effective': sorted(effective),
        })

    @action(detail=False, methods=['get'])
    def dispatcher_stats(self, request):
        dps = UserProfile.objects.filter(role='dispatcher')
        stats = []
        for dp in dps:
            confirmed = Order.objects.filter(confirmed_by=dp.user).count()
            stats.append({'id': dp.id, 'name': str(dp.user), 'confirmed_orders': confirmed, 'is_on_shift': dp.is_on_shift})
        return Response(stats)

    @action(detail=True, methods=['post'])
    def reset_password(self, request, pk=None):
        """Сброс пароля сотрудника и выдача нового (ТОЛЬКО администратор).

        Пароль в БД хранится хэшем, поэтому «показать текущий» невозможно —
        можно лишь задать новый. Нужно для генерации QR-кода автовхода
        существующим сотрудникам.
        """
        import secrets

        user = request.user
        from .permissions import is_admin as _is_admin
        if not _is_admin(user):
            return Response({'error': 'Только администратор может сбросить пароль'}, status=403)

        profile = self.get_object()

        upper = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
        lower = 'abcdefghijkmnopqrstuvwxyz'
        digits = '23456789'
        special = '!@#%*?-_'
        alphabet = upper + lower + digits + special

        chars = [secrets.choice(upper), secrets.choice(lower),
                 secrets.choice(digits), secrets.choice(special)]
        chars += [secrets.choice(alphabet) for _ in range(8)]
        secrets.SystemRandom().shuffle(chars)
        password = ''.join(chars)

        profile.user.set_password(password)
        profile.user.save(update_fields=['password'])

        return Response({
            'username': profile.user.username,
            'password': password,
            'first_name': profile.user.first_name,
            'last_name': profile.user.last_name,
        })

    @action(detail=True, methods=['post'])
    def test_push(self, request, pk=None):
        """Отправить тестовое уведомление сотруднику и показать результат по каналам.

        Полезно для диагностики: видно, какие токены зарегистрированы и что
        ответил FCM/Expo. Доступно администратору.
        """
        from . import fcm
        from .telegram_service import send_notification_to_user

        user = request.user
        from .permissions import user_has
        if not user_has(user, 'users_manage'):
            return Response({'error': 'Нет права управления сотрудниками'}, status=403)

        profile = self.get_object()
        target = profile.user
        title = request.data.get('title') or '🔔 Тестовое уведомление'
        body = request.data.get('body') or 'Проверка push-уведомлений из CRM'

        tokens = list(PushToken.objects.filter(user=target, is_active=True))
        token_info = [{
            'id': t.id,
            'platform': t.platform,
            'type': 'expo' if t.token.startswith('ExponentPushToken') else 'fcm',
            'token': t.token[:18] + '…',
            'created_at': t.created_at.isoformat() if t.created_at else None,
        } for t in tokens]

        # Expo-токены
        expo_ok = _send_expo_push(target.id, title, body, {'type': 'test'}) if tokens else False

        # FCM-токены — по одному, с текстом ошибки
        fcm_results = []
        fcm_ok = False
        for t in tokens:
            if t.token.startswith('ExponentPushToken'):
                continue
            ok, error = fcm.send_to_token(t.token, title, body, {'type': 'test'})
            fcm_ok = fcm_ok or ok
            fcm_results.append({
                'token': t.token[:18] + '…',
                'ok': ok,
                'error': error,
            })
            if not ok and ('UNREGISTERED' in error or 'INVALID_ARGUMENT' in error):
                PushToken.objects.filter(id=t.id).update(is_active=False)

        ws_ok = _send_ws_notification(target.id, title, body, {'type': 'test'})
        telegram_ok = send_notification_to_user(target.id, title, body)

        return Response({
            'user': {'id': target.id, 'username': target.username,
                     'name': target.get_full_name() or target.username},
            'tokens': token_info,
            'fcm_configured': fcm.is_configured(),
            'result': {'expo': expo_ok, 'fcm': fcm_ok, 'websocket': ws_ok, 'telegram': telegram_ok},
            'fcm_details': fcm_results,
            'hint': (
                'Токенов нет — сотруднику нужно открыть приложение и войти.'
                if not tokens else
                'Если FCM вернул INVALID_ARGUMENT/UNREGISTERED — приложение удалено, '
                'переустановлено или токен устарел: пусть сотрудник заново войдёт в приложение.'
            ),
        })


class WorkShiftViewSet(viewsets.ModelViewSet):
    """Рабочие смены"""
    queryset = WorkShift.objects.all()
    serializer_class = WorkShiftSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['user', 'is_active']

    # ── Вспомогательное ─────────────────────────────────────────────────
    @staticmethod
    def _parse_odometer(raw):
        """'123456,7' → 123456.7; пусто → None; мусор → ValueError."""
        if raw in (None, ''):
            return None
        try:
            value = float(str(raw).replace(',', '.').replace(' ', ''))
        except (TypeError, ValueError):
            raise ValueError('bad')
        if value < 0:
            raise ValueError('bad')
        return round(value, 1)

    @staticmethod
    def _gps_km_for_period(master, start, end):
        """Пробег по GPS (трекер + приложение) за период смены."""
        if not master:
            return 0.0
        try:
            from .models import MasterTrackPoint
            from .traccar_service import haversine_km, MIN_STEP_KM, MAX_SPEED_KMH
        except Exception:
            return 0.0
        total = 0.0
        for source in ('traccar', 'app'):
            points = list(MasterTrackPoint.objects.filter(
                master=master, source=source, recorded_at__gte=start, recorded_at__lte=end,
            ).order_by('recorded_at'))
            prev = None
            for p in points:
                if prev is not None:
                    step = haversine_km(prev.latitude, prev.longitude, p.latitude, p.longitude)
                    seconds = max((p.recorded_at - prev.recorded_at).total_seconds(), 1)
                    speed = step / (seconds / 3600.0)
                    if step >= MIN_STEP_KM and speed <= MAX_SPEED_KMH:
                        total += step
                prev = p
        return round(total, 1)

    @staticmethod
    def _master_rating(master):
        """Место мастера среди других по закрытым заявкам за текущий месяц."""
        if not master:
            return None
        from django.db.models import Count, Q as _Q
        from . import sla as sla_module
        today = timezone.localdate()
        first = today.replace(day=1)
        rows = Order.objects.filter(status__in=sla_module.DONE_STATUSES).filter(
            _Q(completed_at__date__range=(first, today)) |
            _Q(confirmed_at__date__range=(first, today))
        ).values('master_id').annotate(c=Count('id'))
        counts = {r['master_id']: r['c'] for r in rows}
        my = counts.get(master.id, 0)
        total_masters = max(Master.objects.count(), len(counts))
        place = 1 + sum(1 for mid, c in counts.items() if c > my)
        return {
            'place': place,
            'total': total_masters,
            'closed_orders': my,
            'period': 'month',
        }

    def _morning_summary(self, user):
        """Сводка «Доброе утро»: заявки на сегодня, деньги, рейтинг."""
        from . import sla as sla_module

        now = timezone.now()
        today = timezone.localdate()
        hour = timezone.localtime(now).hour
        greeting = 'Доброе утро' if hour < 12 else ('Добрый день' if hour < 18 else 'Добрый вечер')
        master = getattr(user, 'master_profile', None)

        orders_qs = Order.objects.filter(master=master) if master else Order.objects.none()
        active_qs = orders_qs.filter(status__in=sla_module.ACTIVE_STATUSES)
        cfg = sla_module.get_config()

        orders = []
        overdue = 0
        for o in active_qs.select_related('client').order_by('scheduled_at', 'sla_due_at', 'priority')[:20]:
            state = sla_module.sla_state(o, now, cfg)
            if state == 'overdue':
                overdue += 1
            orders.append({
                'id': o.id,
                'number': o.number,
                'address': o.address,
                'status': o.status,
                'status_display': o.get_status_display(),
                'priority': o.priority,
                'priority_display': o.get_priority_display(),
                'order_type_display': o.get_order_type_display(),
                'sla_state': state,
                'sla_due_display': (
                    timezone.localtime(o.sla_due_at).strftime('%H:%M') if o.sla_due_at else ''
                ),
                'scheduled_display': (
                    timezone.localtime(o.scheduled_at).strftime('%H:%M') if o.scheduled_at else ''
                ),
            })

        cash_on_hand = 0.0
        cash_count = 0
        if master:
            agg = MasterCashDebt.objects.filter(
                master=master, is_paid_to_office=False
            ).aggregate(s=Sum('amount'))
            cash_on_hand = round(float(agg['s'] or 0), 2)
            cash_count = MasterCashDebt.objects.filter(master=master, is_paid_to_office=False).count()

        return {
            'greeting': f'{greeting}, {user.first_name or user.username}!',
            'date': today.isoformat(),
            'orders_today': active_qs.count(),
            'overdue': overdue,
            'scheduled_today': active_qs.filter(scheduled_at__date=today).count(),
            'orders_new': active_qs.filter(status__in=('new', 'assigned')).count(),
            'orders_in_work': active_qs.filter(status__in=('accepted', 'in_progress', 'paused', 'need_help')).count(),
            'cash_on_hand': cash_on_hand,
            'cash_count': cash_count,
            'rating': self._master_rating(master),
            'orders': orders,
            # Есть ли у мастера автомобиль (без авто одометр не спрашиваем)
            'has_vehicle': bool(getattr(master, 'has_vehicle', True)) if master else True,
            # Прошлая смена без конечного пробега — надо спросить у мастера
            'pending_odometer': self._pending_odometer_info(user),
            # Предполагаемый график работы мастера
            'schedule': self._master_schedule_info(user),
        }

    @staticmethod
    def _master_schedule_info(user):
        try:
            from .shift_service import master_schedule
            return master_schedule(getattr(user, 'master_profile', None))
        except Exception:
            return None

    @staticmethod
    def _pending_odometer_info(user):
        try:
            from .shift_service import pending_odometer_info
            return pending_odometer_info(user)
        except Exception:
            return None

    @action(detail=False, methods=['get'])
    def morning(self, request):
        """Сводка перед открытием смены — «Доброе утро»."""
        try:
            from .shift_service import auto_close_shifts
            auto_close_shifts(user=request.user)
        except Exception:
            pass
        _heal_shift_flag(request.user)
        return Response(self._morning_summary(request.user))

    @action(detail=False, methods=['post'])
    def start(self, request):
        try:
            profile = request.user.profile
        except UserProfile.DoesNotExist:
            UserProfile.objects.create(user=request.user, role='master')
            profile = request.user.profile
        # Сначала лечим рассинхрон (флаг без смены / смена без флага)
        try:
            from .shift_service import auto_close_shifts
            auto_close_shifts(user=request.user)
        except Exception:
            pass
        _heal_shift_flag(request.user)
        profile = request.user.profile
        if profile.is_on_shift:
            return Response({'error': 'Смена уже начата'}, status=400)

        # Прошлая смена осталась без конечного пробега одометра — просим ввести
        pending = self._pending_odometer_info(request.user)
        if pending:
            prev_raw = request.data.get('prev_odometer_end')
            if prev_raw in (None, ''):
                return Response({
                    'error': (
                        f"В прошлой смене ({pending['date_display']}) не указан пробег на конец смены. "
                        'Введите показание одометра, чтобы открыть смену.'
                    ),
                    'need_prev_odometer': True,
                    'pending_odometer': pending,
                }, status=400)
            try:
                prev_value = self._parse_odometer(prev_raw)
            except ValueError:
                return Response({'error': 'Некорректный пробег одометра за прошлую смену'}, status=400)
            from .shift_service import apply_pending_odometer
            _, err = apply_pending_odometer(request.user, prev_value)
            if err:
                return Response({
                    'error': err,
                    'need_prev_odometer': True,
                    'pending_odometer': pending,
                }, status=400)

        try:
            odometer_start = self._parse_odometer(request.data.get('odometer_start'))
        except ValueError:
            return Response({'error': 'Некорректный пробег одометра'}, status=400)

        now = timezone.now()
        profile.is_on_shift = True
        profile.shift_started_at = now
        profile.save()
        shift = WorkShift.objects.create(
            user=request.user, started_at=now, odometer_start=odometer_start,
        )
        data = WorkShiftSerializer(shift).data
        data['morning'] = self._morning_summary(request.user)
        return Response(data, status=201)

    @action(detail=False, methods=['post'])
    def end(self, request):
        from . import sla as sla_module

        try:
            profile = request.user.profile
        except UserProfile.DoesNotExist:
            return Response({'error': 'Профиль не найден'}, status=400)
        _heal_shift_flag(request.user)
        profile = request.user.profile
        shift = WorkShift.objects.filter(user=request.user, is_active=True).first()
        if not shift:
            # Активной смены нет — не ошибка: просто сбрасываем флаг и отдаём пустые итоги
            if profile.is_on_shift:
                profile.is_on_shift = False
                profile.shift_started_at = None
                profile.save(update_fields=['is_on_shift', 'shift_started_at'])
            now = timezone.now()
            return Response({
                'id': None,
                'user_name': request.user.get_full_name() or request.user.username,
                'started_at': None,
                'ended_at': now.isoformat(),
                'is_active': False,
                'orders_total': 0,
                'orders_completed': 0,
                'total_cost': '0.00',
                'total_mileage_km': 0.0,
                'hours_worked': 0.0,
                'odometer_start': None,
                'odometer_end': None,
                'odometer_km': 0.0,
                'gps_km': 0.0,
                'orders_postponed': 0,
                'orders_not_done': 0,
                'summary': {
                    'orders_completed': 0, 'orders_postponed': 0, 'orders_not_done': 0,
                    'orders_total': 0, 'hours_worked': 0.0, 'total_cost': 0.0,
                    'odometer_start': None, 'odometer_end': None, 'odometer_km': 0.0,
                    'gps_km': 0.0, 'has_tracker': False,
                    'rating': self._master_rating(getattr(request.user, 'master_profile', None)),
                    'thanks': 'Спасибо за работу! Хорошего отдыха 👏',
                    'no_active_shift': True,
                },
            })

        try:
            odometer_end = self._parse_odometer(request.data.get('odometer_end'))
        except ValueError:
            return Response({'error': 'Некорректный пробег одометра'}, status=400)
        if odometer_end is not None and shift.odometer_start is not None and odometer_end < shift.odometer_start:
            return Response(
                {'error': f'Конечный пробег ({odometer_end:g} км) меньше начального ({shift.odometer_start:g} км)',
                 'odometer_error': True},
                status=400,
            )

        now = timezone.now()
        master = getattr(request.user, 'master_profile', None)
        from .shift_service import close_shift
        close_shift(shift, odometer_end=odometer_end, ended_at=now)

        profile.is_on_shift = False
        profile.shift_started_at = None
        profile.save(update_fields=['is_on_shift', 'shift_started_at'])

        data = WorkShiftSerializer(shift).data
        data['summary'] = {
            'orders_completed': shift.orders_completed,
            'orders_postponed': shift.orders_postponed,
            'orders_not_done': shift.orders_not_done,
            'orders_total': shift.orders_total,
            'hours_worked': shift.hours_worked,
            'total_cost': float(shift.total_cost or 0),
            'odometer_start': shift.odometer_start,
            'odometer_end': shift.odometer_end,
            'odometer_km': shift.odometer_km,
            'gps_km': shift.gps_km,
            'has_tracker': bool(getattr(master, 'traccar_device', None)) if master else False,
            'rating': self._master_rating(master),
            'thanks': 'Спасибо за работу! Хорошего отдыха 👏',
            'odometer_missing': bool(
                shift.odometer_start is not None and shift.odometer_end is None
            ),
        }
        return Response(data)

    @action(detail=False, methods=['get'])
    def my_today(self, request):
        today = timezone.localdate()
        shifts = WorkShift.objects.filter(user=request.user, started_at__date=today)
        return Response({
            'shifts': WorkShiftSerializer(shifts, many=True).data,
            'total_orders': sum(s.orders_total for s in shifts),
            'total_cost': float(sum(s.total_cost for s in shifts)),
            'total_mileage': round(sum(s.total_mileage_km for s in shifts), 1),
            'total_hours': round(sum(s.hours_worked for s in shifts), 1),
        })


class OrderMediaViewSet(viewsets.ModelViewSet):
    """Фото/видео отчёты по заявке"""
    queryset = OrderMedia.objects.all()
    serializer_class = OrderMediaSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['order', 'file_type']

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user)

    @action(detail=False, methods=['post'], url_path='upload')
    def upload(self, request):
        """Загрузка фото/видео для заявки (multipart: file, order_id, file_type)"""
        order_id = request.data.get('order_id')
        file_type = request.data.get('file_type', 'image')
        notes = request.data.get('notes', '')

        if not order_id:
            return Response({'error': 'order_id обязателен'}, status=400)

        try:
            order = Order.objects.get(id=order_id)
        except Order.DoesNotExist:
            return Response({'error': 'Заявка не найдена'}, status=404)

        if 'file' not in request.FILES:
            return Response({'error': 'Файл не прикреплён'}, status=400)

        media = OrderMedia.objects.create(
            order=order,
            file=request.FILES['file'],
            file_type=file_type,
            uploaded_by=request.user,
            notes=notes,
        )
        return Response(OrderMediaSerializer(media).data, status=201)


class PushTokenViewSet(viewsets.ModelViewSet):
    """Push-токены для уведомлений (Expo)"""
    queryset = PushToken.objects.all()
    serializer_class = PushTokenSerializer
    http_method_names = ['post', 'delete', 'get']

    def create(self, request, *args, **kwargs):
        """Регистрация push-токена"""
        token = request.data.get('token', '').strip()
        platform = request.data.get('platform', 'android')
        if not token:
            return Response({'error': 'token обязателен'}, status=400)
        obj, created = PushToken.objects.update_or_create(
            token=token,
            defaults={'user': request.user, 'platform': platform, 'is_active': True}
        )
        return Response(PushTokenSerializer(obj).data, status=201 if created else 200)

    def get_queryset(self):
        return PushToken.objects.filter(user=self.request.user)


def send_push_notification(user_id, title, body, data=None):
    """Отправить уведомление: Telegram + Expo Push + FCM + WebSocket"""
    from .telegram_service import send_notification_to_user
    print(f'[Push] Sending to user_id={user_id}: title="{title}"')
    # Telegram-бот (если сотрудник привязан)
    result_telegram = send_notification_to_user(user_id, title, body)
    # Expo Push — если у пользователя ещё остались ExpoPushToken'ы
    result_expo = _send_expo_push(user_id, title, body, data)
    # Firebase Cloud Messaging — прямая отправка на FCM-токены (локальные APK)
    result_fcm = _send_fcm_push(user_id, title, body, data)
    # WebSocket — мгновенная доставка (Channels)
    result_ws = _send_ws_notification(user_id, title, body, data)
    print(f'[Push] Result for user_id={user_id}: via_telegram={result_telegram}, via_expo={result_expo}, '
          f'via_fcm={result_fcm}, via_ws={result_ws}')


def _send_fcm_push(user_id, title, body, data=None):
    """Прямая отправка в FCM (HTTP v1) на обычные FCM-токены (APK, собранные локально)"""
    from . import fcm

    tokens = list(PushToken.objects.filter(user_id=user_id, is_active=True)
                  .exclude(token__startswith='ExponentPushToken'))
    if not tokens:
        return False
    if not fcm.is_configured():
        print('[FCM] Сервис-аккаунт Firebase не найден — push пропущен')
        return False

    any_ok = False
    for pt in tokens:
        ok, error = fcm.send_to_token(pt.token, title, body, data)
        if ok:
            any_ok = True
            continue
        print('[FCM] Ошибка для токена {}…: {}'.format(pt.token[:16], error))
        # FCM сообщает UNREGISTERED, если приложение удалено/токен устарел
        if 'UNREGISTERED' in error or 'INVALID_ARGUMENT' in error:
            PushToken.objects.filter(id=pt.id).update(is_active=False)
    return any_ok



def _broadcast_ws_chat(message, recipient_ids):
    """Мгновенная доставка сообщения чата по WebSocket (без опроса)"""
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        layer = get_channel_layer()
        if layer is None:
            return False
        payload = {
            'id': message.id,
            'sender': message.sender_id,
            'sender_name': message.sender.get_full_name() or message.sender.username,
            'recipient': message.recipient_id,
            'is_broadcast': message.is_broadcast,
            'text': message.text,
            'created_at': message.created_at.isoformat(),
        }
        for uid in recipient_ids:
            async_to_sync(layer.group_send)(
                f'user_{uid}', {'type': 'chat_message', 'message': payload})
        return True
    except Exception as e:
        print(f'[WS chat] error: {e}')
        return False


def _send_ws_notification(user_id, title, body, data=None):
    """Отправить уведомление через WebSocket (Channels layer)."""
    try:
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return False
        async_to_sync(channel_layer.group_send)(
            f'user_{user_id}',
            {
                'type': 'notification_message',
                'title': title,
                'body': body,
                'data': data or {},
            }
        )
        return True
    except Exception as e:
        print(f'[WS] Layer error: {e}')
        return False


def _send_expo_push(user_id, title, body, data=None):
    """Отправить push-уведомление через Expo Push API на все активные токены пользователя."""
    import requests as expo_requests
    tokens = PushToken.objects.filter(user_id=user_id, is_active=True,
                                      token__startswith='ExponentPushToken')
    if not tokens:
        return False

    messages = []
    for pt in tokens:
        msg = {
            'to': pt.token,
            'title': title,
            'body': body,
            'sound': 'default',
            'priority': 'high',
        }
        if data:
            msg['data'] = data
        messages.append(msg)

    if not messages:
        return False

    try:
        # Expo Push API может принимать до 100 сообщений за раз
        # Отправляем чанками по 50 для надёжности
        chunk_size = 50
        all_ok = True
        for i in range(0, len(messages), chunk_size):
            chunk = messages[i:i + chunk_size]
            resp = expo_requests.post(
                'https://exp.host/--/api/v2/push/send',
                json=chunk,
                headers={
                    'Accept': 'application/json',
                    'Accept-Encoding': 'gzip, deflate',
                    'Content-Type': 'application/json',
                },
                timeout=15,
            )
            if resp.status_code != 200:
                print(f'[ExpoPush] HTTP {resp.status_code}: {resp.text[:200]}')
                all_ok = False
                continue

            result = resp.json()
            if 'data' in result:
                for item in result['data']:
                    if item.get('status') == 'error':
                        err = item.get('message', '')
                        print(f'[ExpoPush] Token error: {err}')
                        # Деактивируем невалидные токены
                        if 'DeviceNotRegistered' in err:
                            expo_token = item.get('id') or messages[0].get('to', '')
                            PushToken.objects.filter(token=expo_token).update(is_active=False)
                            print(f'[ExpoPush] Deactivated token: {expo_token[:20]}...')
                        all_ok = False
        return all_ok
    except Exception as e:
        print(f'[ExpoPush] Error: {e}')
        return False


# ==================== Auth endpoints ====================

def _detect_client(request):
    """Определяем, откуда пришёл запрос на вход: веб-интерфейс или мобильное приложение.
    Приоритет — явный параметр client (новые версии приложения),
    иначе смотрим User-Agent: браузер присылает 'Mozilla/...', React Native — okhttp/CFNetwork."""
    client = str(request.data.get('client') or '').strip().lower()
    if client in ('web', 'mobile'):
        return client
    ua = (request.META.get('HTTP_USER_AGENT') or '').strip().lower()
    if not ua:
        return 'unknown'
    if 'mozilla' in ua:
        return 'web'
    return 'mobile'


@api_view(['POST'])
@permission_classes([AllowAny])
def login_view(request):
    """Аутентификация пользователя, возвращает токен и данные пользователя"""
    serializer = LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    username = serializer.validated_data['username']
    password = serializer.validated_data['password']

    user = authenticate(username=username, password=password)
    if not user:
        # Поясняем, если учётка отключена администратором
        from django.contrib.auth.models import User as AuthUser
        disabled = AuthUser.objects.filter(username=username, is_active=False).first()
        if disabled and disabled.check_password(password):
            return Response(
                {'error': 'Учётная запись отключена. Обратитесь к администратору.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(
            {'error': 'Неверные учетные данные'},
            status=status.HTTP_401_UNAUTHORIZED
        )

    # Ограничение по способу доступа (настройка в карточке сотрудника)
    profile = getattr(user, 'profile', None)
    scope = getattr(profile, 'access_scope', 'both') or 'both'
    client = _detect_client(request)
    if not getattr(user, 'is_superuser', False):
        if scope == 'mobile' and client == 'web':
            return Response(
                {'error': 'Доступ разрешён только в мобильном приложении. Обратитесь к администратору.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if scope == 'web' and client == 'mobile':
            return Response(
                {'error': 'Доступ разрешён только в веб-интерфейсе. Обратитесь к администратору.'},
                status=status.HTTP_403_FORBIDDEN,
            )

    token, _ = Token.objects.get_or_create(user=user)

    # Вход в журнал аудита
    try:
        from .middleware import log_manual_action
        log_manual_action(
            user, 'login', 'Авторизация',
            object_repr=user.get_full_name() or user.username,
            object_id=user.id,
            details={'username': user.username, 'role': getattr(profile, 'role', ''),
                     'action_label': 'Вход в систему'},
            request=request,
        )
    except Exception:
        pass

    return Response({
        'token': token.key,
        'user': UserSerializer(user).data,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def logout_view(request):
    """Выход из системы: удаляет токен. Событие в журнал пишет middleware аудита."""
    user = request.user
    Token.objects.filter(user=user).delete()
    return Response({'success': True})


def _heal_shift_flag(user):
    """Приводит флаг «на смене» в профиле в соответствие с активной сменой.

    Раньше флаг мог остаться включённым без самой смены (или наоборот) —
    и мастер не мог ни открыть, ни закрыть смену («Смена уже начата» /
    «Нет активной смены»).
    """
    try:
        profile = user.profile
    except Exception:
        return
    active = WorkShift.objects.filter(user=user, is_active=True).order_by('-started_at').first()
    changed = []
    if active:
        if not profile.is_on_shift:
            profile.is_on_shift = True
            changed.append('is_on_shift')
        if not profile.shift_started_at:
            profile.shift_started_at = active.started_at
            changed.append('shift_started_at')
    else:
        if profile.is_on_shift:
            profile.is_on_shift = False
            changed.append('is_on_shift')
        if profile.shift_started_at:
            profile.shift_started_at = None
            changed.append('shift_started_at')
    if changed:
        profile.save(update_fields=changed)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def me_view(request):
    """Возвращает данные текущего пользователя"""
    try:
        from .shift_service import auto_close_shifts
        auto_close_shifts(user=request.user)
    except Exception:
        pass
    _heal_shift_flag(request.user)
    return Response(UserSerializer(request.user).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def refresh_token_view(request):
    """Обновление токена (ротация)"""
    request.user.auth_token.delete()
    token = Token.objects.create(user=request.user)
    return Response({'token': token.key})


# ══════════════════════════════════════════════════════════════════
# Склад и оборудование
# ══════════════════════════════════════════════════════════════════

class InventoryItemViewSet(viewsets.ModelViewSet):
    """Склад: оборудование (приход, учёт, остатки)"""
    queryset = InventoryItem.objects.prefetch_related(
        'issue_items__issue_order__master__user'
    ).all()
    serializer_class = InventoryItemSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['item_type', 'status', 'storage_location']
    search_fields = ['name', 'serial_number', 'model_name', 'supplier', 'barcode']

    @action(detail=False, methods=['get'])
    def by_barcode(self, request):
        """Поиск товара по штрих-коду (для сканера)"""
        barcode = request.query_params.get('code', '').strip()
        if not barcode:
            return Response({'error': 'Передайте ?code=ШТРИХКОД'}, status=400)
        try:
            item = InventoryItem.objects.get(barcode=barcode)
            return Response(InventoryItemSerializer(item).data)
        except InventoryItem.DoesNotExist:
            return Response({'error': 'Товар с таким штрих-кодом не найден', 'barcode': barcode}, status=404)

    @action(detail=True, methods=['post'])
    def generate_barcode(self, request, pk=None):
        """Сгенерировать новый штрих-код для позиции"""
        item = self.get_object()
        import uuid
        item.barcode = f'SKU-{uuid.uuid4().hex[:8].upper()}'
        item.save(update_fields=['barcode', 'updated_at'])
        return Response(InventoryItemSerializer(item).data)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Сводка по складу"""
        items = InventoryItem.objects.all()
        total_items = items.count()
        in_stock = items.filter(status='in_stock').count()

        # «У мастеров» — считаем по фактически выданному и не закрытому
        from django.db.models import F, Sum
        outstanding = [
            (it.quantity_issued or 0) - (it.quantity_used or 0) - (it.quantity_returned or 0)
            for it in IssueOrderItem.objects.filter(
                issue_order__status__in=['pending', 'received', 'partially_used']
            ).only('quantity_issued', 'quantity_used', 'quantity_returned')
        ]
        issued_total = sum(q for q in outstanding if q > 0)
        with_masters = items.filter(status='with_master').count()
        total_value = sum(
            (i.sale_price or 0) * i.quantity
            for i in items.filter(status__in=['in_stock', 'with_master'])
        )
        by_type = {}
        for t in InventoryItem.ITEM_TYPES:
            cnt = items.filter(item_type=t[0]).count()
            if cnt:
                by_type[str(t[1])] = cnt
        return Response({
            'total_items': total_items,
            'in_stock': in_stock,
            'with_masters': with_masters,
            'issued_total': issued_total,
            'total_value': float(total_value),
            'by_type': by_type,
        })

    @action(detail=True, methods=['post'])
    def upload_photo(self, request, pk=None):
        """Загрузить фото товара (multipart, поле 'photo')"""
        item = self.get_object()
        file = request.FILES.get('photo') or request.FILES.get('file')
        if not file:
            return Response({'error': 'Передайте файл в поле "photo"'}, status=400)
        ext = (file.name.rsplit('.', 1)[-1] if '.' in file.name else '').lower()
        if ext not in ('jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'heic'):
            return Response({'error': 'Поддерживаются только изображения (jpg, png, webp)'}, status=400)
        if item.photo:
            item.photo.delete(save=False)
        item.photo = file
        item.save(update_fields=['photo', 'updated_at'])
        return Response(InventoryItemSerializer(item, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def clear_photo(self, request, pk=None):
        """Удалить загруженное фото товара"""
        item = self.get_object()
        if item.photo:
            item.photo.delete(save=False)
            item.photo = None
        item.photo_url = ''
        item.save(update_fields=['photo', 'photo_url', 'updated_at'])
        return Response(InventoryItemSerializer(item, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def add_stock(self, request, pk=None):
        """Приход на склад (простой, без накладной)"""
        item = self.get_object()
        qty = int(request.data.get('quantity', 0))
        if qty <= 0:
            return Response({'error': 'Укажите количество > 0'}, status=400)
        InventoryMovement.objects.create(
            item=item, movement_type='in', quantity=qty,
            performed_by=request.user,
            notes=request.data.get('notes', 'Приход на склад')
        )
        return Response(InventoryItemSerializer(item).data)

    @action(detail=True, methods=['post'])
    def issue_to_master(self, request, pk=None):
        """Выдать мастеру"""
        item = self.get_object()
        master_id = request.data.get('master_id')
        qty = int(request.data.get('quantity', 1))
        if not master_id:
            return Response({'error': 'Укажите master_id'}, status=400)
        try:
            master = Master.objects.get(id=master_id)
        except Master.DoesNotExist:
            return Response({'error': 'Мастер не найден'}, status=404)
        if item.quantity < qty:
            return Response({'error': f'Недостаточно на складе (доступно: {item.quantity})'}, status=400)

        # Создаём расходный ордер, чтобы материал числился в ЗИПе сотрудника
        # и корректно отображался в «У мастеров» (а не только в движениях).
        issue_order = IssueOrder.objects.create(
            master=master, issued_by=request.user, status='pending',
            notes=request.data.get('notes', f'Выдано мастеру {master}'),
        )
        IssueOrderItem.objects.create(
            issue_order=issue_order, inventory_item=item,
            source='warehouse', quantity_issued=qty,
        )
        InventoryMovement.objects.create(
            item=item, movement_type='out_to_master', quantity=qty,
            master=master, performed_by=request.user,
            notes=request.data.get('notes', f'Выдано мастеру {master}')
        )
        item.refresh_from_db()
        return Response(InventoryItemSerializer(item, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def return_from_repair(self, request, pk=None):
        """Вернуть оборудование из ремонта на склад"""
        item = self.get_object()
        if item.status != 'repair':
            return Response({'error': 'Оборудование не в ремонте'}, status=400)
        InventoryMovement.objects.create(
            item=item, movement_type='from_repair', quantity=item.quantity,
            performed_by=request.user,
            notes=request.data.get('notes', 'Возврат из ремонта')
        )
        return Response(InventoryItemSerializer(item).data)


class InventoryMovementViewSet(viewsets.ReadOnlyModelViewSet):
    """Движения оборудования (только чтение)"""
    queryset = InventoryMovement.objects.select_related('item', 'master', 'master__user', 'order', 'performed_by', 'supply_invoice', 'supply_invoice__supplier')
    serializer_class = InventoryMovementSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['movement_type', 'master', 'item']

    def get_queryset(self):
        qs = super().get_queryset()
        master_id = self.request.query_params.get('master_id')
        if master_id:
            qs = qs.filter(master_id=master_id)
        return qs


# ══════════════════════════════════════════════════════════════════
# Поставщики и накладные
# ══════════════════════════════════════════════════════════════════

class SupplierViewSet(viewsets.ModelViewSet):
    """Поставщики оборудования"""
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'inn', 'phone', 'email']


class SupplyInvoiceViewSet(viewsets.ModelViewSet):
    """Накладные поставщиков"""
    queryset = SupplyInvoice.objects.select_related('supplier', 'received_by').prefetch_related('items__inventory_item')
    serializer_class = SupplyInvoiceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['status', 'supplier']
    search_fields = ['invoice_number', 'supplier__name']

    def get_serializer_class(self):
        if self.action == 'create':
            return SupplyInvoiceCreateSerializer
        if self.action in ('receive', 'partial_update'):
            return SupplyInvoiceReceiveSerializer
        return SupplyInvoiceSerializer

    def create(self, request, *args, **kwargs):
        """Создать накладную с позициями одним запросом"""
        serializer = SupplyInvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        supplier = get_object_or_404(Supplier, id=data['supplier_id'])

        invoice = SupplyInvoice.objects.create(
            supplier=supplier,
            invoice_number=data['invoice_number'],
            invoice_date=data['invoice_date'],
            notes=data.get('notes', ''),
            status='draft'
        )

        items_data = data.get('items', [])
        for item_data in items_data:
            inv_item = None
            if item_data.get('inventory_item_id'):
                inv_item = get_object_or_404(InventoryItem, id=item_data['inventory_item_id'])
            elif item_data.get('new_item'):
                # Новая номенклатура, впервые поступающая по этой накладной.
                # Создаём карточку товара с нулевым остатком — на склад он
                # попадёт только после приёмки (оприходования).
                ni = item_data['new_item'] or {}
                name = (ni.get('name') or '').strip()
                if not name:
                    return Response(
                        {'error': 'Для новой позиции укажите название'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                inv_item = InventoryItem.objects.create(
                    name=name,
                    item_type=ni.get('item_type') or 'other',
                    model_name=ni.get('model_name', ''),
                    serial_number=ni.get('serial_number', ''),
                    unit=ni.get('unit') or 'шт.',
                    quantity=0,
                    status='in_stock',
                    cost_price=item_data.get('unit_price') or ni.get('cost_price') or None,
                    supplier=supplier.name,
                    notes=f'Поступило по накладной №{invoice.invoice_number} от {invoice.invoice_date}',
                )
            if inv_item is None:
                continue
            SupplyInvoiceItem.objects.create(
                invoice=invoice,
                inventory_item=inv_item,
                quantity_ordered=item_data.get('quantity_ordered', 0),
                quantity_received=item_data.get('quantity_received', 0),
                unit_price=item_data.get('unit_price', inv_item.cost_price or 0),
                notes=item_data.get('notes', ''),
            )
        invoice.recalculate_totals()

        # Если все позиции уже приняты — сразу применяем
        if invoice.items.filter(quantity_received__gt=0).exists():
            invoice.apply_received(request.user)
            invoice.refresh_from_db()

        return Response(SupplyInvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        """Принять товар по накладной: обновить quantity_received и оприходовать"""
        invoice = self.get_object()
        if invoice.status == 'cancelled':
            return Response({'error': 'Накладная отменена'}, status=400)

        serializer = SupplyInvoiceReceiveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        items_data = {it['inventory_item_id']: it for it in serializer.validated_data['items']}

        for item in invoice.items.all():
            if item.inventory_item_id in items_data:
                new_qty = items_data[item.inventory_item_id].get('quantity_received', item.quantity_received)
                item.quantity_received = min(new_qty, item.quantity_ordered)  # не больше заказанного
                item.save(update_fields=['quantity_received'])

        invoice.apply_received(request.user)
        invoice.recalculate_totals()
        invoice.refresh_from_db()

        return Response(SupplyInvoiceSerializer(invoice).data)

    @action(detail=True, methods=['post'])
    def add_item(self, request, pk=None):
        """Добавить позицию в существующую накладную"""
        invoice = self.get_object()
        if invoice.status in ('received', 'cancelled'):
            return Response({'error': 'Нельзя редактировать принятую/отменённую накладную'}, status=400)

        inv_item = get_object_or_404(InventoryItem, id=request.data.get('inventory_item_id'))
        item, created = SupplyInvoiceItem.objects.update_or_create(
            invoice=invoice,
            inventory_item=inv_item,
            defaults={
                'quantity_ordered': request.data.get('quantity_ordered', 1),
                'quantity_received': request.data.get('quantity_received', 0),
                'unit_price': request.data.get('unit_price', inv_item.cost_price or 0),
                'notes': request.data.get('notes', ''),
            }
        )
        invoice.recalculate_totals()
        return Response(SupplyInvoiceSerializer(invoice).data)

    @action(detail=True, methods=['post'])
    def remove_item(self, request, pk=None):
        """Удалить позицию из накладной"""
        invoice = self.get_object()
        if invoice.status in ('received', 'cancelled'):
            return Response({'error': 'Нельзя редактировать принятую/отменённую накладную'}, status=400)

        item_id = request.data.get('item_id')
        SupplyInvoiceItem.objects.filter(id=item_id, invoice=invoice).delete()
        invoice.recalculate_totals()
        return Response(SupplyInvoiceSerializer(invoice).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Отменить накладную"""
        invoice = self.get_object()
        if invoice.status == 'received':
            return Response({'error': 'Нельзя отменить уже принятую накладную'}, status=400)
        invoice.status = 'cancelled'
        invoice.save()
        return Response(SupplyInvoiceSerializer(invoice).data)


# ══════════════════════════════════════════════════════════════════
# Склад v3: Расходные ордера и заявки на закупку
# ══════════════════════════════════════════════════════════════════

class IssueOrderViewSet(viewsets.ModelViewSet):
    """Расходные ордера — выдача материалов со склада под заявку"""
    queryset = IssueOrder.objects.select_related('order', 'master__user', 'issued_by').prefetch_related('items__inventory_item')
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['order', 'master', 'status']

    def get_serializer_class(self):
        if self.action == 'create':
            return IssueOrderCreateSerializer
        return IssueOrderSerializer

    def create(self, request):
        serializer = IssueOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order_id = data.get('order_id')
        order = None
        if order_id:
            order = get_object_or_404(Order, id=order_id)
        master = get_object_or_404(Master, id=data['master_id'])
        issue_order = IssueOrder.objects.create(order=order, master=master, issued_by=request.user, notes=data.get('notes', ''))
        for item_data in data.get('items', []):
            inv_item = get_object_or_404(InventoryItem, id=item_data['inventory_item_id'])
            qty = item_data.get('quantity_issued', 1)
            source = item_data.get('source', 'warehouse')
            serials = item_data.get('serials', [])
            # Валидация: количество серийников не превышает количество
            if serials:
                serials = serials[:qty]
            IssueOrderItem.objects.create(
                issue_order=issue_order, inventory_item=inv_item,
                source=source, quantity_issued=qty,
                issued_serials=serials,
                need_return_old=item_data.get('need_return_old', False),
                old_item_description=item_data.get('old_item_description', ''),
                old_item_serial=item_data.get('old_item_serial', ''),
                notes=item_data.get('notes', ''),
            )
            # Если требуется возврат старого оборудования — создаём долг за мастером
            if item_data.get('need_return_old', False) and order and master:
                MasterInventoryDebt.objects.create(
                    master=master,
                    order=order,
                    item=inv_item,
                    description=item_data.get('old_item_description', '') or inv_item.name,
                    serial_number=item_data.get('old_item_serial', ''),
                    quantity=item_data.get('quantity_issued', 1),
                    notes=f'Требуется возврат старого оборудования по заявке #{order.number}',
                )
            if source == 'warehouse':
                InventoryMovement.objects.create(item=inv_item, movement_type='out_to_master', quantity=qty, master=master, order=order, performed_by=request.user, notes=f'Ордер №{issue_order.id}')
            # Для master_zip — движение не создаётся, т.к. материал уже у мастера
        return Response(IssueOrderSerializer(issue_order).data, status=201)

    @action(detail=True, methods=['post'])
    def receive(self, request, pk=None):
        """Сотрудник подтверждает получение материалов"""
        issue_order = self.get_object()
        if issue_order.status != 'pending':
            return Response({'error': 'Ордер уже получен или закрыт'}, status=400)
        issue_order.status = 'received'
        issue_order.received_at = timezone.now()
        issue_order.confirmed_by = request.user
        issue_order.save()
        return Response(IssueOrderSerializer(issue_order).data)

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        """Мастер подтверждает получение и фактическое количество.

        Принимает items: [{item_id, quantity_confirmed}]. Если фактически принято
        меньше выданного — недостача возвращается на склад и фиксируется.
        """
        issue_order = self.get_object()
        if issue_order.status != 'pending':
            return Response({'error': 'Ордер уже подтверждён'}, status=400)

        user = request.user
        is_owner = bool(issue_order.master and issue_order.master.user_id == user.id)
        from .permissions import user_has
        if not (is_owner or user_has(user, 'inventory_manage')):
            return Response({'error': 'Нет прав подтверждать этот ордер'}, status=403)

        data = {}
        for it in (request.data.get('items') or []):
            try:
                data[int(it.get('item_id'))] = it
            except (TypeError, ValueError):
                continue

        problems = []
        for item in issue_order.items.all():
            d = data.get(item.id, {})
            raw = d.get('quantity_confirmed', None)
            if raw is None or raw == '':
                confirmed = item.quantity_issued
            else:
                try:
                    confirmed = int(float(raw))
                except (TypeError, ValueError):
                    confirmed = item.quantity_issued
            confirmed = max(0, min(confirmed, item.quantity_issued))
            item.quantity_confirmed = confirmed
            shortage = item.quantity_issued - confirmed
            if shortage > 0:
                item.quantity_returned = (item.quantity_returned or 0) + shortage
                InventoryMovement.objects.create(
                    item=item.inventory_item, movement_type='return_from_master',
                    quantity=shortage, master=issue_order.master,
                    performed_by=user,
                    notes=(f'Не принято при получении (ордер №{issue_order.id}): '
                           f'выдано {item.quantity_issued}, принято {confirmed}')
                )
                problems.append({
                    'item': item.inventory_item.name,
                    'issued': item.quantity_issued,
                    'confirmed': confirmed,
                    'shortage': shortage,
                })
            item.save(update_fields=['quantity_confirmed', 'quantity_returned'])

        issue_order.status = 'received'
        issue_order.received_at = timezone.now()
        issue_order.confirmed_by = user
        issue_order.save(update_fields=['status', 'received_at', 'confirmed_by'])

        # Уведомляем кладовщика/выдавшего о расхождениях
        if problems and issue_order.issued_by:
            try:
                text = '; '.join(f"{p['item']}: выдано {p['issued']}, принято {p['confirmed']}" for p in problems)
                send_push_notification(
                    issue_order.issued_by_id,
                    '⚠️ Расхождение при получении материалов',
                    text[:180],
                    {'type': 'issue_discrepancy', 'issue_order_id': issue_order.id},
                )
            except Exception as e:
                print('[IssueOrder] notify error:', e)

        payload = IssueOrderSerializer(issue_order).data
        payload['discrepancies'] = problems
        return Response(payload)

    @action(detail=True, methods=['post'])
    def report_usage(self, request, pk=None):
        """Сотрудник отчитывается: сколько использовал, сколько вернул и куда (с серийными номерами)"""
        issue_order = self.get_object()
        items_data = {it['item_id']: it for it in request.data.get('items', [])}
        for item in issue_order.items.all():
            if item.inventory_item_id in items_data:
                d = items_data[item.inventory_item_id]
                item.quantity_used = d.get('quantity_used', item.quantity_used)
                item.quantity_returned = d.get('quantity_returned', item.quantity_returned)
                item.old_item_returned = d.get('old_item_returned', item.old_item_returned)
                if 'return_type' in d:
                    item.return_type = d['return_type']
                # Серийные номера возвращённого оборудования
                returned_serials = d.get('returned_serials', [])
                if returned_serials:
                    item.returned_serials = returned_serials
                item.save()
                if item.quantity_returned > 0:
                    inv_item = item.inventory_item
                    serials_note = f', серийники: {", ".join(returned_serials)}' if returned_serials else ''
                    # Определяем тип движения по return_type
                    if item.return_type == 'repair':
                        inv_item.status = 'defective'  # в ремонт → статус брак/ремонт
                        inv_item.save(update_fields=['status', 'updated_at'])
                        InventoryMovement.objects.create(item=inv_item, movement_type='defect', quantity=item.quantity_returned, master=issue_order.master, order=issue_order.order, performed_by=request.user, notes=f'В ремонт по ордеру №{issue_order.id}{serials_note}')
                    elif item.return_type == 'defect':
                        inv_item.status = 'defective'
                        inv_item.save(update_fields=['status', 'updated_at'])
                        InventoryMovement.objects.create(item=inv_item, movement_type='defect', quantity=item.quantity_returned, master=issue_order.master, order=issue_order.order, performed_by=request.user, notes=f'Брак по ордеру №{issue_order.id}{serials_note}')
                    else:
                        # Рабочее или по умолчанию — возврат на склад
                        # (остаток и статус обновит InventoryMovement.save)
                        InventoryMovement.objects.create(item=inv_item, movement_type='return_from_master', quantity=item.quantity_returned, master=issue_order.master, order=issue_order.order, performed_by=request.user, notes=f'Возврат по ордеру №{issue_order.id}{serials_note}')
        from django.db.models import F as _F
        all_used = not issue_order.items.filter(quantity_issued__gt=_F('quantity_used') + _F('quantity_returned')).exists()
        issue_order.status = 'fully_used' if all_used else 'partially_used'
        issue_order.completed_at = timezone.now()
        issue_order.save()
        return Response(IssueOrderSerializer(issue_order).data)


class PurchaseRequestViewSet(viewsets.ModelViewSet):
    """Заявки на закупку"""
    queryset = PurchaseRequest.objects.select_related('estimate', 'order', 'created_by').prefetch_related('items')
    serializer_class = PurchaseRequestSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status']

    def create(self, request):
        data = request.data
        pr = PurchaseRequest.objects.create(
            estimate_id=data.get('estimate_id'),
            order_id=data.get('order_id'),
            created_by=request.user,
            notes=data.get('notes', ''),
            status='pending',
        )
        for item_data in data.get('items', []):
            PurchaseRequestItem.objects.create(
                purchase_request=pr,
                inventory_item_id=item_data.get('inventory_item_id'),
                name=item_data.get('name', 'Без названия'),
                quantity=item_data.get('quantity', 1),
                unit=item_data.get('unit', 'шт.'),
                estimated_price=item_data.get('estimated_price'),
                supplier_id=item_data.get('supplier_id'),
                notes=item_data.get('notes', ''),
            )
        return Response(PurchaseRequestSerializer(pr).data, status=201)

    @action(detail=True, methods=['post'])
    def mark_ordered(self, request, pk=None):
        pr = self.get_object()
        pr.status = 'ordered'
        pr.save()
        return Response(PurchaseRequestSerializer(pr).data)

    @action(detail=True, methods=['post'])
    def mark_received(self, request, pk=None):
        pr = self.get_object()
        pr.status = 'received'
        pr.save()
        return Response(PurchaseRequestSerializer(pr).data)


# ══════════════════════════════════════════════════════════════════
# Финансы
# ══════════════════════════════════════════════════════════════════

class PaymentViewSet(viewsets.ModelViewSet):
    """Оплаты по заявкам"""
    queryset = Payment.objects.select_related('order', 'order__client', 'received_by')
    serializer_class = PaymentSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['payment_method', 'is_received', 'order', 'cashier_confirmed']

    def perform_create(self, serializer):
        """Создание оплаты.

        * Мастер получил наличные → фиксируем долг до сдачи кассиру.
        * Мастер принял карту/перевод → ждёт подтверждения кассиром.
        * Сотрудник с правом «Финансы: управление» вносит оплату сам →
          деньги уже в кассе/на карте, сразу подтверждено.
        """
        from .permissions import user_has
        from .cash_views import ensure_cash_debt

        payment = serializer.save()
        user = self.request.user
        master = getattr(user, 'master_profile', None) or payment.collected_by_master

        if not payment.received_by_id:
            payment.received_by = user
        if master and not payment.collected_by_master_id:
            payment.collected_by_master = master
            payment.collected_by_master_at = timezone.now()
        payment.save()

        if master and payment.payment_method == 'cash':
            # наличные у мастера → долг до сдачи в кассу
            ensure_cash_debt(payment, master=master)
        elif not master and user_has(user, 'payments_manage'):
            # сотрудник внёс оплату непосредственно в кассу / на карту
            payment.cashier_confirmed = True
            payment.cashier_confirmed_at = timezone.now()
            payment.cashier_confirmed_by = user
            payment.is_submitted_to_office = True
            payment.save(update_fields=[
                'cashier_confirmed', 'cashier_confirmed_at',
                'cashier_confirmed_by', 'is_submitted_to_office',
            ])

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Финансовая сводка за период"""
        days = int(request.query_params.get('days', 30))
        since = timezone.now() - timedelta(days=days)
        payments = Payment.objects.filter(paid_at__gte=since, is_received=True)
        total = payments.aggregate(s=Sum('amount'))['s'] or 0
        by_method = {}
        for m in Payment.PAYMENT_METHODS:
            s = payments.filter(payment_method=m[0]).aggregate(s=Sum('amount'))['s'] or 0
            if s:
                by_method[str(m[1])] = float(s)
        return Response({
            'total': float(total),
            'count': payments.count(),
            'by_method': by_method,
            'days': days,
        })


class MasterSalaryViewSet(viewsets.ModelViewSet):
    """Зарплаты мастеров"""
    queryset = MasterSalary.objects.select_related('master', 'master__user')
    serializer_class = MasterSalarySerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['master', 'status']

    @action(detail=False, methods=['post'])
    def calculate(self, request):
        """Рассчитать зарплату мастера за период"""
        master_id = request.data.get('master_id')
        period_start = request.data.get('period_start')
        period_end = request.data.get('period_end')
        commission = float(request.data.get('commission_percent', 30))

        if not master_id or not period_start or not period_end:
            return Response({'error': 'Укажите master_id, period_start, period_end'}, status=400)

        try:
            master = Master.objects.get(id=master_id)
        except Master.DoesNotExist:
            return Response({'error': 'Мастер не найден'}, status=404)

        orders = Order.objects.filter(
            master=master,
            confirmed_at__date__gte=period_start,
            confirmed_at__date__lte=period_end,
            status='confirmed',
        )

        total_orders = orders.count()
        total_revenue = orders.aggregate(s=Sum('cost'))['s'] or 0
        base_salary = float(total_revenue) * commission / 100
        bonus = float(request.data.get('bonus', 0))
        deduction = float(request.data.get('deduction', 0))
        total_salary = base_salary + bonus - deduction

        salary, _ = MasterSalary.objects.update_or_create(
            master=master, period_start=period_start, period_end=period_end,
            defaults={
                'orders_total': total_orders,
                'orders_completed': orders.count(),
                'total_revenue': total_revenue,
                'commission_percent': commission,
                'bonus': bonus,
                'deduction': deduction,
                'total_salary': max(0, total_salary),
                'notes': request.data.get('notes', ''),
            }
        )
        return Response(MasterSalarySerializer(salary).data)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        salary = self.get_object()
        salary.status = 'approved'
        salary.save(update_fields=['status'])
        return Response(MasterSalarySerializer(salary).data)

    @action(detail=False, methods=['get'])
    def master_debts(self, request):
        """Долги мастеров по наличным и оборудованию"""
        master_id = request.query_params.get('master_id')
        cash_qs = MasterCashDebt.objects.select_related('master', 'master__user', 'order')
        inv_qs = MasterInventoryDebt.objects.select_related('master', 'master__user', 'order', 'item')
        if master_id:
            cash_qs = cash_qs.filter(master_id=master_id, is_paid_to_office=False)
            inv_qs = inv_qs.filter(master_id=master_id, is_returned=False)
        return Response({
            'cash_debts': [{'id': d.id, 'master': str(d.master), 'order': d.order.number, 'amount': float(d.amount), 'is_paid': d.is_paid_to_office} for d in cash_qs],
            'inventory_debts': [{'id': d.id, 'master': str(d.master), 'order': d.order.number, 'description': d.description, 'serial_number': d.serial_number, 'is_returned': d.is_returned, 'submitted_at': d.submitted_at.isoformat() if d.submitted_at else None, 'condition': d.condition} for d in inv_qs],
        })



class MessageViewSet(viewsets.ModelViewSet):
    """Чат между сотрудниками"""
    queryset = Message.objects.all()
    serializer_class = MessageSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    # ВАЖНО: фильтр по recipient здесь НЕ используется — параметр recipient
    # означает «показать диалог с этим сотрудником», а обычный filterset
    # отфильтровал бы только входящие и диалог всегда был бы пустым.
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ['created_at']

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Message.objects.none()

        # Для действий над конкретным сообщением (read/retrieve/update/delete)
        # берём всё, что доступно пользователю: свои, адресованные ему и broadcast.
        # Без этого get_object() искал только в общем чате и отдавал 404.
        if getattr(self, 'action', None) in ('retrieve', 'update', 'partial_update', 'destroy', 'read'):
            return Message.objects.filter(
                Q(sender=user) | Q(recipient=user) | Q(is_broadcast=True)
            ).distinct().select_related('sender', 'recipient')

        recipient_id = self.request.query_params.get('recipient', '').strip()

        if recipient_id:
            # Диалог с конкретным сотрудником: только сообщения между нами
            try:
                rid = int(recipient_id)
                return Message.objects.filter(
                    Q(sender=user, recipient_id=rid) | Q(sender_id=rid, recipient=user)
                ).distinct().select_related('sender', 'recipient')
            except ValueError:
                return Message.objects.none()
        else:
            # Общий чат: только broadcast-сообщения
            return Message.objects.filter(is_broadcast=True).select_related('sender')

    def perform_create(self, serializer):
        message = serializer.save(sender=self.request.user)
        # Автор сразу считается прочитавшим — иначе свой же broadcast висел бы в бейдже
        message.read_by.add(self.request.user)
        self._notify_recipients(message)

    @staticmethod
    def _notify_recipients(message):
        """Push (Expo/Max) + WebSocket о новом сообщении"""
        from django.contrib.auth.models import User as AuthUser

        sender_name = message.sender.get_full_name() or message.sender.username
        if message.attachment_type == 'image':
            preview = (message.text or '📷 Фотография')[:120]
        elif message.attachment_type == 'audio':
            preview = (message.text or '🎤 Голосовое сообщение')[:120]
        elif message.attachment_type == 'file':
            preview = (message.text or '📎 ' + (message.attachment_name or 'Документ'))[:120]
        else:
            preview = (message.text or '')[:120]

        if message.recipient_id:
            recipients = [message.recipient_id]
            title = '💬 {}'.format(sender_name)
        else:
            recipients = list(
                AuthUser.objects.filter(is_active=True)
                .exclude(id=message.sender_id).values_list('id', flat=True)
            )
            title = '📢 Общий чат — {}'.format(sender_name)

        for uid in recipients:
            try:
                send_push_notification(uid, title, preview, {
                    'type': 'message',
                    'message_id': message.id,
                    'sender_id': message.sender_id,
                    'sender_name': sender_name,
                    'is_broadcast': message.is_broadcast,
                    'chat_user_id': 0 if message.is_broadcast else message.sender_id,
                })
            except Exception as e:
                print('[Chat] push error:', e)

        _broadcast_ws_chat(message, recipients)

    @action(detail=False, methods=['get'])
    def conversations(self, request):
        """Список диалогов пользователя: собеседник, последнее сообщение, непрочитанные."""
        from django.contrib.auth.models import User as AuthUser
        from django.db.models import Max

        user = request.user
        qs = Message.objects.filter(
            Q(sender=user) | Q(recipient=user)
        ).select_related('sender', 'recipient').order_by('-created_at')

        dialogs = {}
        for m in qs[:500]:
            other = m.recipient if m.sender_id == user.id else m.sender
            if other is None or other.id == user.id:
                continue
            key = other.id
            if key not in dialogs:
                unread_qs = Message.objects.filter(sender=other, recipient=user).exclude(read_by=user)
                try:
                    role = other.profile.role
                except Exception:
                    role = 'master'
                dialogs[key] = {
                    'user_id': other.id,
                    'full_name': other.get_full_name() or other.username,
                    'username': other.username,
                    'role': role,
                    'last_text': m.text or (
                        '📷 Фотография' if m.attachment_type == 'image'
                        else '🎤 Голосовое' if m.attachment_type == 'audio'
                        else '📎 ' + (m.attachment_name or 'Файл') if m.attachment_type == 'file'
                        else ''
                    ),
                    'last_at': m.created_at,
                    'last_is_mine': m.sender_id == user.id,
                    'unread': unread_qs.count(),
                }

        # Общий чат (broadcast) — отдельная «беседа»
        broadcast_qs = Message.objects.filter(is_broadcast=True).order_by('-created_at')
        last_bc = broadcast_qs.first()
        bc_unread = broadcast_qs.exclude(sender=user).exclude(read_by=user).count()
        broadcast = {
            'user_id': 0,
            'full_name': 'Общий чат',
            'username': 'broadcast',
            'role': 'broadcast',
            'last_text': (last_bc.text or '📎 Вложение') if last_bc else '',
            'last_at': last_bc.created_at.isoformat() if last_bc else None,
            'last_is_mine': bool(last_bc and last_bc.sender_id == user.id),
            'unread': bc_unread,
        }

        items = list(dialogs.values())
        items.sort(key=lambda x: x['last_at'], reverse=True)
        for it in items:
            it['last_at'] = it['last_at'].isoformat()
        if last_bc:
            items.insert(0, broadcast)
        else:
            items.append(broadcast)

        return Response({'conversations': items, 'total_unread': self._total_unread(user)})

    @staticmethod
    def _total_unread(user):
        return Message.objects.filter(
            Q(recipient=user) | Q(is_broadcast=True)
        ).exclude(sender=user).exclude(read_by=user).count()

    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        msg = self.get_object()
        msg.read_by.add(request.user)
        return Response({'status': 'ok'})

    @action(detail=False, methods=['get'])
    def unread_count(self, request):
        user = request.user
        count = Message.objects.filter(
            Q(recipient=user) | Q(is_broadcast=True)
        ).exclude(sender=user).exclude(read_by=user).count()
        return Response({'unread': count})

    @action(detail=False, methods=['get'])
    def users(self, request):
        """Список сотрудников для выбора получателя (с ролью и поиском)."""
        from django.contrib.auth.models import User as AuthUser
        search = request.query_params.get('search', '').strip()

        qs = AuthUser.objects.filter(is_active=True).select_related('profile').order_by('first_name', 'last_name')

        if search:
            qs = qs.filter(
                Q(username__icontains=search) |
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search) |
                Q(profile__role__icontains=search)
            ).distinct()

        role_labels = {
            'admin': 'Админ', 'dispatcher': 'Диспетчер', 'master': 'Мастер',
            'installer': 'Монтажник', 'clerk': 'Делопроизводитель',
            'accountant': 'Бухгалтер', 'cashier': 'Кассир', 'secretary': 'Секретарь',
            'engineer': 'Инженер', 'supervisor': 'Начальник сервиса',
            'operator': 'Оператор', 'sales': 'Менеджер продаж', 'warehouse': 'Кладовщик',
            'tech_support': 'Техподдержка', 'chief_engineer': 'Главный инженер',
            'tech_director': 'Технический директор', 'executive_director': 'Исполнительный директор',
            'general_director': 'Генеральный директор',
        }

        users = []
        for u in qs[:100]:
            try:
                role = u.profile.role
            except Exception:
                role = 'master'
            full_name = f"{u.first_name} {u.last_name}".strip() or u.username
            users.append({
                'id': u.id,
                'username': u.username,
                'first_name': u.first_name,
                'last_name': u.last_name,
                'full_name': full_name,
                'role': role,
                'role_label': role_labels.get(role, role),
            })

        return Response(users)


# ══════════════════════════════════════════════════════════════════
# Сметы и КП — viewsets
# ══════════════════════════════════════════════════════════════════

class LegalEntityViewSet(viewsets.ModelViewSet):
    """Юрлица компании"""
    queryset = LegalEntity.objects.all()
    serializer_class = LegalEntitySerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'short_name', 'inn']

    @action(detail=True, methods=['post'])
    def delete_logo(self, request, pk=None):
        le = self.get_object()
        if le.cp_logo_file:
            le.cp_logo_file.delete(save=False)
            le.cp_logo_file = None
            le.save(update_fields=['cp_logo_file'])
        return Response({'success': True})

    @action(detail=True, methods=['post'])
    def delete_signature(self, request, pk=None):
        le = self.get_object()
        if le.cp_signature_file:
            le.cp_signature_file.delete(save=False)
            le.cp_signature_file = None
            le.save(update_fields=['cp_signature_file'])
        return Response({'success': True})

    @action(detail=True, methods=['post'])
    def delete_stamp(self, request, pk=None):
        le = self.get_object()
        if le.stamp_file:
            le.stamp_file.delete(save=False)
            le.stamp_file = None
            le.save(update_fields=['stamp_file'])
        return Response({'success': True})


class LegalEntityBankAccountViewSet(viewsets.ModelViewSet):
    """Расчётные счета юрлиц (для счетов, актов и УПД)"""
    queryset = LegalEntityBankAccount.objects.all()
    serializer_class = LegalEntityBankAccountSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['legal_entity', 'is_default', 'is_active']
    ordering_fields = ['title', 'is_default']


class EstimateServiceViewSet(viewsets.ModelViewSet):
    """Справочник услуг и работ для смет"""
    queryset = EstimateService.objects.all()
    serializer_class = EstimateServiceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['category', 'is_active']
    search_fields = ['name']
    ordering_fields = ['name', 'category', 'sale_price', 'cost_price']


def _money(value, currency='₽'):
    """Форматирование суммы: 1 234,56 ₽"""
    try:
        num = float(value or 0)
    except (TypeError, ValueError):
        num = 0.0
    text = f'{num:,.2f}'.replace(',', ' ').replace('.', ',')
    return f'{text} {currency}'


# ── Сумма прописью (для актов и счетов) ──────────────────────────────────────
_NUM_0_19 = ['ноль', 'один', 'два', 'три', 'четыре', 'пять', 'шесть', 'семь', 'восемь', 'девять',
             'десять', 'одиннадцать', 'двенадцать', 'тринадцать', 'четырнадцать', 'пятнадцать',
             'шестнадцать', 'семнадцать', 'восемнадцать', 'девятнадцать']
_TENS = ['', '', 'двадцать', 'тридцать', 'сорок', 'пятьдесят', 'шестьдесят',
         'семьдесят', 'восемьдесят', 'девяносто']
_HUNDREDS = ['', 'сто', 'двести', 'триста', 'четыреста', 'пятьсот',
             'шестьсот', 'семьсот', 'восемьсот', 'девятьсот']
_FEMININE = {'один': 'одна', 'два': 'две'}
_MONTHS_GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
               'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']


def _plural(count, one, few, many):
    n = abs(int(count)) % 100
    if 11 <= n <= 19:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def _triad_to_words(num, feminine=False):
    words = []
    n = int(num)
    if n >= 100:
        words.append(_HUNDREDS[n // 100])
        n %= 100
    if n >= 20:
        words.append(_TENS[n // 10])
        n %= 10
        if n:
            words.append(_NUM_0_19[n])
    elif n > 0:
        words.append(_NUM_0_19[n])
    if feminine:
        words = [_FEMININE.get(w, w) for w in words]
    return words


def amount_in_words(amount):
    """10038.00 → «Десять тысяч тридцать восемь рублей 00 копеек»"""
    total = float(amount or 0)
    rub = int(total)
    kop = int(round((total - rub) * 100))
    if kop >= 100:
        rub += 1
        kop = 0

    groups = [(1_000_000_000, 'миллиард', 'миллиарда', 'миллиардов', False),
              (1_000_000, 'миллион', 'миллиона', 'миллионов', False),
              (1_000, 'тысяча', 'тысячи', 'тысяч', True)]
    words = []
    rest = rub
    for value, one, few, many, fem in groups:
        cnt = rest // value
        rest %= value
        if cnt:
            words += _triad_to_words(cnt, feminine=fem)
            words.append(_plural(cnt, one, few, many))
    if rest or not words:
        words += _triad_to_words(rest)
    if not words:
        words = ['ноль']
    words.append(_plural(rub, 'рубль', 'рубля', 'рублей'))

    text = ' '.join(w for w in words if w)
    text = '{} {:02d} {}'.format(text, kop, _plural(kop, 'копейка', 'копейки', 'копеек'))
    return text[0].upper() + text[1:]


def _ru_date_long(date_obj):
    """20 октября 2026 г."""
    return '{} {} {} г.'.format(date_obj.day, _MONTHS_GEN[date_obj.month - 1], date_obj.year)


def _doc_styles(color='#1a3e60'):
    return f'''
@page {{ size: A4; margin: 10mm; }}
@media print {{
  body {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .no-print {{ display: none !important; }}
}}
body {{ font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 10pt; color: #111; }}
h1 {{ font-size: 15pt; margin: 0 0 6px; }}
.doc-title {{ display: flex; justify-content: space-between; align-items: flex-start;
              border-bottom: 2px solid {color}; padding-bottom: 6px; margin-bottom: 12px; }}
.doc-title .num {{ font-size: 12pt; font-weight: 700; color: {color}; }}
.party {{ margin: 0 0 6px; font-size: 10pt; line-height: 1.35; }}
.party strong {{ display: inline-block; min-width: 96px; }}
.bank {{ width: 100%; border-collapse: collapse; margin-bottom: 10px; }}
.bank td {{ border: 1px solid #999; padding: 3px 6px; font-size: 9pt; }}
table.items {{ width: 100%; border-collapse: collapse; margin: 8px 0; }}
table.items th {{ background: #eef2f7; border: 1px solid #555; padding: 3px 4px; font-size: 8pt;
                  text-align: center; font-weight: 600; }}
table.items td {{ border: 1px solid #666; padding: 3px 4px; font-size: 8.5pt; vertical-align: top; }}
table.items td.num {{ text-align: right; white-space: nowrap; }}
table.items td.c {{ text-align: center; }}
table.items tr.letters td {{ text-align: center; font-size: 8pt; color: #444; background: #f7f9fc; }}
table.items.upd-items {{ table-layout: fixed; }}
table.items.upd-items th, table.items.upd-items td {{ font-size: 6.2pt; padding: 2px 2px; line-height: 1.15; }}
table.items.upd-items td.num {{ white-space: normal; }}
.totals {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
.totals td {{ padding: 3px 6px; font-size: 9.5pt; }}
.totals td.lbl {{ text-align: right; width: 78%; }}
.totals td.val {{ text-align: right; white-space: nowrap; border-bottom: 1px solid #888; }}
.totals tr.grand td {{ font-weight: 700; font-size: 11pt; color: {color}; }}
.words {{ margin: 8px 0 0; font-size: 9.5pt; font-style: italic; }}
.signs {{ width: 100%; margin-top: 22px; font-size: 9.5pt; border-collapse: collapse; }}
.signs td {{ padding: 6px 0; vertical-align: bottom; }}
.signs td.sig {{ position: relative; }}
.signs img.stamp {{ position: absolute; left: 70px; top: -6px; width: 120px; opacity: .78; }}
.line {{ display: inline-block; border-bottom: 1px solid #333; min-width: 150px; }}
.small {{ font-size: 8.5pt; color: #555; }}
.upd-meta {{ width: 100%; border-collapse: collapse; margin-bottom: 6px; }}
.upd-meta td {{ border: 1px solid #777; padding: 3px 5px; font-size: 8.5pt; vertical-align: top; }}
.upd-meta td.code {{ width: 34px; text-align: center; color: #666; }}
.upd-num td {{ border: 1px solid #777; padding: 4px 6px; }}
.muted {{ color: #777; }}
.print-btn {{ position: fixed; top: 10px; right: 10px; padding: 9px 18px; background: {color};
              color: #fff; border: none; border-radius: 6px; cursor: pointer; font-size: 13px; z-index: 999; }}
'''


def build_estimate_document(estimate, kind='invoice', account=None, stamp_url=None):
    """Печатные формы по смете:
    invoice — счёт на оплату, act — акт об оказании услуг, upd — УПД (статус 1, гос. образец).
    account — выбранный расчётный счёт юрлица (по умолчанию берётся основной).
    """
    from datetime import date as _date

    le = estimate.legal_entity
    client = estimate.client
    color = (getattr(le, 'cp_color', '') or '#1a3e60') if le else '#1a3e60'

    entity_name = (le.short_name or le.name) if le else 'Наша компания'
    entity_full = le.name if le else 'Наша компания'
    inn = (le.inn or '') if le else ''
    kpp = (le.kpp or '') if le else ''
    address = ((le.legal_address or le.actual_address) if le else '') or ''
    phone = (le.phone or '') if le else ''
    director = (le.director or '') if le else ''

    # ── Расчётный счёт: выбранный вручную → основной → реквизиты карточки юрлица ──
    acc = account
    if acc is None and le:
        accs = list(le.bank_accounts.filter(is_active=True))
        acc = next((a for a in accs if a.is_default), accs[0] if accs else None)
    bank = (acc.bank_name if acc and acc.bank_name else (le.bank_name if le else '')) or ''
    rs = (acc.settlement_account if acc and acc.settlement_account
          else (le.settlement_account if le else '')) or ''
    bik = (acc.bik if acc and acc.bik else (le.bik if le else '')) or ''
    corr = (acc.corr_account if acc and acc.corr_account
            else (le.corr_account if le else '')) or ''

    client_name = (client.name if client else '—')
    client_inn = (getattr(client, 'inn', '') or '') if client else ''
    client_kpp = (getattr(client, 'kpp', '') or '') if client else ''
    client_address = ((getattr(client, 'legal_address', '') or getattr(client, 'address', '')) if client else '') or ''
    client_phone = (getattr(client, 'phone', '') or '') if client else ''
    client_director = (getattr(client, 'director_name', '') or '') if client else ''
    client_bank = (getattr(client, 'bank_name', '') or '') if client else ''
    client_rs = (getattr(client, 'settlement_account', '') or '') if client else ''
    client_bik = (getattr(client, 'bik', '') or '') if client else ''
    client_corr = (getattr(client, 'corr_account', '') or '') if client else ''

    vat_rate = float(getattr(le, 'vat_rate', 0) or 0) if le else 0.0
    total = float(estimate.total or 0)
    if vat_rate > 0:
        sum_no_vat = round(total / (1 + vat_rate / 100), 2)
        vat_sum = round(total - sum_no_vat, 2)
    else:
        sum_no_vat = total
        vat_sum = 0.0

    items = list(estimate.items.all())
    today = timezone.localdate().strftime('%d.%m.%Y')
    today_long = _ru_date_long(timezone.localdate())

    # ── Реквизиты документа ───────────────────────────────────────────────
    if kind == 'invoice':
        number = estimate.invoice_number or '—'
        doc_date = estimate.invoice_date or timezone.localdate()
        title = 'Счёт на оплату'
    elif kind == 'act':
        number = estimate.act_number or '—'
        doc_date = estimate.act_date or timezone.localdate()
        title = 'Акт об оказании услуг'
    else:
        number = estimate.upd_number or '—'
        doc_date = estimate.upd_date or timezone.localdate()
        title = 'Универсальный передаточный документ'
    date_str = doc_date.strftime('%d.%m.%Y')
    date_long = _ru_date_long(doc_date)
    items_count = len(items)

    # ── Таблица позиций ───────────────────────────────────────────────────
    vat_text = ('{}%'.format(int(vat_rate)) if vat_rate == int(vat_rate) else '{}%'.format(vat_rate)) if vat_rate > 0 else 'без НДС'
    rows = ''
    for idx, item in enumerate(items, 1):
        qty = float(item.quantity or 0)
        amount = float(item.total_price or 0)
        price = (amount / qty) if qty else amount
        qty_str = ('{:g}'.format(qty))
        if kind == 'upd':
            item_no_vat = round(amount / (1 + vat_rate / 100), 2) if vat_rate > 0 else amount
            item_vat = round(amount - item_no_vat, 2) if vat_rate > 0 else 0.0
            rows += f'''<tr>
                <td class="c muted">—</td>
                <td class="c">{idx}</td>
                <td>{item.name}</td>
                <td class="c">—</td>
                <td class="c">796</td>
                <td class="c">{item.unit}</td>
                <td class="num">{qty_str}</td>
                <td class="num">{_money(price, '')}</td>
                <td class="num">{_money(item_no_vat, '')}</td>
                <td class="c">без акциза</td>
                <td class="c">{vat_text}</td>
                <td class="num">{_money(item_vat, '') if vat_rate > 0 else '—'}</td>
                <td class="num">{_money(amount, '')}</td>
                <td class="c">—</td>
                <td class="c">—</td>
            </tr>'''
        elif kind == 'act':
            rows += f'''<tr>
                <td class="c">{idx}</td>
                <td>{item.name}</td>
                <td class="num">{qty_str}</td>
                <td class="c">{item.unit}</td>
                <td class="num">{_money(price, '')}</td>
                <td class="num">{_money(amount, '')}</td>
            </tr>'''
        else:
            rows += f'''<tr>
                <td class="c">{idx}</td>
                <td>{item.name}</td>
                <td class="c">{item.unit}</td>
                <td class="num">{qty_str}</td>
                <td class="num">{_money(price)}</td>
                <td class="num">{_money(amount)}</td>
            </tr>'''

    if kind == 'upd':
        table_head = '''<colgroup>
            <col style="width:6%"><col style="width:3%"><col style="width:25%">
            <col style="width:5%"><col style="width:4%"><col style="width:6%">
            <col style="width:5%"><col style="width:8%"><col style="width:8%">
            <col style="width:6%"><col style="width:5%"><col style="width:7%">
            <col style="width:8%"><col style="width:6%"><col style="width:6%">
        </colgroup><tr>
            <th rowspan="2">Код товара/<br>работ, услуг</th>
            <th rowspan="2">№<br>п/п</th>
            <th rowspan="2">Наименование товара (описание выполненных работ, оказанных услуг), имущественного права</th>
            <th>Код вида<br>товара</th>
            <th colspan="2">Единица измерения</th>
            <th rowspan="2">Коли-<br>чество<br>(объём)</th>
            <th rowspan="2">Цена (тариф)<br>за единицу</th>
            <th rowspan="2">Стоимость товаров (работ, услуг)<br>без налога — всего</th>
            <th rowspan="2">В том числе<br>сумма акциза</th>
            <th rowspan="2">Налоговая<br>ставка</th>
            <th rowspan="2">Сумма налога,<br>предъявляемая<br>покупателю</th>
            <th rowspan="2">Стоимость товаров (работ, услуг)<br>с налогом — всего</th>
            <th rowspan="2">Страна происхождения товара</th>
            <th rowspan="2">Рег. номер декларации<br>на товары</th>
        </tr>
        <tr><th>1б</th><th>код</th><th>условное обозначение</th></tr>
        <tr class="letters">
            <td>—</td><td>1</td><td>1а</td><td>1б</td><td>2</td><td>2а</td><td>3</td>
            <td>4</td><td>5</td><td>6</td><td>7</td><td>8</td><td>9</td><td>10</td><td>11</td>
        </tr>'''
    elif kind == 'act':
        table_head = ('<tr><th style="width:34px;">№</th><th>Наименование работ, услуг</th>'
                      '<th style="width:64px;">Кол-во</th><th style="width:52px;">Ед.</th>'
                      '<th style="width:100px;">Цена</th><th style="width:110px;">Сумма</th></tr>')
    else:
        table_head = ('<tr><th style="width:34px;">№</th><th>Наименование работ, услуг</th>'
                      '<th style="width:52px;">Ед.</th><th style="width:64px;">Кол-во</th>'
                      '<th style="width:100px;">Цена</th><th style="width:110px;">Сумма</th></tr>')

    # ── Итоги ─────────────────────────────────────────────────────────────
    vat_label = vat_text if vat_rate > 0 else ''
    if kind == 'upd':
        totals = f'''
    <table class="totals">
        <tr><td class="lbl">Всего к оплате (9), без налога:</td><td class="val">{_money(sum_no_vat)}</td></tr>
        <tr><td class="lbl">Сумма налога (8):</td><td class="val">{_money(vat_sum) if vat_rate > 0 else 'без НДС'}</td></tr>
        <tr class="grand"><td class="lbl">Всего к оплате с налогом:</td><td class="val">{_money(total)}</td></tr>
    </table>
    <p class="words">{amount_in_words(total)}</p>'''
    elif kind == 'invoice':
        totals = f'''
    <table class="totals">
        <tr><td class="lbl">Итого:</td><td class="val">{_money(sum_no_vat)}</td></tr>
        <tr><td class="lbl">В том числе НДС {vat_label}:</td>
            <td class="val">{_money(vat_sum) if vat_rate > 0 else 'не облагается'}</td></tr>
        <tr class="grand"><td class="lbl">Всего к оплате:</td><td class="val">{_money(total)}</td></tr>
    </table>
    <p class="words">Всего наименований {items_count}, на сумму {_money(total)}<br>{amount_in_words(total)}</p>'''
    else:
        totals = f'''
    <table class="totals">
        <tr><td class="lbl">Итого:</td><td class="val">{_money(sum_no_vat)}</td></tr>
        <tr><td class="lbl">Сумма НДС {vat_label}:</td>
            <td class="val">{_money(vat_sum) if vat_rate > 0 else 'без НДС'}</td></tr>
        <tr class="grand"><td class="lbl">Всего оказано услуг {items_count}, на сумму:</td>
            <td class="val">{_money(total)}</td></tr>
    </table>
    <p class="words">{amount_in_words(total)}</p>'''

    # ── Блок банковских реквизитов (только счёт) ──────────────────────────
    bank_block = ''
    if kind == 'invoice':
        bank_block = f'''
    <table class="bank">
        <tr><td colspan="2">{bank}</td></tr>
        <tr><td style="width:65%;">БИК {bik}</td><td>Корр. счёт № {corr}</td></tr>
        <tr><td>Получатель: {entity_full}, ИНН {inn}, КПП {kpp}</td><td>Расчётный счёт № {rs}</td></tr>
    </table>'''

    # ── Вводная часть ─────────────────────────────────────────────────────
    client_inn_part = ', ИНН {}'.format(client_inn) if client_inn else ''
    client_kpp_part = ', КПП {}'.format(client_kpp) if client_kpp else ''
    client_addr_part = ', {}'.format(client_address) if client_address else ''
    client_phone_part = ', тел.: {}'.format(client_phone) if client_phone else ''
    client_requisites = ''
    if client_rs or client_bank:
        client_requisites = ', р/с {rs}, в банке {bank}, БИК {bik}, к/с {corr}'.format(
            rs=client_rs or '—', bank=client_bank or '—', bik=client_bik or '—', corr=client_corr or '—')
    estimate_date_str = estimate.created_at.strftime('%d.%m.%Y')
    invoice_ref = ''
    if estimate.invoice_number:
        invoice_ref = '№ {} от {}'.format(
            estimate.invoice_number,
            estimate.invoice_date.strftime('%d.%m.%Y') if estimate.invoice_date else '')
    basis_text = 'смета №{} от {}'.format(estimate.number, estimate_date_str)
    if invoice_ref:
        basis_text += ', счёт {}'.format(invoice_ref)

    if kind == 'invoice':
        prepay_date = (timezone.localdate() + timedelta(days=5)).strftime('%d.%m.%Y')
        intro = f'''<p class="party"><strong>Поставщик:</strong> {entity_full}, ИНН {inn}, КПП {kpp}, {address}{', тел.: ' + phone if phone else ''}</p>
    <p class="party"><strong>Покупатель:</strong> {client_name}{client_inn_part}{client_kpp_part}{client_addr_part}</p>
    <p class="small">Основание: {basis_text}. Оплатить не позднее <strong>{prepay_date}</strong>.</p>'''
    elif kind == 'act':
        intro = f'''<p class="party"><strong>Исполнитель:</strong><br>{entity_full}, ИНН {inn}, КПП {kpp}, {address}{', тел.: ' + phone if phone else ''}, р/с {rs}, в банке {bank}, БИК {bik}, к/с {corr}</p>
    <p class="party"><strong>Заказчик:</strong><br>{client_name}{client_inn_part}{client_kpp_part}{client_addr_part}{client_phone_part}{client_requisites}</p>
    <p class="party"><strong>Основание:</strong> {basis_text}</p>'''
    else:
        intro = f'''
    <table class="upd-meta">
        <tr><td class="code">(1)</td>
            <td colspan="3"><strong style="font-size:11pt;">Счёт-фактура № {number} от {date_long}</strong>
            <div class="small">Приложение № 1 к постановлению Правительства РФ от 26.12.2011 № 1137</div></td></tr>
        <tr><td class="code">(1а)</td><td colspan="3">Исправление № — от —</td></tr>
        <tr><td class="code">(2)</td><td style="width:45%;"><span class="small">Продавец:</span><br>{entity_full}</td>
            <td class="code">(6)</td><td><span class="small">Покупатель:</span><br>{client_name}</td></tr>
        <tr><td class="code">(2а)</td><td><span class="small">Адрес:</span><br>{address or '—'}</td>
            <td class="code">(6а)</td><td><span class="small">Адрес:</span><br>{client_address or '—'}</td></tr>
        <tr><td class="code">(2б)</td><td>ИНН/КПП продавца: {inn}/{kpp}</td>
            <td class="code">(6б)</td><td>ИНН/КПП покупателя: {client_inn or '—'}/{client_kpp or '—'}</td></tr>
        <tr><td class="code">(—)</td><td>Статус: <strong>1</strong> — счёт-фактура и передаточный документ (акт)</td>
            <td class="code">(7)</td><td>Валюта: наименование, код — Российский рубль, 643</td></tr>
        <tr><td class="code">(3)</td><td>Грузоотправитель и его адрес: —</td>
            <td class="code">(4)</td><td>Грузополучатель и его адрес: —</td></tr>
        <tr><td class="code">(5)</td><td>К платёжно-расчётному документу {invoice_ref or '№ — от —'}</td>
            <td class="code">(5а)</td><td>Документ об отгрузке: УПД № {number} от {date_str}</td></tr>
        <tr><td class="code">(8)</td><td colspan="3">Идентификатор государственного контракта, договора (соглашения) (при наличии): —</td></tr>
    </table>
    <p class="small">Основание передачи (сдачи) / получения (приёмки): {basis_text}</p>'''

    # ── Подписи ───────────────────────────────────────────────────────────
    accountant = (getattr(le, 'accountant', '') or '') if le else ''
    stamp_img = ''
    if stamp_url:
        stamp_img = '<img class="stamp" src="{}" alt="Печать организации" />'.format(stamp_url)
    if kind == 'invoice':
        signs = f'''<table class="signs"><tr>
        <td style="width:50%;" class="sig">{stamp_img}Руководитель <span class="line">&nbsp;</span> {director}</td>
        <td>Главный бухгалтер <span class="line">&nbsp;</span> {accountant}</td></tr></table>'''
    elif kind == 'act':
        signs = f'''<p class="small" style="margin-top:14px;">Вышеперечисленные услуги выполнены полностью и в срок.
    Заказчик претензий по объёму, качеству и срокам оказания услуг не имеет.</p>
    <table class="signs">
        <tr><td style="width:50%;"><strong>ИСПОЛНИТЕЛЬ</strong></td><td><strong>ЗАКАЗЧИК</strong></td></tr>
        <tr><td>Генеральный директор {entity_full}</td><td>{client_name}</td></tr>
        <tr><td class="sig">{stamp_img}<span class="line">&nbsp;</span> {director}</td><td><span class="line">&nbsp;</span> {client_director}</td></tr>
    </table>'''
    else:
        signs = f'''<table class="signs">
        <tr>
            <td style="width:50%;" class="sig">{stamp_img}Руководитель организации<br>или иное уполномоченное лицо
                <span class="line">&nbsp;</span> {director}</td>
            <td>Главный бухгалтер<br>или иное уполномоченное лицо
                <span class="line">&nbsp;</span> {accountant}</td>
        </tr>
    </table>
    <table class="upd-meta" style="margin-top:14px;">
        <tr><td class="code">[8]</td><td>Основание передачи (сдачи) / получения (приёмки): {basis_text}</td></tr>
        <tr><td class="code">[9]</td><td>Данные о транспортировке и грузе: —</td></tr>
        <tr><td class="code">[10]</td><td>Товар (груз) передал / услуги, результаты работ, права сдал:
            <strong>Генеральный директор</strong> <span class="line">&nbsp;</span> {director}</td></tr>
        <tr><td class="code">[15]</td><td>Товар (груз) получил / услуги, результаты работ, права принял:
            <span class="line">&nbsp;</span> {client_director or ''}</td></tr>
        <tr><td class="code">[11]</td><td>Дата отгрузки, передачи (сдачи): {date_long}</td></tr>
        <tr><td class="code">[16]</td><td>Дата получения (приёмки): «&nbsp;&nbsp;&nbsp;» ______________ 20___ года</td></tr>
        <tr><td class="code">[13]</td><td>Ответственный за правильность оформления факта хозяйственной жизни:
            <strong>Генеральный директор</strong> <span class="line">&nbsp;</span> {director}</td></tr>
        <tr><td class="code">[14]</td><td>Наименование экономического субъекта — составителя документа:
            {entity_full}, ИНН/КПП {inn}/{kpp} <span class="muted">М.П.</span></td></tr>
    </table>'''

    stamp_html = ''

    if kind == 'upd':
        head_block = f'''<h1 style="text-align:center; margin-bottom:2px;">Универсальный передаточный документ</h1>'''
    elif kind == 'act':
        head_block = f'''<h1>Акт № {number} от {date_long}</h1>'''
    else:
        head_block = f'''<div class="doc-title"><div><h1>{title}</h1>
            <div class="small">{entity_name} · смета №{estimate.number}</div></div>
            <div class="num">№ {number}<br><span style="font-size:10pt;color:#555;">от {date_str}</span></div></div>'''

    return f'''<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"><title>{title} №{number}</title>
<style>{_doc_styles(color)}</style></head>
<body>
<button class="print-btn no-print" onclick="window.print()">🖨️ Печать / Сохранить PDF</button>
{head_block}
{bank_block}
{intro}
<table class="{'items upd-items' if kind == 'upd' else 'items'}">{table_head}{rows}</table>
{totals}
{signs}
</body></html>'''


class CommercialEstimateViewSet(viewsets.ModelViewSet):
    """Сметы и коммерческие предложения"""
    queryset = CommercialEstimate.objects.all()
    serializer_class = CommercialEstimateSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'client', 'legal_entity', 'order', 'created_by', 'management_company']
    search_fields = ['number', 'name', 'client__name', 'created_by__first_name', 'created_by__last_name', 'created_by__username']
    ordering_fields = ['created_at', 'total', 'status', 'number']

    def perform_create(self, serializer):
        obj = serializer.save(created_by=self.request.user)
        self._sync_tax_from_legal_entity(obj, serializer.validated_data)
        obj.recalculate()

    def perform_update(self, serializer):
        obj = serializer.save()
        # При смене «нашего юрлица» подтягиваем его систему налогообложения:
        # у ООО на ОСНО НДС 20%, у ИП на УСН — без НДС и т.д.
        self._sync_tax_from_legal_entity(obj, serializer.validated_data)
        obj.recalculate()

    @staticmethod
    def _sync_tax_from_legal_entity(obj, validated_data):
        """Копирует tax_system/vat_rate юрлица в смету, если их не передали явно"""
        if 'legal_entity' not in validated_data or not obj.legal_entity:
            return
        entity = obj.legal_entity
        fields = []

        if entity.tax_system and 'tax_type' not in validated_data and obj.tax_type != entity.tax_system:
            obj.tax_type = entity.tax_system
            fields.append('tax_type')

        vat_rate = entity.vat_rate or 0
        if 'tax_rate' not in validated_data and float(vat_rate) > 0 and obj.tax_rate != entity.vat_rate:
            obj.tax_rate = entity.vat_rate
            fields.append('tax_rate')

        if fields:
            obj.save(update_fields=fields)

    @action(detail=True, methods=['post'])
    def add_item(self, request, pk=None):
        """Добавить позицию в смету"""
        estimate = self.get_object()
        data = request.data.copy()
        data['estimate'] = estimate.id

        # Если материал со склада
        if data.get('item_type') == 'material' and data.get('inventory_item_id'):
            try:
                inv = InventoryItem.objects.get(id=data['inventory_item_id'])
                data['name'] = inv.name
                data['unit'] = inv.unit
                data['cost_price'] = inv.cost_price or 0
                data['sale_price'] = inv.sale_price or 0
            except InventoryItem.DoesNotExist:
                pass

        # Если услуга из справочника
        if data.get('item_type') == 'service' and data.get('service_id'):
            try:
                svc = EstimateService.objects.get(id=data['service_id'])
                data['name'] = svc.name
                data['unit'] = svc.unit
                data['cost_price'] = svc.cost_price
                data['sale_price'] = svc.sale_price
                data['installer_salary'] = svc.installer_salary
            except EstimateService.DoesNotExist:
                pass

        serializer = EstimateItemSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        estimate.recalculate()
        return Response(CommercialEstimateSerializer(estimate).data, status=201)

    @action(detail=True, methods=['post'])
    def remove_item(self, request, pk=None):
        """Удалить позицию из сметы"""
        estimate = self.get_object()
        item_id = request.data.get('item_id')
        if not item_id:
            return Response({'error': 'item_id обязателен'}, status=400)
        try:
            item = estimate.items.get(id=item_id)
            item.delete()
            estimate.recalculate()
            return Response(CommercialEstimateSerializer(estimate).data)
        except EstimateItem.DoesNotExist:
            return Response({'error': 'Позиция не найдена'}, status=404)

    @action(detail=True, methods=['post'])
    def update_item(self, request, pk=None):
        """Обновить позицию сметы"""
        from decimal import Decimal, InvalidOperation
        estimate = self.get_object()
        data = request.data.copy()
        item_id = data.pop('item_id', None)
        if not item_id:
            return Response({'error': 'item_id обязателен'}, status=400)
        try:
            item = estimate.items.get(id=item_id)
            # Конвертируем числовые поля из float/str в Decimal
            decimal_fields = {'quantity', 'cost_price', 'sale_price', 'discount', 'total_price', 'installer_salary'}
            for key, value in data.items():
                if key in decimal_fields and value is not None:
                    try:
                        value = Decimal(str(value))
                    except (InvalidOperation, ValueError, TypeError):
                        value = Decimal('0')
                setattr(item, key, value)
            item.save()
            estimate.recalculate()
            return Response(CommercialEstimateSerializer(estimate).data)
        except EstimateItem.DoesNotExist:
            return Response({'error': 'Позиция не найдена'}, status=404)

    @action(detail=True, methods=['post'])
    def recalc(self, request, pk=None):
        """Принудительный пересчёт сметы"""
        estimate = self.get_object()
        estimate.recalculate()
        return Response(CommercialEstimateSerializer(estimate).data)

    # ══════════════════ Жизненный цикл сметы ══════════════════
    @staticmethod
    def _user_can(user, permission):
        from .permissions import effective_permissions
        try:
            return permission in effective_permissions(user)
        except Exception:
            return False

    @staticmethod
    def _next_doc_number(prefix, field):
        """Следующий номер документа вида СЧ-251102-001 (по дню)"""
        today = timezone.localdate()
        base = f'{prefix}-{today.strftime("%y%m%d")}-'
        max_seq = 0
        for value in CommercialEstimate.objects.filter(**{f'{field}__startswith': base}).values_list(field, flat=True):
            try:
                max_seq = max(max_seq, int(str(value).split('-')[-1]))
            except (ValueError, IndexError):
                continue
        return f'{base}{max_seq + 1:03d}'

    def _bad_status(self, estimate, allowed, action_title):
        return Response(
            {'error': f'«{action_title}» недоступно в статусе «{estimate.get_status_display()}»'},
            status=400,
        )

    @action(detail=True, methods=['post'])
    def submit(self, request, pk=None):
        """Отправить смету: юрлицу дороже 50 000 ₽ — на согласование ГД, иначе сразу клиенту"""
        estimate = self.get_object()
        if estimate.status not in ('draft', 'rejected', 'approved_internal'):
            return self._bad_status(estimate, ('draft', 'rejected'), 'Отправка сметы')
        if not estimate.items.exists():
            return Response({'error': 'В смете нет ни одной позиции'}, status=400)
        if not estimate.client:
            return Response({'error': 'Не выбран клиент'}, status=400)

        estimate.recalculate()
        needs = estimate.needs_director_approval()
        estimate.requires_director_approval = needs
        if needs:
            estimate.status = 'on_approval'
            estimate.director_approved_by = None
            estimate.director_approved_at = None
            estimate.log_event(
                'submitted', request.user,
                f'Смета на {estimate.total} ₽ отправлена на согласование генеральному директору '
                f'(лимит {CommercialEstimate.DIRECTOR_APPROVAL_LIMIT} ₽, клиент — юрлицо)',
            )
        else:
            estimate.status = 'sent'
            estimate.sent_to_client_at = timezone.now()
            reason = 'клиент — физлицо' if not estimate.is_legal_client else \
                f'сумма не превышает {CommercialEstimate.DIRECTOR_APPROVAL_LIMIT} ₽'
            estimate.log_event('sent', request.user, f'Смета отправлена клиенту ({reason})')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def director_approve(self, request, pk=None):
        """Генеральный директор согласует смету"""
        if not self._user_can(request.user, 'estimates_approve'):
            return Response({'error': 'Согласовывать сметы может только генеральный директор'}, status=403)
        estimate = self.get_object()
        if estimate.status != 'on_approval':
            return self._bad_status(estimate, ('on_approval',), 'Согласование')
        comment = (request.data.get('comment') or '').strip()
        estimate.status = 'sent'
        estimate.director_approved_by = request.user
        estimate.director_approved_at = timezone.now()
        estimate.director_comment = comment
        estimate.sent_to_client_at = timezone.now()
        estimate.log_event('director_approved', request.user,
                           comment or 'Смета согласована генеральным директором, отправлена клиенту')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def director_reject(self, request, pk=None):
        """Генеральный директор отклоняет смету"""
        if not self._user_can(request.user, 'estimates_approve'):
            return Response({'error': 'Отклонять сметы может только генеральный директор'}, status=403)
        estimate = self.get_object()
        if estimate.status != 'on_approval':
            return self._bad_status(estimate, ('on_approval',), 'Отклонение')
        comment = (request.data.get('comment') or '').strip()
        estimate.status = 'rejected'
        estimate.director_approved_by = request.user
        estimate.director_approved_at = timezone.now()
        estimate.director_comment = comment
        estimate.log_event('director_rejected', request.user, comment or 'Смета отклонена генеральным директором')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def send_to_client(self, request, pk=None):
        """Повторно отправить согласованную смету клиенту"""
        estimate = self.get_object()
        if estimate.status not in ('approved_internal', 'draft'):
            return self._bad_status(estimate, ('approved_internal', 'draft'), 'Отправка клиенту')
        estimate.status = 'sent'
        estimate.sent_to_client_at = timezone.now()
        estimate.log_event('sent', request.user, 'Смета отправлена клиенту')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def client_approve(self, request, pk=None):
        """Клиент согласовал смету"""
        estimate = self.get_object()
        if estimate.status != 'sent':
            return self._bad_status(estimate, ('sent',), 'Согласование клиентом')
        estimate.status = 'approved'
        estimate.client_approved_at = timezone.now()
        estimate.client_approved_name = (request.data.get('approved_by') or '').strip() or \
            (estimate.client.name if estimate.client else '')
        estimate.log_event('client_approved', request.user,
                           f'Клиент согласовал смету ({estimate.client_approved_name})'.strip())
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def client_reject(self, request, pk=None):
        """Клиент отклонил смету"""
        estimate = self.get_object()
        if estimate.status != 'sent':
            return self._bad_status(estimate, ('sent',), 'Отклонение клиентом')
        comment = (request.data.get('comment') or '').strip()
        estimate.status = 'rejected'
        estimate.log_event('client_rejected', request.user, comment or 'Клиент отклонил смету')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def create_invoice(self, request, pk=None):
        """Выставить счёт на оплату по согласованной смете"""
        if not self._user_can(request.user, 'estimates_invoice'):
            return Response({'error': 'Выставлять счета может бухгалтер или руководитель'}, status=403)
        estimate = self.get_object()
        if estimate.status not in ('approved', 'invoiced'):
            return self._bad_status(estimate, ('approved', 'invoiced'), 'Выставление счёта')
        if not estimate.legal_entity:
            return Response({'error': 'У сметы не заполнено наше юрлицо — реквизиты для счёта отсутствуют'}, status=400)

        estimate.invoice_number = self._next_doc_number('СЧ', 'invoice_number')
        estimate.invoice_date = timezone.localdate()
        estimate.invoice_created_at = timezone.now()
        estimate.invoice_amount = estimate.total
        estimate.status = 'invoiced'
        estimate.log_event('invoiced', request.user,
                           f'Выставлен счёт №{estimate.invoice_number} на {_money(estimate.total)}')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def confirm_payment(self, request, pk=None):
        """Бухгалтер подтверждает поступление оплаты по счёту"""
        if not self._user_can(request.user, 'estimates_payment'):
            return Response({'error': 'Подтверждать оплату может бухгалтер или кассир'}, status=403)
        estimate = self.get_object()
        if estimate.status != 'invoiced':
            return self._bad_status(estimate, ('invoiced',), 'Подтверждение оплаты')
        amount = request.data.get('amount') or estimate.invoice_amount or estimate.total
        comment = (request.data.get('comment') or '').strip()
        estimate.status = 'paid'
        estimate.payment_confirmed_by = request.user
        estimate.payment_confirmed_at = timezone.now()
        estimate.paid_amount = amount
        estimate.payment_comment = comment[:300]
        estimate.log_event('paid', request.user, f'Оплата {_money(amount)} подтверждена. {comment}'.strip())
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def start_work(self, request, pk=None):
        """Запустить смету в работу после оплаты"""
        if not self._user_can(request.user, 'estimates_work'):
            return Response({'error': 'Запускать смету в работу может руководитель или диспетчер'}, status=403)
        estimate = self.get_object()
        if estimate.status != 'paid':
            return self._bad_status(estimate, ('paid',), 'Запуск в работу')
        estimate.status = 'in_work'
        estimate.work_started_at = timezone.now()
        estimate.log_event('in_work', request.user, 'Оплата получена — смета запущена в работу')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        """Завершить работы: сформировать акт выполненных работ и УПД"""
        estimate = self.get_object()
        if estimate.status != 'in_work':
            return self._bad_status(estimate, ('in_work',), 'Завершение работ')
        estimate.status = 'completed'
        estimate.completed_at = timezone.now()
        if not estimate.act_number:
            estimate.act_number = self._next_doc_number('АКТ', 'act_number')
        estimate.act_date = timezone.localdate()
        if not estimate.upd_number:
            estimate.upd_number = self._next_doc_number('УПД', 'upd_number')
        estimate.upd_date = timezone.localdate()
        estimate.log_event('completed', request.user,
                           f'Работы завершены. Акт №{estimate.act_number}, УПД №{estimate.upd_number}')
        estimate.save()
        return Response(CommercialEstimateSerializer(estimate).data)

    @action(detail=True, methods=['get'])
    def document(self, request, pk=None):
        """Печатная форма: ?kind=invoice|act|upd&account=<id счёта юрлица>"""
        estimate = self.get_object()
        kind = (request.query_params.get('kind') or 'invoice').lower()
        if kind not in ('invoice', 'act', 'upd'):
            return Response({'error': 'kind должен быть invoice, act или upd'}, status=400)
        if kind == 'invoice' and not estimate.legal_entity:
            return Response({'error': 'У сметы не заполнено наше юрлицо'}, status=400)

        account = None
        account_id = request.query_params.get('account')
        if account_id:
            if estimate.legal_entity:
                account = LegalEntityBankAccount.objects.filter(
                    id=account_id, legal_entity=estimate.legal_entity).first()
            if account is None:
                return Response({'error': 'Расчётный счёт не найден у этого юрлица'}, status=400)

        stamp_url = None
        if str(request.query_params.get('stamp', '')).lower() in ('1', 'true', 'yes', 'on'):
            le = estimate.legal_entity
            if le and le.stamp_file:
                stamp_url = request.build_absolute_uri(le.stamp_file.url)

        return HttpResponse(build_estimate_document(estimate, kind, account, stamp_url),
                            content_type='text/html; charset=utf-8')


    @action(detail=True, methods=['get'])
    def pdf(self, request, pk=None):
        """Генерация PDF/печатной формы коммерческого предложения"""
        estimate = self.get_object()
        settings_qs = SystemSettings.objects.first()
        settings_data = {}
        if settings_qs:
            from .serializers import SystemSettingsPublicSerializer
            settings_data = SystemSettingsPublicSerializer(settings_qs).data

        le = estimate.legal_entity
        le_data = None
        if le:
            le_data = {
                'name': le.name, 'short_name': le.short_name or le.name,
                'inn': le.inn, 'kpp': le.kpp, 'ogrn': le.ogrn,
                'legal_address': le.legal_address,
                'phone': le.phone, 'email': le.email,
                'bank_name': le.bank_name, 'bik': le.bik,
                'corr_account': le.corr_account,
                'settlement_account': le.settlement_account,
                'director': le.director,
            }

        client = estimate.client
        client_data = None
        if client:
            client_data = {
                'name': client.name, 'phone': client.phone, 'email': client.email,
                'inn': getattr(client, 'inn', ''),
                'legal_address': getattr(client, 'legal_address', ''),
                'director_name': getattr(client, 'director_name', ''),
            }

        items = estimate.items.all()
        from datetime import date, timedelta
        validity_date = (date.today() + timedelta(days=settings_data.get('cp_validity_days', 7))).strftime('%d.%m.%Y')

        # Шаблон КП: приоритет — настройки юрлица, затем системные
        def _le_or_sys(le_field, sys_key, default=''):
            """Взять значение из юрлица, иначе из системных настроек, иначе default"""
            if le and hasattr(le, le_field):
                val = getattr(le, le_field)
                # Для булевых полей: None — fallback, иначе берём значение юрлица
                if val is not None and val != '':
                    return val
            return settings_data.get(sys_key, default)

        color = _le_or_sys('cp_color', 'cp_color', '#1a3e60')
        show_logo = _le_or_sys('cp_show_logo', 'cp_show_logo', True)
        show_signature = _le_or_sys('cp_show_signature', 'cp_show_signature', True)
        header_text = _le_or_sys('cp_header_text', 'cp_header_text', 'Коммерческое предложение')
        footer_text = _le_or_sys('cp_footer_text', 'cp_footer_text', 'С уважением, команда Видео Сервис')
        sig_name = _le_or_sys('cp_signature_name', 'cp_signature_name', '')
        sig_title = _le_or_sys('cp_signature_title', 'cp_signature_title', '')

        # Логотип: сначала из юрлица, потом из системных
        logo_tag = ''
        if show_logo:
            logo_url = None
            # Лого юрлица
            if le and le.cp_logo_file:
                logo_url = request.build_absolute_uri(le.cp_logo_file.url)
            # Системный лого
            elif settings_qs and settings_qs.cp_logo_file:
                logo_url = request.build_absolute_uri(settings_qs.cp_logo_file.url)
            elif settings_data.get('cp_logo_url'):
                logo_url = settings_data['cp_logo_url']
            if logo_url:
                logo_tag = f'<img src="{logo_url}" style="max-height:60px;" />'

        # Подпись: из юрлица или из системных
        signature_html = ''
        sig_url = None
        if le and le.cp_signature_file:
            sig_url = request.build_absolute_uri(le.cp_signature_file.url)
        elif settings_qs and settings_qs.cp_signature_file:
            sig_url = request.build_absolute_uri(settings_qs.cp_signature_file.url)
        if sig_url:
            signature_html = f'<img src="{sig_url}" style="max-height:50px; margin-top:8px;" />'

        # Автор сметы (тот, кто создал)
        author_name = ''
        author_phone = ''
        if estimate.created_by:
            author_name = estimate.created_by.get_full_name() or estimate.created_by.username
            try:
                author_phone = estimate.created_by.profile.phone or ''
            except Exception:
                pass

        # Блок подписи (с учётом show_signature)
        phone_line = f'<p style="margin:0; color:#1677ff;">📞 {author_phone}</p>' if author_phone else ''
        if show_signature:
            signature_block = f'''<div class="signature-block">
        {signature_html}
        <p style="margin:8px 0 2px;">_________________</p>
        <p style="margin:0; font-weight:600;">{author_name or sig_name}</p>
        <p style="margin:0; color:#888;">{sig_title}</p>
        {phone_line}
    </div>'''
        else:
            signature_block = ''

        # Реквизиты автора для подписи

        items_html = ''
        # Печать с фотографиями товаров (только для коммерческого предложения)
        show_photos = str(request.query_params.get('photos', '')).lower() in ('1', 'true', 'yes', 'on')

        def _resolve_inv(item):
            """Найти складскую позицию для строки сметы.

            Если ссылка не проставлена (позиция добавлена вручную или импортом),
            ищем однозначное совпадение по названию и запоминаем связь.
            """
            if item.inventory_item_id:
                return item.inventory_item
            name = (item.name or '').strip()
            if not name:
                return None
            matches = InventoryItem.objects.filter(name__iexact=name)
            if matches.count() == 1:
                inv = matches.first()
                try:
                    item.inventory_item = inv
                    item.save(update_fields=['inventory_item'])
                except Exception:
                    pass
                return inv
            return None

        def _item_photo_url(item):
            """Фото позиции: загруженный файл склада или ссылка на фото."""
            inv = _resolve_inv(item)
            if not inv:
                return ''
            try:
                if inv.photo:
                    return request.build_absolute_uri(inv.photo.url)
            except Exception:
                pass
            return inv.photo_url or ''

        for idx, item in enumerate(items, 1):
            photo_td = ''
            if show_photos:
                photo_url = _item_photo_url(item)
                if photo_url:
                    photo_td = (f'<td style="text-align:center;">'
                                f'<img src="{photo_url}" class="item-photo" '
                                f'style="max-width:90px; max-height:90px; object-fit:contain;" />'
                                f'</td>')
                else:
                    photo_td = '<td style="text-align:center; color:#ccc;">—</td>'
            items_html += f'''
            <tr>
                <td style="text-align:center;">{idx}</td>
                {photo_td}
                <td>{item.name}</td>
                <td style="text-align:center;">{item.unit}</td>
                <td style="text-align:center;">{item.quantity:.1f}</td>
                <td style="text-align:right;">{item.total_price / item.quantity if item.quantity else item.total_price:,.2f} ₽</td>
                <td style="text-align:right;">{item.total_price:,.2f} ₽</td>
            </tr>'''

        photo_col_header = '<th style="width:100px;">Фото</th>' if show_photos else ''

        # Налоги: система налогообложения и ставка
        TAX_LABELS = {
            'usn': 'УСН (доходы)',
            'usn_dr': 'УСН (доходы — расходы)',
            'osno': 'ОСНО (с НДС)',
            'patent': 'Патент',
            'none': 'Без налога',
        }
        tax_label = TAX_LABELS.get(estimate.tax_type, estimate.tax_type or '')
        entity_vat = float(estimate.legal_entity.vat_rate or 0) if estimate.legal_entity else 0
        total_vat = float(estimate.total_vat or 0)

        if entity_vat > 0 or estimate.tax_type == 'osno':
            vat_row = (f'<tr><td>в т.ч. НДС {entity_vat:g}%:</td>'
                       f'<td style="text-align:right;">{total_vat:,.2f} ₽</td></tr>')
        else:
            vat_row = '<tr><td>НДС:</td><td style="text-align:right;">не облагается</td></tr>'

        html = f'''<!DOCTYPE html>
<html lang="ru">
<head><meta charset="utf-8"><title>КП №{estimate.number}</title>
<style>
@page {{ size: A4; margin: 15mm; }}
@page :first {{ margin-top: 25mm; }}
@media print {{
  body {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .no-print {{ display: none !important; }}
}}
body {{ font-family: 'DejaVu Sans', Arial, sans-serif; font-size: 11pt; color: #333; }}
.header {{ background: {color}; color: #fff; padding: 15px 20px; border-radius: 6px; margin-bottom: 20px; }}
.header h1 {{ margin: 0; font-size: 18pt; }}
.header .sub {{ font-size: 10pt; opacity: .85; margin-top: 5px; }}
.company-info {{ margin-bottom: 20px; }}
.company-info table {{ width: 100%; border-collapse: collapse; }}
.company-info td {{ vertical-align: top; padding: 8px; font-size: 10pt; }}
.company-info .label {{ color: #888; font-size: 9pt; }}
.client-info {{ margin-bottom: 20px; border: 1px solid #ddd; padding: 12px; border-radius: 6px; }}
.client-info h3 {{ margin: 0 0 10px; color: {color}; }}
.items-table {{ width: 100%; border-collapse: collapse; margin: 15px 0; }}
.items-table th {{ background: {color}; color: #fff; padding: 8px; font-size: 10pt; }}
.items-table td {{ padding: 6px 8px; border-bottom: 1px solid #eee; font-size: 10pt; }}
.items-table tr:nth-child(even) {{ background: #f9f9f9; }}
.items-table tr {{ page-break-inside: avoid; }}
.item-photo {{ max-width: 90px; max-height: 90px; object-fit: contain; }}
.totals {{ float: right; width: 300px; margin-top: 15px; }}
.totals table {{ width: 100%; border-collapse: collapse; }}
.totals td {{ padding: 4px 8px; font-size: 10pt; }}
.totals .total {{ font-weight: bold; font-size: 14pt; color: {color}; border-top: 2px solid {color}; }}
.footer {{ margin-top: 40px; font-size: 10pt; color: #666; }}
.validity {{ margin-top: 15px; font-size: 10pt; color: #888; }}
.print-btn {{ position: fixed; top: 10px; right: 10px; padding: 10px 20px; background: {color}; color: #fff; border: none; border-radius: 6px; cursor: pointer; font-size: 14px; z-index: 999; }}
.print-btn:hover {{ opacity: .9; }}
</style></head>
<body>
<button class="print-btn no-print" onclick="window.print()">🖨️ Печать / Сохранить PDF</button>

<div class="header">
    {logo_tag}
    <h1>{header_text} №{estimate.number}</h1>
    <div class="sub">от {estimate.created_at.strftime('%d.%m.%Y')}</div>
</div>

<div class="company-info">
    <table>
        <tr>
            <td width="50%">
                <div class="label">Исполнитель:</div>
                <strong>{le_data['short_name'] or le_data['name'] if le_data else 'Наша компания'}</strong><br>
                {'ИНН ' + le_data['inn'] + '<br>' if le_data and le_data.get('inn') else ''}
                {'КПП ' + le_data['kpp'] + '<br>' if le_data and le_data.get('kpp') else ''}
                {le_data['legal_address'] + '<br>' if le_data and le_data.get('legal_address') else ''}
                {'📞 ' + le_data['phone'] + '<br>' if le_data and le_data.get('phone') else ''}
            </td>
            <td width="50%">
                <div class="label">Заказчик:</div>
                <strong>{client_data['name'] if client_data else '—'}</strong><br>
                {'ИНН ' + client_data['inn'] + '<br>' if client_data and client_data.get('inn') else ''}
                {'📞 ' + client_data['phone'] + '<br>' if client_data and client_data.get('phone') else ''}
            </td>
        </tr>
    </table>
</div>

<table class="items-table">
    <tr><th>№</th>{photo_col_header}<th>Наименование</th><th>Ед.</th><th>Кол-во</th><th>Цена</th><th>Сумма</th></tr>
    {items_html}
</table>

<div class="totals">
    <table>
        <tr><td>Материалы:</td><td style="text-align:right;">{estimate.total_materials:,.2f} ₽</td></tr>
        <tr><td>Услуги:</td><td style="text-align:right;">{estimate.total_services:,.2f} ₽</td></tr>
        <tr><td>Подытог:</td><td style="text-align:right;">{estimate.subtotal:,.2f} ₽</td></tr>
        {f'<tr><td>Скидка:</td><td style="text-align:right;">-{estimate.discount}%</td></tr>' if estimate.discount and estimate.discount > 0 else ''}
        {f'<tr><td>Доставка:</td><td style="text-align:right;">{estimate.delivery_cost:,.2f} ₽</td></tr>' if estimate.delivery_cost and estimate.delivery_cost > 0 else ''}
        {vat_row}
        <tr class="total"><td>ИТОГО:</td><td style="text-align:right;">{estimate.total:,.2f} ₽</td></tr>
    </table>
</div>

<div style="clear:both;"></div>

<div class="validity">
    💡 Предложение действительно до: <strong>{validity_date}</strong>
</div>

<div class="footer">
    <p>{footer_text}</p>
    {signature_block}
</div>
</body></html>'''

        from django.http import HttpResponse
        return HttpResponse(html, content_type='text/html; charset=utf-8')


class EstimateItemViewSet(viewsets.ModelViewSet):
    """Позиции сметы (для прямого редактирования)"""
    queryset = EstimateItem.objects.all()
    serializer_class = EstimateItemSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['estimate', 'item_type']


# ══════════════════════════════════════════════════════════════════
# Места хранения (StorageLocation)
# ══════════════════════════════════════════════════════════════════

class StorageLocationViewSet(viewsets.ModelViewSet):
    """Физические места хранения товаров на складе (ячейки, стеллажи, полки)"""
    queryset = StorageLocation.objects.all()
    serializer_class = StorageLocationSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['zone', 'is_active']
    search_fields = ['code', 'barcode', 'zone', 'rack', 'shelf', 'notes']

    def get_serializer_class(self):
        if self.action == 'retrieve' or self.action == 'by_barcode':
            return StorageLocationDetailSerializer
        return StorageLocationSerializer

    @action(detail=False, methods=['get'])
    def by_barcode(self, request):
        """Поиск места хранения по штрихкоду (для сканера)"""
        barcode = request.query_params.get('code', '').strip()
        if not barcode:
            return Response({'error': 'Передайте ?code=ШТРИХКОД'}, status=400)
        try:
            loc = StorageLocation.objects.get(barcode=barcode)
            return Response(StorageLocationDetailSerializer(loc).data)
        except StorageLocation.DoesNotExist:
            return Response({'error': 'Место с таким штрихкодом не найдено', 'barcode': barcode}, status=404)

    @action(detail=True, methods=['post'])
    def move_items(self, request, pk=None):
        """Переместить товары из этого места в другое (тело: {target_location_id: N, item_ids: [...]})"""
        source = self.get_object()
        target_id = request.data.get('target_location_id')
        item_ids = request.data.get('item_ids', [])

        if not target_id:
            return Response({'error': 'Укажите target_location_id'}, status=400)
        try:
            target = StorageLocation.objects.get(id=target_id)
        except StorageLocation.DoesNotExist:
            return Response({'error': 'Целевое место не найдено'}, status=404)

        if target.is_full:
            return Response({'error': 'Целевое место заполнено'}, status=400)

        items = InventoryItem.objects.filter(id__in=item_ids, storage_location=source)
        moved_count = items.update(storage_location=target)

        return Response({
            'success': True,
            'moved_count': moved_count,
            'source': StorageLocationSerializer(source).data,
            'target': StorageLocationSerializer(target).data,
        })

    @action(detail=True, methods=['post'])
    def recount(self, request, pk=None):
        """Пересчёт: подтвердить список товаров в ячейке (тело: {item_ids: [...]})"""
        loc = self.get_object()
        confirmed_ids = request.data.get('item_ids', [])
        confirmed_set = set(confirmed_ids)

        # Товары, которые есть в ячейке, но не в списке — помечаем как missing
        current_items = InventoryItem.objects.filter(storage_location=loc)
        missing = []
        for item in current_items:
            if item.id not in confirmed_set:
                missing.append(item.id)

        return Response({
            'success': True,
            'location': StorageLocationDetailSerializer(loc).data,
            'confirmed_count': len(confirmed_set),
            'missing_item_ids': missing,
            'missing_count': len(missing),
        })


# ══════════════════════════════════════════════════════════════════
# Исходящие накладные (УПД)
# ══════════════════════════════════════════════════════════════════

class OutgoingInvoiceViewSet(viewsets.ModelViewSet):
    """Исходящие накладные (УПД) — выдача товаров со склада"""
    queryset = OutgoingInvoice.objects.prefetch_related('items__inventory_item', 'from_legal', 'to_client')
    serializer_class = OutgoingInvoiceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['status', 'from_legal', 'to_client']
    search_fields = ['number', 'to_client__name', 'from_legal__name', 'basis']

    def get_serializer_class(self):
        if self.action == 'create':
            return OutgoingInvoiceCreateSerializer
        return OutgoingInvoiceSerializer

    def create(self, request, *args, **kwargs):
        """Создать УПД с позициями"""
        serializer = OutgoingInvoiceCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'error': f'Ошибка валидации: {serializer.errors}'}, status=400)
        data = serializer.validated_data

        from_legal_id = data.get('from_legal_id')
        to_client_id = data.get('to_client_id')
        items_data = data.get('items', [])

        if not from_legal_id:
            return Response({'error': 'Не указано отправитель (from_legal_id)'}, status=400)
        if not to_client_id:
            return Response({'error': 'Не указан получатель (to_client_id)'}, status=400)

        from .models import LegalEntity, Client, InventoryItem

        try:
            from_legal = LegalEntity.objects.get(id=from_legal_id)
        except LegalEntity.DoesNotExist:
            return Response({'error': f'Юрлицо id={from_legal_id} не найдено'}, status=400)

        try:
            to_client = Client.objects.get(id=to_client_id)
        except Client.DoesNotExist:
            return Response({'error': f'Клиент id={to_client_id} не найден'}, status=400)

        invoice = OutgoingInvoice.objects.create(
            from_legal=from_legal,
            to_client=to_client,
            basis=data.get('basis', ''),
            received_by_name=data.get('received_by_name', ''),
            notes=data.get('notes', ''),
        )

        errors = []
        for item_data in items_data:
            item_id = item_data.get('inventory_item')
            if not item_id:
                errors.append('Пропущена позиция без inventory_item')
                continue
            try:
                inv_item = InventoryItem.objects.get(id=item_id)
                qty = item_data.get('quantity', 1)
                price = item_data.get('unit_price', inv_item.sale_price or 0)
                OutgoingInvoiceItem.objects.create(
                    invoice=invoice,
                    inventory_item=inv_item,
                    quantity=qty,
                    unit_price=price,
                    vat_rate=item_data.get('vat_rate', '20%'),
                    notes=item_data.get('notes', ''),
                )
            except InventoryItem.DoesNotExist:
                errors.append(f"Товар id={item_id} не найден")

        return Response({
            'success': True,
            'invoice': OutgoingInvoiceSerializer(invoice).data,
            'errors': errors,
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def issue(self, request, pk=None):
        """Провести выдачу: списать товары со склада"""
        invoice = self.get_object()
        if invoice.status != 'draft':
            return Response({'error': 'Накладная уже проведена или аннулирована'}, status=400)
        try:
            invoice.issue(request.user)
            return Response({'success': True, 'invoice': OutgoingInvoiceSerializer(invoice).data})
        except ValueError as e:
            return Response({'error': str(e)}, status=400)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Аннулировать накладную"""
        invoice = self.get_object()
        if invoice.status == 'cancelled':
            return Response({'error': 'Уже аннулирована'}, status=400)
        invoice.status = 'cancelled'
        invoice.save()
        return Response({'success': True, 'invoice': OutgoingInvoiceSerializer(invoice).data})

    @action(detail=False, methods=['get'])
    def print(self, request):
        """Данные для печати УПД"""
        invoice_id = request.query_params.get('id')
        if not invoice_id:
            return Response({'error': 'Укажите ?id=...'}, status=400)
        try:
            invoice = OutgoingInvoice.objects.prefetch_related(
                'items__inventory_item', 'from_legal', 'to_client'
            ).get(id=invoice_id)
        except OutgoingInvoice.DoesNotExist:
            return Response({'error': 'Накладная не найдена'}, status=404)

        return Response({
            'number': invoice.number,
            'date': invoice.date.isoformat(),
            'from_legal': {
                'name': invoice.from_legal.name,
                'short_name': invoice.from_legal.short_name,
                'inn': invoice.from_legal.inn,
                'kpp': invoice.from_legal.kpp,
                'address': invoice.from_legal.legal_address,
            },
            'to_client': {
                'name': invoice.to_client.name,
                'phone': invoice.to_client.phone,
                'address': invoice.to_client.address,
                'inn': invoice.to_client.inn,
                'is_legal': invoice.to_client.is_legal,
            },
            'basis': invoice.basis,
            'received_by_name': invoice.received_by_name,
            'total_amount': str(invoice.total_amount),
            'total_vat': str(invoice.total_vat),
            'items': [{
                'name': item.inventory_item.name,
                'barcode': item.inventory_item.barcode,
                'unit': item.inventory_item.unit,
                'quantity': item.quantity,
                'unit_price': str(item.unit_price),
                'amount': str(item.amount),
                'vat_rate': item.vat_rate,
            } for item in invoice.items.all()],
        })


# ══════════════════════════════════════════════════════════════════
# Asterisk PBX — управление телефонией
# ══════════════════════════════════════════════════════════════════

class AsteriskSipPeerViewSet(viewsets.ModelViewSet):
    """SIP-аккаунты (внутренние номера)"""
    queryset = AsteriskSipPeer.objects.all().order_by('name')
    serializer_class = AsteriskSipPeerSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'display_name', 'caller_id']

    def perform_create(self, serializer):
        # Генерируем пароль, если не задан
        if not serializer.validated_data.get('secret'):
            import secrets
            serializer.validated_data['secret'] = secrets.token_urlsafe(12)
        serializer.save()


class AsteriskTrunkViewSet(viewsets.ModelViewSet):
    """SIP-транки (подключение к провайдерам)"""
    queryset = AsteriskTrunk.objects.all().order_by('name')
    serializer_class = AsteriskTrunkSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'provider', 'host']


class AsteriskRouteViewSet(viewsets.ModelViewSet):
    """Маршруты звонков"""
    queryset = AsteriskRoute.objects.select_related('trunk').all().order_by('direction', 'priority')
    serializer_class = AsteriskRouteSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['direction', 'is_active']
    search_fields = ['name', 'match_pattern']


class AsteriskIvrViewSet(viewsets.ModelViewSet):
    """Голосовые меню (IVR)"""
    queryset = AsteriskIvr.objects.prefetch_related('options').all().order_by('name')
    serializer_class = AsteriskIvrSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'description']

    @action(detail=True, methods=['post'])
    def add_option(self, request, pk=None):
        """Добавить опцию в IVR-меню"""
        ivr = self.get_object()
        serializer = AsteriskIvrOptionSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(ivr=ivr)
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

    @action(detail=True, methods=['delete'], url_path='remove-option/(?P<option_id>[^/.]+)')
    def remove_option(self, request, pk=None, option_id=None):
        """Удалить опцию из IVR-меню"""
        ivr = self.get_object()
        opt = get_object_or_404(AsteriskIvrOption, id=option_id, ivr=ivr)
        opt.delete()
        return Response({'ok': True})


class AsteriskIvrOptionViewSet(viewsets.ModelViewSet):
    """Опции IVR (без вложенности)"""
    queryset = AsteriskIvrOption.objects.all()
    serializer_class = AsteriskIvrOptionSerializer


class AsteriskVoicemailViewSet(viewsets.ModelViewSet):
    """Автоответчики / голосовая почта"""
    queryset = AsteriskVoicemail.objects.all().order_by('mailbox')
    serializer_class = AsteriskVoicemailSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['mailbox', 'display_name', 'email']


class AsteriskCallRecordingViewSet(viewsets.ReadOnlyModelViewSet):
    """Записи звонков"""
    queryset = AsteriskCallRecording.objects.select_related('client').all().order_by('-start_time')
    serializer_class = AsteriskCallRecordingSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['direction']
    search_fields = ['caller', 'callee', 'client__name']


# ══════════════════════════════════════════════════════════════════
# Ростелеком АТС — журнал звонков
# ══════════════════════════════════════════════════════════════════

class CallLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Журнал звонков (CDR) из Ростелеком АТС"""
    queryset = CallLog.objects.select_related('client').order_by('-start_time')
    serializer_class = CallLogSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['direction', 'status', 'call_type']
    search_fields = ['phone', 'client__name']


class ApartmentViewSet(viewsets.ReadOnlyModelViewSet):
    """Квартиры — группировка клиентов по building+номер."""
    queryset = Apartment.objects.select_related('building', 'entrance').all()
    serializer_class = ApartmentSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['building']
    search_fields = ['number', 'building__street_name', 'building__city']
    pagination_class = None

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return ApartmentDetailSerializer
        return ApartmentSerializer


# ══════════════════════════════════════════════════════════════════
# Аудит действий сотрудников
# ══════════════════════════════════════════════════════════════════

class AuditLogPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 500


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Журнал действий сотрудников (только чтение)."""
    queryset = AuditLog.objects.select_related('user').all()
    serializer_class = AuditLogSerializer
    pagination_class = AuditLogPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['action', 'model_name', 'user']
    search_fields = ['object_repr', 'model_name', 'user__username', 'user__first_name',
                     'user__last_name', 'object_id']
    ordering_fields = ['created_at', 'action', 'model_name']
    ordering = ['-created_at']

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return AuditLog.objects.none()

        # Только админы и директора видят всё
        profile = getattr(user, 'profile', None)
        role = getattr(profile, 'role', '') or ''

        if user.is_staff or role in ['admin', 'general_director', 'executive_director',
                                     'technical_director', 'tech_director', 'supervisor']:
            queryset = AuditLog.objects.select_related('user').all()
        else:
            queryset = AuditLog.objects.select_related('user').filter(user=user)

        # Фильтр по периоду: created_at_after / created_at_before (ISO) или date_from / date_to
        from django.utils.dateparse import parse_datetime, parse_date

        def _parse(value, is_end=False):
            if not value:
                return None
            value = str(value).strip()
            parsed = parse_datetime(value)
            if parsed is None:
                d = parse_date(value)
                if d is None:
                    return None
                parsed = timezone.datetime.combine(d, timezone.datetime.max.time())
                parsed = timezone.make_aware(parsed)
            elif timezone.is_naive(parsed):
                parsed = timezone.make_aware(parsed)
            if is_end and parsed.hour == 0 and parsed.minute == 0 and parsed.second == 0:
                parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
            return parsed

        after = _parse(self.request.GET.get('created_at_after') or self.request.GET.get('date_from'))
        before = _parse(self.request.GET.get('created_at_before') or self.request.GET.get('date_to'), is_end=True)
        if after:
            queryset = queryset.filter(created_at__gte=after)
        if before:
            queryset = queryset.filter(created_at__lte=before)

        # Отдельные фильтры из интерфейса
        ip = self.request.GET.get('ip_address')
        if ip:
            queryset = queryset.filter(ip_address=ip)
        only_problems = self.request.GET.get('only_unclear')
        if only_problems in ('1', 'true', 'yes'):
            queryset = queryset.filter(model_name__in=['Неизвестно', ''])

        return queryset


# ══════════════════════════════════════════════════════════════════
# Инструменты (выдача/возврат)
# ══════════════════════════════════════════════════════════════════

class ToolViewSet(viewsets.ModelViewSet):
    """Инструменты на складе"""
    queryset = Tool.objects.all()
    serializer_class = ToolSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['tool_type', 'status', 'current_holder']
    search_fields = ['name', 'serial_number', 'barcode', 'model_name']

    @action(detail=True, methods=['post'])
    def issue(self, request, pk=None):
        """Выдать инструмент сотруднику"""
        tool = self.get_object()
        master_id = request.data.get('master_id')
        qty = int(request.data.get('quantity', 1))
        if not master_id:
            return Response({'error': 'Укажите master_id'}, status=400)
        try:
            master = Master.objects.get(id=master_id)
        except Master.DoesNotExist:
            return Response({'error': 'Сотрудник не найден'}, status=404)
        if tool.quantity < qty:
            return Response({'error': f'Недостаточно на складе (доступно: {tool.quantity})'}, status=400)
        ToolMovement.objects.create(
            tool=tool, movement_type='issued', quantity=qty,
            master=master, performed_by=request.user,
            notes=request.data.get('notes', f'Выдан {master}')
        )
        return Response(ToolSerializer(tool).data)

    @action(detail=True, methods=['post'])
    def return_tool(self, request, pk=None):
        """Вернуть инструмент на склад"""
        tool = self.get_object()
        qty = int(request.data.get('quantity', 1))
        ToolMovement.objects.create(
            tool=tool, movement_type='returned', quantity=qty,
            master=tool.current_holder, performed_by=request.user,
            notes=request.data.get('notes', 'Возврат на склад')
        )
        return Response(ToolSerializer(tool).data)

    @action(detail=True, methods=['post'])
    def mark_broken(self, request, pk=None):
        """Пометить инструмент как сломанный"""
        tool = self.get_object()
        ToolMovement.objects.create(
            tool=tool, movement_type='broken', quantity=1,
            performed_by=request.user,
            notes=request.data.get('notes', 'Поломка')
        )
        return Response(ToolSerializer(tool).data)


class ToolMovementViewSet(viewsets.ReadOnlyModelViewSet):
    """Движения инструментов (только чтение)"""
    queryset = ToolMovement.objects.select_related('tool', 'master', 'performed_by').all()
    serializer_class = ToolMovementSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['tool', 'master', 'movement_type']


# ══════════════════════════════════════════════════════════════════
# Версии мобильного приложения (OTA-обновления)
# ══════════════════════════════════════════════════════════════════

class AppVersionViewSet(viewsets.ModelViewSet):
    """Управление версиями мобильного приложения."""
    queryset = AppVersion.objects.all()
    serializer_class = AppVersionSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['platform', 'is_active']

    def get_permissions(self):
        if self.action in ('check',):
            return [IsAuthenticated()]
        if self.action == 'download':
            # Скачивание APK — публичное (для страницы загрузки)
            return [AllowAny()]
        return [IsAdminUser()]

    @action(detail=False, methods=['get'])
    def check(self, request):
        """Проверить наличие обновления.
        Параметры: ?platform=android&version_code=15&version=1.2.0
        """
        platform = request.query_params.get('platform', 'android')
        current_version_code = int(request.query_params.get('version_code', 0))
        current_version = request.query_params.get('version', '0')

        latest = AppVersion.objects.filter(
            platform=platform, is_active=True
        ).order_by('-version_code').first()

        if not latest:
            return Response({'has_update': False, 'message': 'Нет доступных версий'})

        has_update = latest.version_code > current_version_code

        return Response({
            'has_update': has_update,
            'is_required': latest.is_required if has_update else False,
            'latest_version': latest.version,
            'latest_version_code': latest.version_code,
            'changelog': latest.changelog,
            'file_size': latest.file_size,
            'file_hash': latest.file_hash,
            'download_url': self._get_public_download_url(latest) if has_update and latest.apk_file else None,
            'released_at': latest.created_at.isoformat(),
        })

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        """Скачать APK/IPA файл"""
        version = get_object_or_404(AppVersion, pk=pk, is_active=True)
        if not version.apk_file:
            return Response({'error': 'Файл не загружен'}, status=404)

        file_path = version.apk_file.path
        filename = f'videoservice-v{version.version}.apk'

        from django.http import FileResponse
        response = FileResponse(open(file_path, 'rb'), content_type='application/vnd.android.package-archive')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response['Content-Length'] = version.file_size
        return response

    def _get_public_download_url(self, version):
        """URL для скачивания APK по адресу, с которого обратился клиент.

        Раньше здесь брался жёстко заданный внешний IP (83.243.73.86) — при
        переносе CRM на другой сервер ссылка вела на несуществующий адрес.
        Теперь используется хост текущего запроса (учитывает X-Forwarded-Host
        от Express-прокси), а внешний IP из настроек — только как запасной вариант.
        """
        path = f'/api/app-versions/{version.id}/download/'
        request = getattr(self, 'request', None)
        if request is not None:
            try:
                return request.build_absolute_uri(path)
            except Exception:
                pass

        settings_obj = SystemSettings.objects.first()
        if settings_obj and settings_obj.external_ip:
            port = settings_obj.external_port or 3000
            return f'http://{settings_obj.external_ip}:{port}{path}'

        return path


# ══════════════════════════════════════════════════════════════════
# Инструкции / Wiki
# ══════════════════════════════════════════════════════════════════

class InstructionViewSet(viewsets.ModelViewSet):
    """Инструкции (PDF) для мобильного приложения Wiki"""
    queryset = Instruction.objects.filter(is_active=True)
    serializer_class = InstructionSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['category', 'is_active']
    search_fields = ['title', 'description']

    def get_permissions(self):
        if self.action == 'list' or self.action == 'retrieve':
            return [IsAuthenticated()]  # Просмотр — авторизованные
        return [IsAdminUser()]  # Управление — только админ

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        """Скачать PDF инструкции"""
        instruction = self.get_object()
        if not instruction.pdf_file:
            return Response({'error': 'Файл не загружен'}, status=404)
        from django.http import FileResponse
        filename = instruction.pdf_file.name.split('/')[-1]
        response = FileResponse(open(instruction.pdf_file.path, 'rb'), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        response['Content-Length'] = instruction.file_size
        return response


# ══════════════════════════════════════════════════════════════════
# ЕРЦ (Единый расчётный центр)
# ══════════════════════════════════════════════════════════════════

class ErcAccountViewSet(viewsets.ModelViewSet):
    """Лицевые счета ЕРЦ"""
    queryset = ErcAccount.objects.all()
    serializer_class = ErcAccountSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['is_active']
    search_fields = ['account_number', 'full_name', 'address']


class ErcBillingRecordViewSet(viewsets.ModelViewSet):
    """Платёжные записи ЕРЦ"""
    queryset = ErcBillingRecord.objects.all()
    serializer_class = ErcBillingRecordSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['account', 'period']
    search_fields = ['account__account_number', 'account__full_name', 'account__address']


# ══════════════════════════════════════════════════════════════════
# Справочники: подъезды, УК, тарифы, внутренние платежи
# ══════════════════════════════════════════════════════════════════

class BuildingEntranceViewSet(viewsets.ModelViewSet):
    """Подъезды домов"""
    queryset = BuildingEntrance.objects.select_related('building', 'building__management_company_fk', 'building__region').all()
    serializer_class = BuildingEntranceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['building', 'building__management_company_fk', 'building__region']
    search_fields = ['building__street_name', 'building__city', 'ip_address', 'access_code', 'programming_code', 'notes']
    ordering_fields = ['building__street_name', 'building__city', 'building__apartments_count', 'building__management_company_fk__name', 'number']
    ordering = ['building__street_name']
    pagination_class = None

    @action(detail=True, methods=['get'])
    def orders(self, request, pk=None):
        """История заявок по подъезду (ищем по адресу дома)."""
        entrance = self.get_object()
        building = entrance.building
        orders = Order.objects.filter(building=building).select_related('master__user').order_by('-created_at')
        return Response([{'id': o.id, 'number': o.number, 'order_type': o.order_type,
                          'order_type_display': o.get_order_type_display(), 'status': o.status,
                          'status_display': o.get_status_display(),
                          'master_name': o.master.user.get_full_name() or o.master.user.username if o.master else '—',
                          'created_at': o.created_at.isoformat()} for o in orders])

    @action(detail=True, methods=['get'])
    def apartments(self, request, pk=None):
        """Список квартир в подъезде (клиенты)."""
        entrance = self.get_object()
        building = entrance.building
        clients = Client.objects.filter(building=building).order_by('apartment')
        if entrance.apartment_from and entrance.apartment_to:
            # Пытаемся отфильтровать по диапазону
            try:
                from_num = int(entrance.apartment_from)
                to_num = int(entrance.apartment_to)
                # apartment — CharField, фильтруем примерно
                result = []
                for c in clients:
                    if c.apartment:
                        try:
                            ap = int(c.apartment)
                            if from_num <= ap <= to_num:
                                result.append({'id': c.id, 'name': c.name, 'apartment': c.apartment,
                                               'phone': c.phone, 'personal_account_number': c.personal_account_number})
                        except ValueError:
                            result.append({'id': c.id, 'name': c.name, 'apartment': c.apartment,
                                           'phone': c.phone, 'personal_account_number': c.personal_account_number})
                return Response(result)
            except (ValueError, TypeError):
                pass
        result = [{'id': c.id, 'name': c.name, 'apartment': c.apartment,
                   'phone': c.phone, 'personal_account_number': c.personal_account_number}
                  for c in clients[:100]]
        return Response(result)

    @action(detail=True, methods=['get', 'post'])
    def systems(self, request, pk=None):
        """Системы (тарифы) подъезда: домофон, видеонаблюдение и т.д."""
        from .models import EntranceSystem, Tariff
        from .serializers import EntranceSystemSerializer
        from .finance_service import entrance_apartments_count

        entrance = self.get_object()
        if request.method == 'GET':
            qs = entrance.systems.filter(is_active=True).select_related('tariff')
            return Response(EntranceSystemSerializer(qs, many=True).data)

        data = request.data.copy()
        data['entrance'] = entrance.id
        system_type = data.get('system_type')
        tariff_id = data.get('tariff') or None
        system_id = data.get('id')

        apartments = entrance_apartments_count(entrance)
        monthly = data.get('monthly_amount')
        if tariff_id and (not monthly or float(monthly) == 0):
            tariff = get_object_or_404(Tariff, id=tariff_id)
            monthly = float(tariff.amount) * apartments
        elif not monthly:
            monthly = 0

        if system_id:
            es = get_object_or_404(EntranceSystem, id=system_id, entrance=entrance)
            if tariff_id:
                es.tariff_id = tariff_id
            es.monthly_amount = monthly
            if data.get('notes') is not None:
                es.notes = data['notes']
            es.save()
            return Response(EntranceSystemSerializer(es).data)

        if system_type:
            es, _ = EntranceSystem.objects.update_or_create(
                entrance=entrance, system_type=system_type,
                defaults={'tariff_id': tariff_id, 'monthly_amount': monthly,
                          'notes': data.get('notes', ''), 'is_active': True}
            )
            return Response(EntranceSystemSerializer(es).data)
        return Response({'error': 'Укажите system_type или id'}, status=400)

    @action(detail=True, methods=['delete'], url_path='systems/(?P<system_id>[^/.]+)')
    def delete_system(self, request, pk=None, system_id=None):
        """Отключить систему подъезда."""
        from .models import EntranceSystem
        entrance = self.get_object()
        es = get_object_or_404(EntranceSystem, id=system_id, entrance=entrance)
        es.is_active = False
        es.save()
        return Response({'ok': True})

    @action(detail=True, methods=['get'], url_path='tariff_summary')
    def tariff_summary(self, request, pk=None):
        """Суммы по тарифам подъезда: с квартиры и со всех квартир подъезда."""
        entrance = self.get_object()
        from .finance_service import entrance_summary
        return Response(entrance_summary(entrance))

    @action(detail=True, methods=['get'], url_path='payment_stats')
    def payment_stats(self, request, pk=None):
        """Начислено/оплачено за месяц по тарифу подъезда и список должников."""
        entrance = self.get_object()
        from .finance_service import entrance_payment_stats, parse_period
        period = parse_period(request.query_params.get('period'))
        return Response(entrance_payment_stats(entrance, period))


MONTH_NAMES_RU = ['', 'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
                  'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']


def _mc_can_manage_payments(user):
    """Вносить начисления и оплаты УК/ТСЖ может только бухгалтер и руководство."""
    if not getattr(user, 'is_authenticated', False):
        return False
    role = getattr(getattr(user, 'profile', None), 'role', '')
    if role in ('accountant', 'admin', 'general_director', 'executive_director',
                'tech_director'):
        return True
    if getattr(user, 'is_superuser', False):
        return True
    from .permissions import user_has
    return user_has(user, 'payments_manage') or user_has(user, 'finance_export')


def _mc_can_manage_contracts(user):
    """Загружать/менять договоры может бухгалтер, руководство или право «УК: управление»."""
    if _mc_can_manage_payments(user):
        return True
    from .permissions import user_has
    return user_has(user, 'companies_manage')


def _mc_can_view(user):
    """Просмотр карточки УК."""
    if _mc_can_manage_payments(user):
        return True
    from .permissions import user_has
    return user_has(user, 'companies_view')


class ManagementCompanyViewSet(viewsets.ModelViewSet):
    """Управляющие компании / ТСЖ"""
    queryset = ManagementCompany.objects.all()
    serializer_class = ManagementCompanySerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'short_name', 'inn', 'phone', 'email', 'notes',
                     # поиск по адресу дома: находится УК по улице/деревне
                     'buildings_list__city', 'buildings_list__street_name']
    pagination_class = None  # все 49 компаний сразу

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        # поиск по домам даёт дубли — убираем их
        if self.request.query_params.get('search'):
            qs = qs.distinct()
        return qs

    @action(detail=False, methods=['get'])
    def lookup_inn(self, request):
        """Поиск организации по ИНН через DaData Party API."""
        inn = request.query_params.get('inn', '').strip()
        if not inn:
            return Response({'success': False, 'error': 'Укажите ИНН'}, status=400)
        from .dadata_service import suggest_party_by_inn
        result = suggest_party_by_inn(inn)
        return Response(result)

    @action(detail=True, methods=['get'])
    def buildings(self, request, pk=None):
        """Список домов, которые обслуживает эта УК (из Building FK)"""
        company = self.get_object()
        buildings = company.buildings_list.select_related('region').order_by('street_name', 'house_number')

        return Response([{
            'id': b.id,
            'city': b.city,
            'street_name': b.street_name,
            'house_number': b.house_number,
            'building_number': b.building_number,
            'apartments_count': b.apartments_count,
            'entrances_count': b.entrances_count,
            'management_company_fk': b.management_company_fk_id,
            'clients_count': b.residents.count(),
        } for b in buildings])

    @action(detail=True, methods=['post'])
    def add_building(self, request, pk=None):
        """Привязать дом к этой УК"""
        company = self.get_object()
        building_id = request.data.get('building_id')
        if not building_id:
            return Response({'error': 'Укажите building_id'}, status=400)
        building = get_object_or_404(Building, id=building_id)
        building.management_company_fk = company
        building.management_company = company.name
        building.save()
        return Response({'ok': True})

    @action(detail=True, methods=['post'])
    def remove_building(self, request, pk=None):
        """Отвязать дом от этой УК"""
        company = self.get_object()
        building_id = request.data.get('building_id')
        if not building_id:
            return Response({'error': 'Укажите building_id'}, status=400)
        building = get_object_or_404(Building, id=building_id, management_company_fk=company)
        building.management_company_fk = None
        building.save()
        return Response({'ok': True})

    @action(detail=True, methods=['post'])
    def generate_clients(self, request, pk=None):
        """Создать клиентов-квартиры для домов этой УК по подъездам.
        Если передан building_id — только для одного дома, иначе для всех."""
        company = self.get_object()
        building_id = request.data.get('building_id')

        buildings_qs = company.buildings_list.all()
        if building_id:
            buildings_qs = buildings_qs.filter(id=building_id)

        total_created = 0
        for building in buildings_qs:
            for entrance in building.entrances.all():
                if entrance.apartment_from and entrance.apartment_to:
                    for apt in range(entrance.apartment_from, entrance.apartment_to + 1):
                        apt_str = str(apt)
                        # Создаём квартиру
                        apt_obj, _ = Apartment.objects.get_or_create(
                            building=building, number=apt_str,
                            defaults={'entrance': entrance}
                        )
                        if not apt_obj.entrance:
                            apt_obj.entrance = entrance
                            apt_obj.save(update_fields=['entrance'])
                        # Создаём клиента
                        _, c = Client.objects.get_or_create(
                            building=building, apartment=apt_str,
                            defaults={
                                'name': f'Квартира {apt_str}',
                                'address': f'г. {building.city}, {building.street_name}, д. {building.house_number}, кв. {apt_str}',
                                'management_company': company,
                                'entrance': entrance,
                                'apartment_obj': apt_obj,
                                'source': 'manual', 'erc_enabled': True,
                            }
                        )
                        total_created += 1

        return Response({'ok': True, 'clients_created': total_created})

    @action(detail=True, methods=['post'])
    def apply_tariff(self, request, pk=None):
        """Применить тариф ко всем клиентам УК: сумма = тариф × квартир в доме."""
        company = self.get_object()
        tariff_id = request.data.get('tariff_id')
        building_id = request.data.get('building_id')  # опционально: только для одного дома

        if not tariff_id:
            return Response({'error': 'Укажите tariff_id'}, status=400)
        tariff = get_object_or_404(Tariff, id=tariff_id)

        clients_qs = Client.objects.filter(management_company=company)
        if building_id:
            clients_qs = clients_qs.filter(building_id=building_id)

        # Считаем сумму: тариф × количество квартир в доме
        if not building_id:
            # Для каждого дома УК: своя сумма
            for bld in company.buildings_list.all():
                clients_in_bld = clients_qs.filter(building=bld)
                clients_in_bld.update(tariff=tariff, monthly_payment=tariff.amount * bld.apartments_count)
        else:
            building = get_object_or_404(Building, id=building_id)
            clients_qs.update(tariff=tariff, monthly_payment=tariff.amount * building.apartments_count)

        updated = clients_qs.count()
        return Response({'ok': True, 'updated_clients': updated, 'tariff': TariffSerializer(tariff).data,
                         'monthly_total': float(tariff.amount) * (building.apartments_count if building_id else sum(b.apartments_count for b in company.buildings_list.all()))})

    @action(detail=True, methods=['get'])
    def orders(self, request, pk=None):
        """История заявок: прямые (management_company) + по домам этой УК"""
        company = self.get_object()
        # Заявки напрямую от УК
        direct_orders = Order.objects.filter(management_company=company)
        # Заявки по домам УК
        building_ids = company.buildings_list.values_list('id', flat=True)
        building_orders = Order.objects.filter(building_id__in=building_ids)
        # Объединяем
        all_orders = (direct_orders | building_orders).select_related('master__user', 'client', 'management_company').distinct().order_by('-created_at')
        return Response([{
            'id': o.id, 'number': o.number, 'order_type': o.order_type,
            'order_type_display': o.get_order_type_display(), 'status': o.status,
            'status_display': o.get_status_display(),
            'master_name': o.master.user.get_full_name() or o.master.user.username if o.master else '—',
            'address': o.address,
            'client_name': o.client.name if o.client else (o.management_company.short_name if o.management_company else ''),
            'created_at': o.created_at.isoformat(),
        } for o in all_orders])

    @action(detail=True, methods=['get'])
    def estimates_list(self, request, pk=None):
        """Сметы / КП, выставленные этой УК"""
        company = self.get_object()
        # Прямые сметы на УК
        direct = CommercialEstimate.objects.filter(management_company=company)
        # Сметы через заявки УК
        order_ids = Order.objects.filter(management_company=company).values_list('id', flat=True)
        via_orders = CommercialEstimate.objects.filter(order_id__in=order_ids)
        all_estimates = (direct | via_orders).distinct().order_by('-created_at')
        return Response([{
            'id': e.id, 'number': e.number, 'name': e.name,
            'status': e.status, 'status_display': e.get_status_display(),
            'total': str(e.total), 'created_at': e.created_at.isoformat(),
        } for e in all_estimates])

    @action(detail=True, methods=['get', 'post'])
    def contacts(self, request, pk=None):
        """Контакты УК"""
        company = self.get_object()
        if request.method == 'GET':
            qs = MCContact.objects.filter(management_company=company)
            return Response(MCContactSerializer(qs, many=True).data)
        # POST
        serializer = MCContactSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(management_company=company)
        return Response(serializer.data, status=201)

    @action(detail=True, methods=['delete'], url_path='contacts/(?P<contact_id>[^/.]+)')
    def delete_contact(self, request, pk=None, contact_id=None):
        company = self.get_object()
        get_object_or_404(MCContact, id=contact_id, management_company=company).delete()
        return Response({'ok': True})

    @action(detail=True, methods=['get', 'post'])
    def comments(self, request, pk=None):
        """История обращений УК"""
        company = self.get_object()
        if request.method == 'GET':
            qs = MCComment.objects.filter(management_company=company).select_related('author')
            return Response(MCCommentSerializer(qs, many=True).data)
        # POST
        serializer = MCCommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(management_company=company, author=request.user)
        return Response(serializer.data, status=201)

    @action(detail=True, methods=['get', 'post'])
    def contracts(self, request, pk=None):
        """Договоры обслуживания УК/ТСЖ (с файлом договора)."""
        company = self.get_object()
        if request.method == 'GET':
            if not _mc_can_view(request.user):
                return Response({'error': 'Недостаточно прав'}, status=403)
            qs = MCContract.objects.filter(management_company=company)
            ctx = {'request': request}
            return Response(MCContractSerializer(qs, many=True, context=ctx).data)
        if not _mc_can_manage_contracts(request.user):
            return Response({'error': 'Добавлять договоры может бухгалтер или руководитель'},
                            status=403)
        serializer = MCContractSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save(management_company=company)
        return Response(serializer.data, status=201)

    @action(detail=True, methods=['patch', 'put', 'delete'],
            url_path='contracts/(?P<contract_id>[^/.]+)')
    def contract_detail(self, request, pk=None, contract_id=None):
        """Изменение/удаление договора обслуживания."""
        company = self.get_object()
        contract = get_object_or_404(MCContract, id=contract_id,
                                     management_company=company)
        if not _mc_can_manage_contracts(request.user):
            return Response({'error': 'Изменять договоры может бухгалтер или руководитель'},
                            status=403)
        if request.method == 'DELETE':
            contract.delete()
            return Response({'ok': True})
        serializer = MCContractSerializer(contract, data=request.data, partial=True,
                                          context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def billing(self, request, pk=None):
        """Начисления и оплаты по договорам: таблица «договор × месяц» за год."""
        company = self.get_object()
        if not _mc_can_view(request.user):
            return Response({'error': 'Недостаточно прав'}, status=403)
        today = timezone.localdate()
        try:
            year = int(request.query_params.get('year') or today.year)
        except (TypeError, ValueError):
            year = today.year

        contracts = list(MCContract.objects.filter(management_company=company)
                         .order_by('-is_active', 'title'))
        pays = {}
        for p in MCPayment.objects.filter(management_company=company,
                                          period__year=year).select_related('contract'):
            pays[(p.contract_id, p.period.month)] = p

        rows = []
        tot_charged = 0.0
        tot_paid = 0.0
        for c in contracts:
            start_month = 1
            if c.signed_at:
                if c.signed_at.year > year:
                    continue
                if c.signed_at.year == year:
                    start_month = c.signed_at.month
            for m in range(start_month, 13):
                if date(year, m, 1) > today.replace(day=1):
                    break
                p = pays.get((c.id, m))
                charged = float(p.amount_charged) if p else float(c.monthly_amount or 0)
                paid = float(p.amount_paid) if p else 0.0
                rows.append({
                    'key': f'{c.id}-{year}-{m:02d}',
                    'contract_id': c.id,
                    'contract_title': c.title,
                    'service_type_display': c.get_service_type_display(),
                    'period': f'{year}-{m:02d}',
                    'period_label': f'{MONTH_NAMES_RU[m]} {year}',
                    'charged': round(charged, 2),
                    'paid': round(paid, 2),
                    'debt': round(charged - paid, 2),
                    'payment_id': p.id if p else None,
                    'paid_at': p.paid_at.isoformat() if (p and p.paid_at) else '',
                    'payment_method': p.payment_method if p else 'bank',
                    'payment_method_display': (p.get_payment_method_display()
                                               if p else 'Банковский перевод'),
                    'document_number': p.document_number if p else '',
                    'notes': p.notes if p else '',
                    'is_confirmed': bool(p.is_confirmed) if p else False,
                })
                tot_charged += charged
                tot_paid += paid

        rows.sort(key=lambda r: (r['period'], r['contract_title']), reverse=True)
        return Response({
            'year': year,
            'contracts': MCContractSerializer(contracts, many=True,
                                              context={'request': request}).data,
            'rows': rows,
            'totals': {
                'charged': round(tot_charged, 2),
                'paid': round(tot_paid, 2),
                'debt': round(tot_charged - tot_paid, 2),
            },
        })

    @action(detail=True, methods=['get', 'post'])
    def payments(self, request, pk=None):
        """Начисления и оплаты УК по договорам. Вносит только бухгалтер."""
        company = self.get_object()
        qs = MCPayment.objects.filter(management_company=company).select_related('contract')
        if request.method == 'GET':
            if not _mc_can_view(request.user):
                return Response({'error': 'Недостаточно прав'}, status=403)
            return Response(MCPaymentSerializer(qs.order_by('-period'), many=True).data)

        if not _mc_can_manage_payments(request.user):
            return Response({'error': 'Вносить начисления и оплаты может только бухгалтер'},
                            status=403)

        data = request.data
        period_raw = str(data.get('period') or '').strip()
        period = None
        try:
            if len(period_raw) == 7:  # YYYY-MM
                period = datetime.strptime(period_raw + '-01', '%Y-%m-%d').date()
            elif period_raw:
                period = datetime.strptime(period_raw[:10], '%Y-%m-%d').date()
        except ValueError:
            period = None
        if not period:
            return Response({'error': 'Укажите период (месяц)'}, status=400)

        contract = None
        contract_raw = data.get('contract') or data.get('contract_id')
        if contract_raw:
            contract = MCContract.objects.filter(id=contract_raw,
                                                management_company=company).first()
            if contract is None:
                return Response({'error': 'Договор не найден'}, status=404)

        paid_at = None
        paid_raw = str(data.get('paid_at') or '').strip()
        if paid_raw:
            try:
                paid_at = datetime.strptime(paid_raw[:10], '%Y-%m-%d').date()
            except ValueError:
                paid_at = None

        def _num(value):
            try:
                return float(str(value).replace(',', '.').replace(' ', '')) if value not in (None, '') else 0.0
            except (TypeError, ValueError):
                return 0.0

        amount_charged = _num(data.get('amount_charged'))
        amount_paid = _num(data.get('amount_paid'))

        payment = None
        if contract is not None:
            payment = qs.filter(contract=contract, period=period).first()
        else:
            payment = qs.filter(contract__isnull=True, period=period).first()
        created = payment is None
        if created:
            payment = MCPayment(management_company=company, contract=contract,
                                period=period)
        payment.amount_charged = amount_charged
        payment.amount_paid = amount_paid
        payment.paid_at = paid_at
        payment.payment_method = data.get('payment_method') or 'bank'
        payment.document_number = str(data.get('document_number') or '').strip()[:100]
        payment.notes = str(data.get('notes') or '').strip()
        payment.created_by = request.user
        if amount_paid > 0:
            payment.is_confirmed = True
            payment.confirmed_by = request.user
            payment.confirmed_at = timezone.now()
        payment.save()
        serializer = MCPaymentSerializer(payment, context={'request': request})
        return Response(serializer.data, status=201 if created else 200)

    @action(detail=True, methods=['post'])
    def confirm_payment(self, request, pk=None):
        """Бухгалтер подтверждает поступление оплаты"""
        if not _mc_can_manage_payments(request.user):
            return Response({'error': 'Подтверждать оплаты может только бухгалтер'},
                            status=403)
        payment_id = request.data.get('payment_id')
        payment = get_object_or_404(MCPayment, id=payment_id, management_company_id=pk)
        payment.is_confirmed = True
        payment.confirmed_by = request.user
        payment.confirmed_at = timezone.now()
        payment.save()
        return Response(MCPaymentSerializer(payment).data)

    @action(detail=True, methods=['post'])
    def toggle_active(self, request, pk=None):
        """Включить/выключить обслуживание УК"""
        company = self.get_object()
        company.is_active = not company.is_active
        if not company.is_active:
            company.terminated_at = timezone.now().date()
            company.termination_reason = request.data.get('reason', '')
            # Обновляем статус клиентов
            Client.objects.filter(management_company=company).update(
                erc_enabled=False, notes=f'[АВТО] УК снята с обслуживания: {company.termination_reason}'
            )
        else:
            company.terminated_at = None
            company.termination_reason = ''
            Client.objects.filter(management_company=company).update(erc_enabled=True)
        company.save()
        return Response(ManagementCompanySerializer(company).data)

    @action(detail=True, methods=['get'], url_path='tariff_summary')
    def tariff_summary(self, request, pk=None):
        """Сколько денег в месяц приходит по тарифам с домов этой УК/ТСЖ."""
        company = self.get_object()
        from .finance_service import company_summary
        return Response(company_summary(company))

    @action(detail=True, methods=['post'], url_path='merge')
    def merge(self, request, pk=None):
        """Объединить УК/ТСЖ-дубли: всё переносится на эту УК, дубли удаляются."""
        from django.db import transaction

        keeper = self.get_object()
        source_ids = request.data.get('source_ids') or []
        try:
            source_ids = [int(x) for x in source_ids if int(x) != keeper.id]
        except (TypeError, ValueError):
            return Response({'error': 'Некорректный список УК'}, status=400)
        if not source_ids:
            return Response({'error': 'Не указаны УК для объединения'}, status=400)

        sources = list(ManagementCompany.objects.filter(id__in=source_ids))
        if not sources:
            return Response({'error': 'УК не найдены'}, status=404)

        merged = []
        buildings_moved = clients_moved = orders_moved = estimates_moved = 0
        contracts_moved = payments_moved = contacts_moved = comments_moved = 0

        # Реквизиты, которые не должны остаться пустыми после объединения
        fill_fields = ['short_name', 'inn', 'phone', 'email', 'contract_number',
                       'contract_date', 'contract_amount', 'notes']

        with transaction.atomic():
            for src in sources:
                # Дома
                buildings_moved += Building.objects.filter(
                    management_company_fk=src
                ).update(management_company_fk=keeper)

                # Жители
                clients_moved += Client.objects.filter(
                    management_company=src
                ).update(management_company=keeper)

                # Заявки
                orders_moved += Order.objects.filter(
                    management_company=src
                ).update(management_company=keeper)

                # Сметы
                estimates_moved += CommercialEstimate.objects.filter(
                    management_company=src
                ).update(management_company=keeper)

                # Договоры обслуживания, начисления и оплаты
                contracts_moved += MCContract.objects.filter(
                    management_company=src
                ).update(management_company=keeper)
                payments_moved += MCPayment.objects.filter(
                    management_company=src
                ).update(management_company=keeper)

                # Контакты и история обращений
                contacts_moved += MCContact.objects.filter(
                    management_company=src
                ).update(management_company=keeper)
                comments_moved += MCComment.objects.filter(
                    management_company=src
                ).update(management_company=keeper)

                # Пустые реквизиты основной УК дополняем из дубля
                for field in fill_fields:
                    cur = getattr(keeper, field, None)
                    val = getattr(src, field, None)
                    if (cur in (None, '', 0) or (field == 'contract_amount' and not cur)) and val:
                        setattr(keeper, field, val)
                keeper.save()

                merged.append({
                    'id': src.id,
                    'name': src.name,
                    'short_name': src.short_name,
                })
                src.delete()

        return Response({
            'ok': True,
            'keeper_id': keeper.id,
            'keeper_name': keeper.name,
            'merged': merged,
            'buildings_moved': buildings_moved,
            'clients_moved': clients_moved,
            'orders_moved': orders_moved,
            'estimates_moved': estimates_moved,
            'contracts_moved': contracts_moved,
            'payments_moved': payments_moved,
            'contacts_moved': contacts_moved,
            'comments_moved': comments_moved,
        })

    @action(detail=True, methods=['get'])
    def acts(self, request, pk=None):
        """Акты выполненных работ по УК/ТСЖ: фото актов из заявок её домов/клиентов."""
        company = self.get_object()
        from .models import OrderMedia

        media = OrderMedia.objects.filter(file_type='act').filter(
            Q(order__management_company=company) |
            Q(order__client__management_company=company) |
            Q(order__building__management_company_fk=company)
        ).select_related(
            'order', 'order__master__user', 'order__client',
        ).order_by('-uploaded_at')[:300]

        items = []
        for m in media:
            o = m.order
            file_url = ''
            try:
                if m.file:
                    file_url = request.build_absolute_uri(m.file.url)
            except Exception:
                file_url = ''
            items.append({
                'id': m.id,
                'order_id': m.order_id,
                'order_number': o.number if o else '',
                'address': o.address if o else '',
                'client_name': o.client.name if (o and o.client_id) else '',
                'master_name': (
                    (o.master.user.get_full_name() or o.master.user.username)
                    if (o and o.master_id) else ''
                ),
                'file': file_url,
                'notes': m.notes,
                'uploaded_at': m.uploaded_at.isoformat() if m.uploaded_at else None,
            })
        return Response(items)

    @action(detail=False, methods=['post'])
    def create_with_buildings(self, request):
        """
        Создать УК/ТСЖ сразу с домами, подъездами и квартирами.
        """
        company_data = request.data.get('company', {})
        buildings_data = request.data.get('buildings', [])

        serializer = ManagementCompanySerializer(data=company_data)
        serializer.is_valid(raise_exception=True)
        company = serializer.save()

        stats = {'buildings': 0, 'entrances': 0, 'clients': 0}
        for bld_data in buildings_data:
            entrances_list = bld_data.pop('entrances', [])
            bld_data['management_company_fk'] = company
            bld_data['management_company'] = company.name

            building, created = Building.objects.get_or_create(
                city=bld_data.get('city', 'Санкт-Петербург'),
                street_name=bld_data.get('street_name', ''),
                house_number=bld_data.get('house_number', ''),
                building_number=bld_data.get('building_number', ''),
                defaults={k: v for k, v in bld_data.items()
                          if k not in ['city', 'street_name', 'house_number', 'building_number']}
            )
            if not building.management_company_fk:
                building.management_company_fk = company
                building.management_company = company.name
                building.save()
            stats['buildings'] += 1

            for ent_data in entrances_list:
                create_clients = ent_data.pop('create_clients', False)
                ent_num = ent_data.get('number', 1)
                apt_from = ent_data.get('apartments_from', 0)
                apt_to = ent_data.get('apartments_to', 0)

                entrance, _ = BuildingEntrance.objects.get_or_create(
                    building=building, number=ent_num,
                    defaults={'apartment_from': apt_from, 'apartment_to': apt_to,
                              'apartments_count': max(0, apt_to - apt_from + 1)}
                )
                if apt_from and apt_to and (entrance.apartment_from != apt_from or entrance.apartment_to != apt_to):
                    entrance.apartment_from = apt_from
                    entrance.apartment_to = apt_to
                    entrance.apartments_count = apt_to - apt_from + 1
                    entrance.save()
                stats['entrances'] += 1

                if create_clients and apt_from and apt_to:
                    for apt_num in range(apt_from, apt_to + 1):
                        apt_str = str(apt_num)
                        # Создаём квартиру (объект)
                        apt_obj, _ = Apartment.objects.get_or_create(
                            building=building, number=apt_str,
                            defaults={'entrance': entrance}
                        )
                        if not apt_obj.entrance:
                            apt_obj.entrance = entrance
                            apt_obj.save(update_fields=['entrance'])
                        # Создаём клиента
                        Client.objects.get_or_create(
                            building=building, apartment=apt_str,
                            defaults={
                                'name': f'Квартира {apt_str}',
                                'address': f'г. {building.city}, {building.street_name}, д. {building.house_number}, кв. {apt_str}',
                                'management_company': company, 'entrance': entrance,
                                'apartment_obj': apt_obj,
                                'source': 'manual', 'erc_enabled': True,
                            }
                        )
                        stats['clients'] += 1

        return Response({'ok': True, 'company': ManagementCompanySerializer(company).data, 'stats': stats}, status=201)


class TariffViewSet(viewsets.ModelViewSet):
    """Тарифы на обслуживание"""
    queryset = Tariff.objects.all()
    serializer_class = TariffSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name']


class PaymentRecordViewSet(viewsets.ModelViewSet):
    """Внутренние платежи (не ЕРЦ)"""
    queryset = PaymentRecord.objects.select_related('client').all()
    serializer_class = PaymentRecordSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['client', 'payment_type', 'period']


class BewardDeviceViewSet(viewsets.ModelViewSet):
    """Справочник IP-адресов панелей Beward (умные домофоны)"""
    queryset = BewardDevice.objects.select_related('building', 'entrance').all()
    serializer_class = BewardDeviceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['building', 'entrance']
    search_fields = ['ip_address', 'address', 'region', 'notes']
    pagination_class = None  # все записи сразу (9555 шт.), фильтрация на фронте

    def get_queryset(self):
        return BewardDevice.objects.select_related('building', 'entrance').all()

    def check_permissions(self, request):
        # проверяем IsAuthenticated
        super().check_permissions(request)
        # чтение — всем авторизованным
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return
        # изменение — только уполномоченным ролям
        from rest_framework.exceptions import PermissionDenied
        allowed = ('admin', 'dispatcher', 'engineer', 'chief_engineer',
                   'tech_director', 'executive_director', 'general_director', 'supervisor')
        role = getattr(request.user.profile, 'role', None)
        if role not in allowed:
            raise PermissionDenied('Нет прав на изменение справочника Beward')

    @action(detail=False, methods=['get'])
    def export(self, request):
        """Экспорт объединённого справочника Beward + подъезды с IP в Excel."""
        import openpyxl, io
        from django.http import HttpResponse

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Beward + подъезды'

        # Заголовки
        headers = ['Источник', 'IP-адрес', 'Район', 'Адрес', 'Подъезд',
                   'Квартиры (с)', 'Квартиры (по)', 'Код доступа', 'Код программирования',
                   'Код открытия (доп.)', 'Дом (ID)', 'Подъезд (ID)', 'Примечания']
        ws.append(headers)

        # Стираем старые стили — жирный заголовок
        for col in range(1, len(headers) + 1):
            ws.cell(1, col).font = openpyxl.styles.Font(bold=True)

        # 1. Данные из BewardDevice
        for d in BewardDevice.objects.select_related('building', 'entrance').all():
            ws.append([
                'Beward',
                d.ip_address,
                d.region,
                d.address,
                d.entrance_number,
                '',  # apartment_range — текст, разберём ниже
                '',  # 
                d.access_code,
                d.programming_code,
                d.door_opening_code,
                str(d.building_id or ''),
                str(d.entrance_id or ''),
                d.apartment_range,  # пусть будет в примечаниях для Beward
            ])

        # 2. Подъезды с IP (из BuildingEntrance)
        from .models import BuildingEntrance as BldEntrance
        for e in BldEntrance.objects.select_related('building').exclude(ip_address=''):
            ws.append([
                'Подъезд дома',
                e.ip_address,
                e.building.district if e.building else '',
                str(e.building) if e.building else '',
                str(e.number),
                str(e.apartment_from) if e.apartment_from else '',
                str(e.apartment_to) if e.apartment_to else '',
                e.access_code or '',
                e.programming_code or '',
                '',
                str(e.building_id or ''),
                str(e.id),
                e.notes or '',
            ])

        # Автоширина колонок
        for col_cells in ws.columns:
            max_len = 0
            for cell in col_cells:
                if cell.value:
                    max_len = max(max_len, len(str(cell.value)))
            ws.column_dimensions[col_cells[0].column_letter].width = min(max_len + 2, 40)

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)

        response = HttpResponse(output.read(),
                                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename=beward_full_export.xlsx'
        return response


# ══════════════════════════════════════════════════════════════════
# Эндпоинты импорта из Excel
# ══════════════════════════════════════════════════════════════════

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_clients_excel_view(request):
    """
    Импорт базы клиентов из Excel-файла.
    Принимает multipart/form-data с полем 'file'.
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=status.HTTP_400_BAD_REQUEST)

        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith(('.xlsx', '.xls')):
            return Response({'success': False, 'error': 'Поддерживаются только файлы .xlsx'}, status=status.HTTP_400_BAD_REQUEST)

        from .import_service import import_clients_from_excel
        # Принимаем опциональный column_map для гибкого маппинга колонок
        column_map = None
        if 'column_map' in request.data:
            try:
                import json
                raw_map = request.data['column_map']
                if isinstance(raw_map, str):
                    column_map = json.loads(raw_map)
                else:
                    column_map = dict(raw_map)
                # Конвертируем ключи в int
                column_map = {k: int(v) for k, v in column_map.items() if v}
            except (ValueError, TypeError):
                column_map = None

        result = import_clients_from_excel(uploaded.read(), request.user, column_map)
        return Response(result)
    except Exception as e:
        return Response({
            'success': False,
            'error': f'Ошибка импорта: {str(e)}',
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_erc_excel_view(request):
    """
    Импорт данных ЕРЦ из Excel-файла (оборотная ведомость).
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=status.HTTP_400_BAD_REQUEST)

        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith(('.xlsx', '.xls')):
            return Response({'success': False, 'error': 'Поддерживаются только файлы .xlsx'}, status=status.HTTP_400_BAD_REQUEST)

        period_date = None
        period_str = request.data.get('period', '')
        if period_str:
            from datetime import datetime
            try:
                period_date = datetime.strptime(period_str, '%Y-%m-%d').date()
            except ValueError:
                return Response({'success': False, 'error': 'Формат периода: YYYY-MM-DD'}, status=status.HTTP_400_BAD_REQUEST)

        from .converters import auto_convert
        from .unified_importer import import_unified_csv
        import csv, io

        # Конвертируем Excel в унифицированные CSV-строки через автоопределение формата
        rows, format_name = auto_convert(uploaded.read(), period_date)

        if not rows:
            return Response({
                'success': False,
                'error': 'Не удалось определить формат файла или файл пуст',
            }, status=status.HTTP_400_BAD_REQUEST)

        # Создаём CSV в памяти из унифицированных строк
        from .converters import UNIFIED_FIELDS
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=UNIFIED_FIELDS, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)

        # Импортируем полученный CSV в БД
        csv_bytes = output.getvalue().encode('utf-8-sig')
        stats = import_unified_csv(csv_bytes, request.user)

        # Приводим ответ к формату, ожидаемому фронтендом
        result = {
            'success': True,
            'total': stats['total_rows'],
            'created': stats['erc_records_created'] + stats['clients_created'],
            'updated': stats['erc_records_updated'] + stats['clients_updated'],
            'errors': stats['errors'],
            'format': format_name,
            'details': {
                'payment_rows': stats['payment_rows'],
                'client_rows': stats['client_rows'],
                'buildings_created': stats['buildings_created'],
                'clients_created': stats['clients_created'],
                'clients_updated': stats['clients_updated'],
                'erc_accounts_created': stats['erc_accounts_created'],
                'erc_records_created': stats['erc_records_created'],
                'erc_records_updated': stats['erc_records_updated'],
                'skipped': stats['skipped'],
            },
        }

        return Response(result)
    except Exception as e:
        return Response({
            'success': False,
            'error': f'Ошибка импорта ЕРЦ: {str(e)}',
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_preview_view(request):
    """
    Предпросмотр Excel-файла (первые 10 строк).
    """
    if 'file' not in request.FILES:
        return Response({'success': False, 'error': 'Файл не прикреплён'}, status=status.HTTP_400_BAD_REQUEST)

    uploaded = request.FILES['file']
    if not uploaded.name.lower().endswith(('.xlsx', '.xls')):
        return Response({'success': False, 'error': 'Поддерживаются только файлы .xlsx'}, status=status.HTTP_400_BAD_REQUEST)

    from .import_service import preview_excel
    result = preview_excel(uploaded.read())
    return Response(result)


# ══════════════════════════════════════════════════════════════════
# Новые эндпоинты: Конвертация Excel → CSV + Унифицированный импорт
# ══════════════════════════════════════════════════════════════════

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def convert_excel_view(request):
    """
    Конвертирует загруженный Excel (любого формата: ТСЖ, ЕРЦ СПб, ЕРЦ ЛО, ...)
    в унифицированный CSV.
    
    Принимает:
      - file: .xlsx файл
      - period (опционально): дата периода YYYY-MM-DD для ЕРЦ
    
    Возвращает:
      - converted_rows: массив строк унифицированного CSV (первые 200 для предпросмотра)
      - total_rows: всего строк
      - format: определённый формат (tszh, erc_spb, erc_lo, ...)
      - csv_content: полный CSV как текст (для скачивания)
      - csv_filename: предлагаемое имя файла
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=status.HTTP_400_BAD_REQUEST)

        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith(('.xlsx', '.xls')):
            return Response({'success': False, 'error': 'Поддерживаются только файлы .xlsx'}, status=status.HTTP_400_BAD_REQUEST)

        # Период
        from datetime import datetime
        period_date = None
        period_str = request.data.get('period', '')
        if period_str:
            try:
                period_date = datetime.strptime(period_str, '%Y-%m-%d').date()
            except ValueError:
                return Response({'success': False, 'error': 'Формат периода: YYYY-MM-DD'}, status=status.HTTP_400_BAD_REQUEST)

        from .converters import auto_convert

        file_bytes = uploaded.read()
        rows, fmt = auto_convert(file_bytes, period_date)

        # Генерируем CSV
        import csv, io
        from .converters import UNIFIED_FIELDS

        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=UNIFIED_FIELDS, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)
        csv_content = buf.getvalue()

        basename = uploaded.name.rsplit('.', 1)[0]

        return Response({
            'success': True,
            'format': fmt,
            'total_rows': len(rows),
            'converted_preview': rows[:200],  # первые 200 для отображения
            'csv_content': csv_content,
            'csv_filename': f'{basename}.csv',
        })

    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': f'Ошибка конвертации: {str(e)}',
            'traceback': traceback.format_exc(),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_unified_view(request):
    """
    Импортирует унифицированный CSV в базу данных.
    
    Принимает:
      - file: .csv файл (унифицированный формат)
      - или csv_text: CSV-текст напрямую (если конвертировали только что)
    
    Возвращает статистику импорта.
    """
    try:
        csv_data = None
        csv_filename = 'data.csv'

        if 'file' in request.FILES:
            uploaded = request.FILES['file']
            csv_data = uploaded.read()
            csv_filename = uploaded.name
        elif 'csv_text' in request.data:
            csv_data = request.data['csv_text'].encode('utf-8')
        else:
            return Response({'success': False, 'error': 'Нет файла или csv_text'}, status=status.HTTP_400_BAD_REQUEST)

        from .unified_importer import import_unified_csv

        stats = import_unified_csv(csv_data, request.user, dry_run=False)

        return Response({
            'success': True,
            'file': csv_filename,
            'total_rows': stats['total_rows'],
            'client_rows': stats['client_rows'],
            'payment_rows': stats['payment_rows'],
            'buildings_created': stats['buildings_created'],
            'clients_created': stats['clients_created'],
            'clients_updated': stats['clients_updated'],
            'erc_accounts_created': stats['erc_accounts_created'],
            'erc_records_created': stats['erc_records_created'],
            'erc_records_updated': stats['erc_records_updated'],
            'skipped': stats['skipped'],
            'errors': stats['errors'],
        })

    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': f'Ошибка импорта: {str(e)}',
            'traceback': traceback.format_exc(),
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ══════════════════════════════════════════════════════════════════
# Универсальный импорт клиентов (CSV) — единый формат
# 14 полей клиента + 5 полей ЕРЦ (опционально)
# ══════════════════════════════════════════════════════════════════

UNIVERSAL_CLIENT_FIELDS = [
    'city', 'region', 'district', 'street_name', 'house_number',
    'building_number', 'apartment', 'entrance_number',
    'full_name', 'personal_account', 'phone', 'source', 'source_file',
    'period', 'balance_start', 'charged', 'paid', 'balance_end',
]

SAMPLE_CSV_CONTENT = """city,region,district,street_name,house_number,building_number,apartment,entrance_number,full_name,personal_account,phone,source,source_file,period,balance_start,charged,paid,balance_end
Коммунар,Ленинградская обл,Гатчинский р-н,Бумажников,2,,3,1,Небензя Эдуард Александрович,070000081442,,АО ЕИРЦ коммунар,05_ЕИРЦ Коммунар_май 2026.xlsx,2026-05-01,0,0,0,0
Коммунар,Ленинградская обл,Гатчинский р-н,Бумажников,2,,5,1,Смородинов Валентин Николаевич,070000081444,,АО ЕИРЦ коммунар,05_ЕИРЦ Коммунар_май 2026.xlsx,2026-05-01,0,0,0,0
Агалатово,Ленинградская обл,Всеволожский р-н,,144,1,34,1,Иванов Петр Сергеевич,050000123456,,"ТСЖ Агалатово",агалатово_май.xlsx,2026-05-01,1200.50,300,300,1200.50
Санкт-Петербург,Ленинградская обл,,Ленина,5,,1,1,Иванова Мария,120000012345,79111234567,ТСЖ Пример,example.xlsx,2026-06-01,500,250,250,500
Санкт-Петербург,Ленинградская обл,,Мира,10,корп.1,42,1,Сидоров Алексей,120000012346,79330001122,Жилкомсервис,example.xlsx,,0,0,0,0"""


@api_view(['GET'])
@permission_classes([AllowAny])
def download_sample_csv_view(request):
    """Скачать образец CSV для импорта клиентов (без авторизации)."""
    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = 'attachment; filename="clients_sample.csv"'
    response.write('\uFEFF')  # BOM для Excel
    response.write(SAMPLE_CSV_CONTENT)
    return response


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_clients_csv_view(request):
    """
    Единый импорт: клиенты + начисления ЕРЦ из одного CSV.

    Поля (19):
      city, region, district, street_name, house_number, building_number,
      apartment, entrance_number, full_name, personal_account, phone,
      source, source_file, period, balance_start, charged, paid, balance_end

    Уникальность клиента — по personal_account.
    Здание — по city + street_name + house_number.
    Если period заполнен — создаётся ErcBillingRecord.
    """
    try:
        csv_data = None
        if 'file' in request.FILES:
            csv_data = request.FILES['file'].read().decode('utf-8-sig')
        elif 'csv_text' in request.data:
            csv_data = request.data['csv_text']
        else:
            return Response({'success': False, 'error': 'Нет файла или csv_text'}, status=400)

        import csv as csv_mod, io
        reader = csv_mod.DictReader(io.StringIO(csv_data))
        rows = list(reader)

        if not rows:
            return Response({'success': False, 'error': 'CSV пустой'}, status=400)

        from .models import (
            Client as ClientModel, Building, ManagementCompany, BuildingEntrance,
            ErcAccount, ErcBillingRecord,
        )
        from datetime import datetime

        created_clients = 0
        updated_clients = 0
        created_buildings = 0
        created_entrances = 0
        created_erc = 0
        updated_erc = 0
        errors = []
        skipped_no_account = 0

        for i, row in enumerate(rows, 2):
            try:
                city = (row.get('city') or row.get('город') or '').strip()
                region = (row.get('region') or row.get('область') or '').strip()
                district = (row.get('district') or row.get('район') or '').strip()
                street_name = (row.get('street_name') or row.get('street') or row.get('улица') or '').strip()
                house_number = (row.get('house_number') or row.get('house') or row.get('дом') or '').strip()
                building_number = (row.get('building_number') or row.get('building') or row.get('корпус') or row.get('строение') or '').strip()
                apartment = (row.get('apartment') or row.get('квартира') or row.get('кв') or '').strip()
                entrance = (row.get('entrance_number') or row.get('entrance') or row.get('подъезд') or row.get('под') or '').strip()
                full_name = (row.get('full_name') or row.get('фио') or row.get('name') or '').strip()
                personal_account = (row.get('personal_account') or row.get('лицевой_счет') or row.get('лс') or row.get('account') or '').strip()
                phone = (row.get('phone') or row.get('телефон') or row.get('тел') or '').strip()
                source = (row.get('source') or row.get('источник') or row.get('ук') or row.get('management_company') or '').strip()
                source_file = (row.get('source_file') or row.get('файл') or '').strip()

                # --- ЕРЦ поля ---
                period_str = (row.get('period') or '').strip()
                balance_start = (row.get('balance_start') or '0').strip()
                charged = (row.get('charged') or '0').strip()
                paid = (row.get('paid') or '0').strip()
                balance_end = (row.get('balance_end') or '0').strip()

                # --- Пропуск мусора ---
                if not personal_account or len(personal_account) < 5:
                    skipped_no_account += 1
                    continue
                if not personal_account.isdigit():
                    skipped_no_account += 1
                    continue
                skip_words = ['лицевого', 'счета', 'лицевой', 'номер', 'счёт', 'полное', 'фио', 'account']
                if full_name.lower() in skip_words:
                    continue
                if not full_name:
                    full_name = 'Не определено'

                # --- Нормализация ---
                if not city:
                    city = 'Санкт-Петербург'
                import re as _re
                clean_street = _re.sub(r'^(ул\.?|улица)\s+', '', street_name, flags=_re.IGNORECASE).strip()

                # --- Адресная строка ---
                address_parts = [f'г. {city}']
                if region:
                    address_parts.append(region)
                if district:
                    address_parts.append(district)
                if clean_street:
                    address_parts.append(f'ул. {clean_street}')
                if house_number:
                    addr_house = f'д. {house_number}'
                    if building_number:
                        addr_house += f' корп. {building_number}'
                    address_parts.append(addr_house)
                if apartment:
                    address_parts.append(f'кв. {apartment}')
                full_address = ', '.join(address_parts)

                # --- Здание ---
                building = None
                if clean_street and house_number:
                    building = Building.objects.filter(
                        city__icontains=city,
                        street_name__icontains=clean_street,
                        house_number=house_number,
                    ).first()
                    if not building:
                        building = Building.objects.create(
                            city=city,
                            street_name=clean_street,
                            house_number=house_number,
                            building_number=building_number,
                        )
                        created_buildings += 1
                    elif not building.city:
                        building.city = city
                        building.save(update_fields=['city'])
                elif house_number:
                    # Деревня/посёлок без улицы
                    building = Building.objects.filter(
                        city__icontains=city,
                        street_name='',
                        house_number=house_number,
                    ).first()
                    if not building:
                        building = Building.objects.create(
                            city=city,
                            street_name='',
                            house_number=house_number,
                            building_number=building_number,
                        )
                        created_buildings += 1

                # --- Подъезд ---
                entrance_obj = None
                if building and entrance:
                    try:
                        ent_num = int(float(entrance))
                        entrance_obj, ent_created = BuildingEntrance.objects.get_or_create(
                            building=building, number=ent_num,
                            defaults={'apartments_count': 0}
                        )
                        if ent_created:
                            created_entrances += 1
                    except (ValueError, TypeError):
                        pass

                # --- УК ---
                mc_obj = None
                if source:
                    mc_obj, _ = ManagementCompany.objects.get_or_create(name=source)
                    if building and mc_obj and not building.management_company_fk:
                        building.management_company_fk = mc_obj
                        building.save(update_fields=['management_company_fk'])

                # --- Клиент (КЛЮЧ = personal_account) ---
                existing = ClientModel.objects.filter(personal_account_number=personal_account).first()

                if existing:
                    if building and not existing.building:
                        existing.building = building
                    if entrance_obj and not existing.entrance:
                        existing.entrance = entrance_obj
                    if not existing.address or existing.address == 'г. , д. ':
                        existing.address = full_address
                    if phone and not existing.phone:
                        existing.phone = phone
                    if full_name and existing.name == 'Не определено':
                        existing.name = full_name
                    existing.save()
                    updated_clients += 1
                else:
                    ClientModel.objects.create(
                        name=full_name,
                        phone=phone,
                        address=full_address,
                        building=building,
                        entrance=entrance_obj,
                        apartment=apartment,
                        management_company=mc_obj,
                        personal_account_number=personal_account,
                        source='erc' if 'ерц' in (source + source_file).lower() else 'manual',
                    )
                    created_clients += 1

                # --- ЕРЦ начисление (если есть period) ---
                if period_str:
                    try:
                        period_date = datetime.strptime(period_str, '%Y-%m-%d').date()
                        if period_date.day != 1:
                            period_date = period_date.replace(day=1)

                        erc_account, _ = ErcAccount.objects.get_or_create(
                            account_number=personal_account,
                            defaults={'full_name': full_name, 'address': full_address}
                        )

                        billing, billing_created = ErcBillingRecord.objects.update_or_create(
                            account=erc_account,
                            period=period_date,
                            defaults={
                                'balance_start': float(balance_start) if balance_start else 0,
                                'charged': float(charged) if charged else 0,
                                'paid': float(paid) if paid else 0,
                                'balance_end': float(balance_end) if balance_end else 0,
                            }
                        )
                        if billing_created:
                            created_erc += 1
                        else:
                            updated_erc += 1
                    except Exception:
                        pass  # не фатально

            except Exception as e:
                errors.append(f'Строка {i}: {str(e)}')

        import logging
        logging.warning(
            f'[IMPORT] rows={len(rows)} clients: +{created_clients} ~{updated_clients} '
            f'skip={skipped_no_account} bld={created_buildings} entr={created_entrances} '
            f'erc: +{created_erc} ~{updated_erc}'
        )

        return Response({
            'success': True,
            'total_rows': len(rows),
            'clients_created': created_clients,
            'clients_updated': updated_clients,
            'skipped_no_account': skipped_no_account,
            'buildings_created': created_buildings,
            'entrances_created': created_entrances,
            'erc_billing_created': created_erc,
            'erc_billing_updated': updated_erc,
            'errors': errors[:20],
        })

    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': str(e),
            'traceback': traceback.format_exc(),
        }, status=500)


# ══════════════════════════════════════════════════════════════════
# Прямой импорт XLSX с Dadata (все форматы ЕРЦ)
# ══════════════════════════════════════════════════════════════════

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_xlsx_preview_view(request):
    """
    Предпросмотр XLSX: возвращает первые 20 строк в унифицированном формате БЕЗ импорта в базу.
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=400)
        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith('.xlsx'):
            return Response({'success': False, 'error': 'Только .xlsx'}, status=400)

        import tempfile, os
        from openpyxl import load_workbook
        from .xlsx_importer import _detect_format, _extract_row, _find_data_start
        from .dadata_service import normalize_address

        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name

        wb = load_workbook(tmp_path, data_only=True)
        ws = wb.active
        fmt = _detect_format(ws)
        data_start = _find_data_start(ws, fmt)
        preview = []

        for r in range(data_start, min(data_start + 20, ws.max_row + 1)):
            row_data = _extract_row(ws, r, fmt)
            if not row_data:
                continue

            personal_account = row_data.get('personal_account', '')
            name = row_data.get('name', '')
            raw_address = row_data.get('raw_address', '')

            if not personal_account or len(personal_account) < 5 or not personal_account.isdigit():
                continue
            skip_words = ['лицевого', 'счета', 'лицевой', 'номер', 'фамилия', 'фио']
            if any(w in name.lower() for w in skip_words):
                continue

            # Парсим адрес как при импорте
            pre_city = row_data.get('_city', '')
            pre_street = row_data.get('_street_name', '')
            pre_house = row_data.get('_house_number', '')
            pre_apt = row_data.get('_apartment', '')
            pre_district = row_data.get('_district', '')
            pre_region = row_data.get('_region', '')

            if pre_city or pre_house:
                city = pre_city or 'Санкт-Петербург'
                region_str = pre_region
                district = pre_district
                street_name = pre_street
                house_number = pre_house
                apartment = pre_apt
            else:
                addr = normalize_address(raw_address) if raw_address else {'success': False}
                city = addr.get('city', '') or 'Санкт-Петербург'
                region_str = addr.get('region', '')
                district = addr.get('district', '')
                street_name = addr.get('street_name', '')
                house_number = addr.get('house_number', '')
                apartment = row_data.get('apartment', '') or addr.get('apartment', '')

            preview.append({
                'л/с': personal_account,
                'ФИО': name,
                'регион': region_str,
                'район': district,
                'город': city,
                'улица': street_name,
                'дом': house_number,
                'квартира': apartment,
                'подъезд': row_data.get('entrance', '1') or '1',
                'сальдо': row_data.get('balance_start', 0),
                'начислено': row_data.get('charged', 0),
                'оплачено': row_data.get('paid', 0),
                '_raw': raw_address[:100],
            })

        os.unlink(tmp_path)
        return Response({'success': True, 'format': fmt, 'preview': preview, 'preview_count': len(preview)})
    except Exception as e:
        import traceback
        return Response({'success': False, 'error': str(e), 'traceback': traceback.format_exc()}, status=500)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_xlsx_direct_view(request):
    """
    Прямой импорт XLSX-файлов ЕРЦ с нормализацией адресов через Dadata.
    Поддерживает: Коммунар, СПб, Агалатово, ЛО, Красное Село, Стр.6-3, ТСЖ Битрикс.

    Принимает multipart: file (.xlsx), опционально background=1 (фоновая задача)
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=400)

        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith('.xlsx'):
            return Response({'success': False, 'error': 'Только .xlsx'}, status=400)

        import tempfile, os
        from .xlsx_importer import import_xlsx_file

        # Сохраняем во временный файл
        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name

        period_str = request.data.get('period', '')
        from datetime import datetime
        period_date = None
        if period_str:
            period_date = datetime.strptime(period_str, '%Y-%m-%d').date()

        source_filename = uploaded.name
        background = str(request.data.get('background', '')).lower() in ('1', 'true', 'yes')

        if background:
            # Тяжёлый импорт (ЕРЦ СПб ~10 мин) — в фоне, фронт опрашивает /import/jobs/<id>/
            from . import import_jobs
            holder = {}

            def _run():
                jid = holder.get('job_id')

                def _progress(processed, total, stats):
                    if not jid:
                        return
                    pct = int(processed * 100 / total) if total else 0
                    import_jobs.update_job(
                        jid, progress=pct,
                        message=f'Обработано {processed} из {total} строк',
                        partial={'clients_created': stats.get('clients_created', 0),
                                 'clients_updated': stats.get('clients_updated', 0)},
                    )
                return import_xlsx_file(tmp_path, source_filename=source_filename,
                                        period_date=period_date, progress_cb=_progress)

            def _cleanup():
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

            job_id = import_jobs.start_job(_run, title=f'Импорт {source_filename}', cleanup=_cleanup)
            holder['job_id'] = job_id
            return Response({'background': True, 'job_id': job_id})

        try:
            stats = import_xlsx_file(tmp_path, source_filename=source_filename, period_date=period_date)
        finally:
            os.unlink(tmp_path)

        return Response({
            'success': True,
            **stats,
        })

    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': str(e),
            'traceback': traceback.format_exc(),
        }, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def import_job_status_view(request, job_id):
    """Статус фоновой задачи импорта: /api/import/jobs/<job_id>/"""
    from . import import_jobs
    job = import_jobs.get_job(job_id)
    if not job:
        return Response({'error': 'Задача не найдена'}, status=404)
    return Response(import_jobs.serialize_job(job))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_erc_update_view(request):
    """
    Обновление ЕРЦ: обновляет ТОЛЬКО начисления по номеру лицевого счёта.
    Не создаёт клиентов, не парсит адреса. 
    Принимает: file (.xlsx) + period (YYYY-MM-DD)
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=400)
        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith('.xlsx'):
            return Response({'success': False, 'error': 'Только .xlsx'}, status=400)

        import tempfile, os
        from .xlsx_importer import import_erc_update_only

        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name

        try:
            period_str = request.data.get('period', '')
            from datetime import datetime
            period_date = None
            if period_str:
                period_date = datetime.strptime(period_str, '%Y-%m-%d').date()

            stats = import_erc_update_only(tmp_path, period_date=period_date)
        finally:
            os.unlink(tmp_path)

        return Response({
            'success': True,
            **stats,
        })
    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': str(e),
            'traceback': traceback.format_exc(),
        }, status=500)


# ══════════════════════════════════════════════════════════════════
# Импорт справочника Beward (IP-адреса и коды)
# ══════════════════════════════════════════════════════════════════

# Служебные слова типов улиц — выкидываются при сравнении названий
_BEWARD_STREET_TYPE_WORDS = {
    'ул', 'улица', 'улиц', 'пр', 'просп', 'проспект', 'пркт', 'прт',
    'ш', 'шоссе', 'б', 'бр', 'бульвар', 'наб', 'набережная', 'пер', 'переулок',
    'пл', 'площадь', 'аллея', 'дор', 'дорога', 'проезд', 'туп', 'тупик',
    'мкр', 'микрорайон', 'кв', 'квартал', 'тер', 'территория',
    'лит', 'литера', 'корп', 'корпус', 'стр', 'строение',
    'д', 'дом', 'г', 'гор', 'город', 'п', 'пос', 'поселок', 'рп', 'снт', 'днп',
}
_BEWARD_STREET_MARKERS = {
    'ул', 'улица', 'улиц', 'пр', 'просп', 'проспект', 'пркт', 'прт',
    'ш', 'шоссе', 'б', 'бр', 'бульвар', 'наб', 'набережная', 'пер', 'переулок',
    'пл', 'площадь', 'аллея', 'дор', 'дорога', 'проезд', 'туп', 'тупик',
}
_BEWARD_HOUSE_MARKERS = {'лит', 'литера', 'корп', 'корпус', 'стр', 'строение', 'дом', 'д', 'кв', 'квартира'}
_BEWARD_CITY_WORDS = {'санкт-петербург', 'спб', 'россия', 'ленинградская', 'область'}


def _beward_street_core(value):
    """Нормализует название улицы: убирает тип (ул./проспект), скобки, пунктуацию, регистр."""
    import re as _re
    text = (value or '').lower().replace('ё', 'е')
    text = _re.sub(r'\([^)]*\)', ' ', text)          # «Гусарская (Пушкин)» → «гусарская»
    text = _re.sub(r'[^0-9a-zа-я\s\-]', ' ', text)
    words = [w.strip('-') for w in text.split()]
    words = [w for w in words if w and w not in _BEWARD_STREET_TYPE_WORDS]
    return ' '.join(words)


def _beward_similarity(a, b):
    """Похожесть двух нормализованных названий улиц: 0…1."""
    import difflib
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    wa, wb = set(a.split()), set(b.split())
    if wa and wb and (wa <= wb or wb <= wa):
        return 0.95
    return difflib.SequenceMatcher(None, a, b).ratio()


def _parse_beward_address(address):
    """
    Разбирает адрес из файла Beward.
    «Санкт-Петербург, город Пушкин, Гусарская улица, дом 37, литера А»
    → {'house': '37', 'korp': '', 'liter': 'А', 'street': 'гусарская', 'city_hint': 'пушкин'}
    """
    import re as _re
    addr = _re.sub(r'\s+', ' ', address or '').strip()
    low = addr.lower().replace('ё', 'е')

    house = ''
    m = _re.search(r'(?:дом|д)\s*[.\s]{0,3}\s*(\d+(?:\s*/\s*\d+)?(?:[а-яa-z])?)(?![0-9а-яa-z])', low)
    if m:
        house = m.group(1).replace(' ', '')
    if not house:  # формат без «дом»: «Колпинское шоссе, 63»
        for part in reversed([p.strip() for p in addr.split(',') if p.strip()]):
            if _re.fullmatch(r'\d+(?:/\d+)?[а-яa-z]?', part.lower()):
                house = part.lower()
                break

    korp = ''
    mk = _re.search(r'корп\w*\.?\s*(\d+)', low)
    if mk:
        korp = mk.group(1)

    liter = ''
    ml = _re.search(r'литер\w*\.?\s*([а-яa-z])(?![а-яa-z])', low)
    if ml:
        liter = ml.group(1).upper()

    parts = [p.strip() for p in addr.split(',') if p.strip()]
    street_raw = ''
    # 1) часть, в которой есть слово-тип улицы («ул», «проспект», «переулок»…)
    for part in reversed(parts):
        # отрезаем хвост «дом 7» / «д. 7», если улица и дом в одном элементе
        cut = _re.split(r'\b(?:дом|д)\s*\.?\s*\d', part, maxsplit=1, flags=_re.IGNORECASE)[0].strip()
        tokens = _re.sub(r'[^0-9a-zа-я\s\-]', ' ', cut.lower().replace('ё', 'е')).split()
        if any(t in _BEWARD_HOUSE_MARKERS for t in tokens):
            continue
        if any(t in _BEWARD_STREET_MARKERS for t in tokens):
            street_raw = cut
            break
    # 2) иначе — последняя часть без цифр, не город/район/литера
    if not street_raw:
        for part in reversed(parts):
            pl = part.lower().replace('ё', 'е')
            tokens = _re.sub(r'[^0-9a-zа-я\s\-]', ' ', pl).split()
            if _re.search(r'\d', part) or pl in _BEWARD_CITY_WORDS:
                continue
            if any(t in _BEWARD_HOUSE_MARKERS for t in tokens):
                continue
            if pl.startswith(('город', 'поселок', 'посёлок', 'район', 'р-н')):
                continue
            street_raw = part
            break

    city_hint = ''
    mc = _re.search(r'(?:город|поселок|посёлок|пгт|деревня|село|станица)\s+([А-ЯЁA-Z][\w\-]+)', addr)
    if mc:
        city_hint = mc.group(1).lower().replace('ё', 'е')

    return {
        'house': house,
        'korp': korp,
        'liter': liter,
        'street': _beward_street_core(street_raw),
        'street_raw': street_raw,
        'city_hint': city_hint,
    }


def _beward_building_index():
    """Индекс домов по номеру дома — чтобы не делать запрос на каждую строку."""
    index = {}
    for b in Building.objects.all().only(
        'id', 'city', 'district', 'street_name', 'house_number', 'building_number'
    ).iterator():
        key = (b.house_number or '').strip().lower()
        if key:
            index.setdefault(key, []).append(b)
    return index


def _find_building_for_beward(address: str, ent_num=None, index=None):
    """
    Ищет Building по адресу из файла Beward.
    Возвращает (building, entrance_obj) или (None, None).
    Сравнение устойчиво к порядку слов: «Александровская ул.» == «ул. Александровская».
    """
    import re as _re
    if not address:
        return None, None

    parsed = _parse_beward_address(address)
    house = parsed['house']
    if not house:
        return None, None

    if index is None:
        index = _beward_building_index()

    candidates = list(index.get(house) or [])
    if not candidates and '/' in house:
        candidates = list(index.get(house.split('/')[0]) or [])
    if not candidates:
        m = _re.match(r'^(\d+)([а-яa-z])$', house)
        if m:  # 66а → 66 (в базе литера может быть в building_number)
            candidates = list(index.get(m.group(1)) or [])
    if not candidates:
        return None, None

    # Если в адресе указан корпус, а в базе у этого дома есть корпуса — нужен именно он
    if parsed['korp']:
        numbered = [c for c in candidates if (c.building_number or '').strip()]
        if numbered and not any((c.building_number or '').strip() == parsed['korp'] for c in numbered):
            return None, None

    best, best_score, best_base = None, 0.0, 0.0
    for b in candidates:
        base = _beward_similarity(parsed['street'], _beward_street_core(b.street_name))
        score = base
        bnum = (b.building_number or '').strip().upper()
        if parsed['korp'] and bnum == parsed['korp']:
            score += 0.2
        elif parsed['liter'] and bnum == parsed['liter']:
            score += 0.2
        if parsed['city_hint']:
            haystack = f'{b.city} {b.district} {b.street_name}'.lower().replace('ё', 'е')
            if parsed['city_hint'] in haystack:
                score += 0.1
        if score > best_score:
            best, best_score, best_base = b, score, base
        elif best is not None and abs(score - best_score) < 1e-9 and \
                (best.building_number or '').strip() and not (b.building_number or '').strip():
            best, best_base = b, base  # при равном сходстве предпочитаем дом без корпуса/литеры

    # Названия улиц должны совпадать сами по себе: бонусы за корпус/город только для выбора
    if best is None or best_base < 0.75:
        # в деревнях улица в базе пустая — берём дом, если он единственный
        if len(candidates) == 1 and not (candidates[0].street_name or '').strip() and not parsed['street']:
            best = candidates[0]
        else:
            return None, None

    entrance_obj = None
    if ent_num:
        try:
            entrance_obj = best.entrances.filter(number=int(ent_num)).first()
        except (ValueError, TypeError):
            pass

    return best, entrance_obj


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_beward_ip_view(request):
    """
    Импорт справочника IP-адресов Beward из Excel.
    Формат: Район | Адрес | Подъезд | IP панели
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=400)

        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith(('.xlsx', '.xls')):
            return Response({'success': False, 'error': 'Поддерживаются .xlsx/.xls'}, status=400)

        import openpyxl, re, tempfile, os

        # Сохраняем во временный файл (openpyxl требует путь к файлу)
        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name

        try:
            wb = openpyxl.load_workbook(tmp_path, data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(min_row=2, values_only=True))
        finally:
            os.unlink(tmp_path)

        created, skipped, with_building = 0, 0, 0
        building_index = _beward_building_index()

        for row in rows:
            region = str(row[0]).strip() if row[0] else ''
            address = str(row[1]).strip() if row[1] else ''
            entrance_raw = str(row[2]).strip() if row[2] else ''
            ip_addr = str(row[3]).strip() if row[3] else ''

            if not ip_addr or not address:
                skipped += 1
                continue

            ent_num = ''
            try:
                ent_num = str(int(float(entrance_raw)))
            except (ValueError, TypeError):
                ent_num = entrance_raw

            # Находим Building через общий парсер
            building, entrance_obj = _find_building_for_beward(address, ent_num, index=building_index)

            ip_defaults = {
                'region': region,
                'address': address,
                'entrance_number': ent_num,
            }
            if building:
                ip_defaults['building'] = building
                if entrance_obj:
                    ip_defaults['entrance'] = entrance_obj

            BewardDevice.objects.update_or_create(
                ip_address=ip_addr,
                defaults=ip_defaults,
            )
            if building:
                with_building += 1
            created += 1

        return Response({
            'success': True,
            'total_rows': len(rows),
            'created': created,
            'updated': 0,
            'skipped': skipped,
            'with_building': with_building,
            'message': f'Импортировано {created} IP-адресов, {with_building} привязано к домам, пропущено {skipped}',
        })

    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': f'Ошибка: {str(e)}',
            'traceback': traceback.format_exc(),
        }, status=500)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_beward_codes_view(request):
    """
    Импорт кодов доступа Beward из Excel (второй файл).
    Колонки: № п/п | Дата выдачи | Район | АДРЕС | № под. | Нумерация квартир |
             Код доступа | IP | код для программирования ключей | примечание
    
    Данные записываются в BuildingEntrance (коды) и BewardDevice (IP + коды).
    """
    try:
        if 'file' not in request.FILES:
            return Response({'success': False, 'error': 'Файл не прикреплён'}, status=400)

        uploaded = request.FILES['file']
        if not uploaded.name.lower().endswith(('.xlsx', '.xls')):
            return Response({'success': False, 'error': 'Поддерживаются только .xlsx'}, status=400)

        import openpyxl, re, tempfile, os
        from .models import Building, BuildingEntrance

        # Сохраняем во временный файл (openpyxl требует путь к файлу)
        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name
        try:
            wb = openpyxl.load_workbook(tmp_path, data_only=True)
            ws = wb.active
            all_rows = list(ws.iter_rows(values_only=True))
        finally:
            os.unlink(tmp_path)

        # Шапка может быть не в первой строке — ищем строку со словом «АДРЕС»
        header_idx = 0
        for i, row in enumerate(all_rows[:15]):
            joined = ' '.join(str(c) for c in row if c).lower()
            if 'адрес' in joined:
                header_idx = i
                break
        rows = all_rows[header_idx + 1:]

        stats = {
            'total_rows': len(rows),
            'entrances_created': 0,
            'entrances_updated': 0,
            'devices_updated': 0,
            'no_building': 0,
            'skipped': 0,
            'junk': 0,
            'errors': [],
            'unmatched': [],
        }
        ip_re = re.compile(r'^\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?$')
        building_index = _beward_building_index()

        for row_idx, row in enumerate(rows, start=header_idx + 2):
          try:
            region = str(row[2]).strip() if len(row) > 2 and row[2] else ''
            address = str(row[3]).strip() if len(row) > 3 and row[3] else ''
            entrance_raw = str(row[4]).strip() if len(row) > 4 and row[4] else ''
            apartment_range = str(row[5]).strip() if len(row) > 5 and row[5] else ''
            access_code = str(row[6]).strip() if len(row) > 6 and row[6] else ''
            ip_addr = str(row[7]).strip() if len(row) > 7 and row[7] else ''
            programming_code = str(row[8]).strip() if len(row) > 8 and row[8] else ''
            notes = str(row[9]).strip() if len(row) > 9 and row[9] else ''
            date_issued = row[1] if len(row) > 1 else None

            if not address:
                stats['skipped'] += 1
                continue

            # Отсекаем «мусорные» строки: заголовки, итоги, даты вместо адреса
            parsed = _parse_beward_address(address)
            if not parsed['house']:
                stats['junk'] += 1
                continue
            if not ip_re.match(ip_addr or ''):
                ip_addr = ''
            if not ip_addr and not access_code and not programming_code:
                stats['junk'] += 1
                continue

            # Парсим номер подъезда
            ent_num = None
            try:
                ent_num = int(float(entrance_raw))
            except (ValueError, TypeError):
                pass
            if ent_num is None:
                m = re.search(r'\d+', str(entrance_raw))
                if m:
                    ent_num = int(m.group(0))

            # Находим Building через общий парсер
            building, entrance_obj = _find_building_for_beward(address, ent_num, index=building_index)
            if not building and len(stats['unmatched']) < 20:
                stats['unmatched'].append(address)

            # Создаём/обновляем BuildingEntrance
            entrance = None
            if building and ent_num:
                entrance, created = BuildingEntrance.objects.get_or_create(
                    building=building,
                    number=ent_num,
                    defaults={'apartments_count': 0}
                )
                entrance.ip_address = ip_addr or entrance.ip_address
                entrance.access_code = access_code or entrance.access_code
                entrance.programming_code = programming_code or entrance.programming_code
                if apartment_range and '-' in apartment_range:
                    try:
                        p = apartment_range.split('-')
                        entrance.apartment_from = int(p[0].strip())
                        entrance.apartment_to = int(p[-1].strip())
                        entrance.apartments_count = entrance.apartment_to - entrance.apartment_from + 1
                    except (ValueError, IndexError):
                        pass
                if notes and notes not in (entrance.notes or ''):
                    entrance.notes = ((entrance.notes or '') + '\n' + notes).strip()
                entrance.save()
                if created:
                    stats['entrances_created'] += 1
                else:
                    stats['entrances_updated'] += 1
            elif ent_num:
                stats['no_building'] += 1

            # Обновляем BewardDevice
            if ip_addr:
                dt = None
                if date_issued and hasattr(date_issued, 'strftime'):
                    dt = timezone.make_aware(
                        date_issued.replace(tzinfo=None),
                        timezone.get_current_timezone()
                    ) if date_issued and date_issued.tzinfo is None else date_issued

                device_defaults = {
                    'region': region,
                    'address': address,
                    'entrance_number': str(ent_num) if ent_num else entrance_raw,
                    'access_code': access_code,
                    'programming_code': programming_code,
                    'apartment_range': apartment_range,
                    'date_issued': dt,
                    'notes': (notes or '')[:1000],
                }
                if building:  # привязку не сбрасываем, если дом не найден в этот раз
                    device_defaults['building'] = building
                    if entrance:
                        device_defaults['entrance'] = entrance

                BewardDevice.objects.update_or_create(
                    ip_address=ip_addr,
                    defaults=device_defaults,
                )
                stats['devices_updated'] += 1
          except Exception as row_err:  # одна битая строка не должна ломать весь импорт
            stats['skipped'] += 1
            if len(stats['errors']) < 20:
                stats['errors'].append(f'Строка {row_idx}: {row_err}')

        return Response({
            'success': True,
            **stats,
            'message': f'Подъездов: +{stats["entrances_created"]} обновлено {stats["entrances_updated"]}, '
                       f'устройств дополнено: {stats["devices_updated"]}, '
                       f'не найдено домов: {stats["no_building"]}, '
                       f'мусорных строк: {stats["junk"]}, пропущено: {stats["skipped"]}',
        })

    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': f'Ошибка: {str(e)}',
            'traceback': traceback.format_exc(),
        }, status=500)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def import_beward_relink_view(request):
    """
    Перепривязка уже импортированных устройств Beward к домам и подъездам.
    Нужна, если файл импортировался, но адреса не сопоставились и коды не видны в заявках.
    Ничего не удаляет — только проставляет связи дом/подъезд и коды подъездов.
    """
    import re as _re
    try:
        from .models import BuildingEntrance

        index = _beward_building_index()
        stats = {
            'total': 0,
            'linked': 0,
            'already': 0,
            'unmatched': 0,
            'entrances_created': 0,
            'entrances_updated': 0,
            'samples': [],
        }

        for dev in BewardDevice.objects.all().iterator():
            stats['total'] += 1
            address = (dev.address or '').strip()
            parsed = _parse_beward_address(address)
            if not parsed['house']:
                stats['unmatched'] += 1
                if address and len(stats['samples']) < 20:
                    stats['samples'].append(address)
                continue

            building, _entrance = _find_building_for_beward(address, None, index=index)
            if not building:
                stats['unmatched'] += 1
                if len(stats['samples']) < 20:
                    stats['samples'].append(address)
                continue

            changed = []
            if dev.building_id != building.id:
                dev.building = building
                changed.append('building')

            number = None
            try:
                number = int(float(str(dev.entrance_number).replace(',', '.')))
            except (ValueError, TypeError):
                mm = _re.search(r'\d+', str(dev.entrance_number or ''))
                if mm:
                    number = int(mm.group(0))

            if number:
                entrance_obj, created = BuildingEntrance.objects.get_or_create(
                    building=building,
                    number=number,
                    defaults={'apartments_count': 0},
                )
                touched = created
                if dev.ip_address and entrance_obj.ip_address != dev.ip_address:
                    entrance_obj.ip_address = dev.ip_address
                    touched = True
                if dev.access_code and entrance_obj.access_code != dev.access_code:
                    entrance_obj.access_code = dev.access_code
                    touched = True
                if dev.programming_code and entrance_obj.programming_code != dev.programming_code:
                    entrance_obj.programming_code = dev.programming_code
                    touched = True
                rng = (dev.apartment_range or '').strip()
                if rng and '-' in rng:
                    try:
                        a = int(rng.split('-')[0].strip())
                        b = int(rng.split('-')[-1].strip())
                        if not entrance_obj.apartment_from:
                            entrance_obj.apartment_from = a
                            touched = True
                        if not entrance_obj.apartment_to:
                            entrance_obj.apartment_to = b
                            touched = True
                        if not entrance_obj.apartments_count:
                            entrance_obj.apartments_count = max(0, entrance_obj.apartment_to - entrance_obj.apartment_from + 1)
                            touched = True
                    except (ValueError, TypeError):
                        pass
                if touched:
                    entrance_obj.save()
                if created:
                    stats['entrances_created'] += 1
                elif touched:
                    stats['entrances_updated'] += 1
                if dev.entrance_id != entrance_obj.id:
                    dev.entrance = entrance_obj
                    changed.append('entrance')

            if changed:
                dev.save(update_fields=changed + ['updated_at'])
                stats['linked'] += 1
            else:
                stats['already'] += 1

        return Response({
            'success': True,
            **stats,
            'message': f'Устройств: {stats["total"]}, привязано: {stats["linked"]}, '
                       f'уже были привязаны: {stats["already"]}, не найдено домов: {stats["unmatched"]}, '
                       f'подъездов создано: {stats["entrances_created"]}, обновлено: {stats["entrances_updated"]}',
        })

    except Exception as e:
        import traceback
        return Response({
            'success': False,
            'error': f'Ошибка: {str(e)}',
            'traceback': traceback.format_exc(),
        }, status=500)


# ══════════════════════════════════════════════════════════════════
# Системная статистика, экспорт, очистка
# ══════════════════════════════════════════════════════════════════

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def erc_report_summary_view(request):
    """
    Отчёт ЕРЦ: агрегация начислений и оплат по месяцам.
    Возвращает:
      - months: список { period, charged_total, paid_total, records_count, paid_percent }
      - totals: { charged_total, paid_total, balance_start, balance_end }
    """
    from django.db.models import Sum, Count
    from datetime import date

    records = ErcBillingRecord.objects.values('period').annotate(
        charged_total=Sum('charged'),
        paid_total=Sum('paid'),
        balance_start_total=Sum('balance_start'),
        balance_end_total=Sum('balance_end'),
        records_count=Count('id'),
    ).order_by('-period')

    months = []
    for r in records[:24]:  # последние 24 месяца
        ch = float(r['charged_total'] or 0)
        pd = float(r['paid_total'] or 0)
        months.append({
            'period': r['period'].strftime('%Y-%m-%d') if r['period'] else '',
            'period_label': r['period'].strftime('%B %Y') if r['period'] else '',
            'charged_total': round(ch, 2),
            'paid_total': round(pd, 2),
            'balance_start_total': round(float(r['balance_start_total'] or 0), 2),
            'balance_end_total': round(float(r['balance_end_total'] or 0), 2),
            'records_count': r['records_count'],
            'paid_percent': round(pd / ch * 100, 1) if ch > 0 else 0,
        })

    # Итоги за всё время
    agg = ErcBillingRecord.objects.aggregate(
        total_charged=Sum('charged'),
        total_paid=Sum('paid'),
        total_balance_start=Sum('balance_start'),
        total_balance_end=Sum('balance_end'),
        total_records=Count('id'),
    )

    ch_all = float(agg['total_charged'] or 0)
    pd_all = float(agg['total_paid'] or 0)

    return Response({
        'months': months,
        'totals': {
            'charged_total': round(ch_all, 2),
            'paid_total': round(pd_all, 2),
            'balance_start_total': round(float(agg['total_balance_start'] or 0), 2),
            'balance_end_total': round(float(agg['total_balance_end'] or 0), 2),
            'records_count': agg['total_records'],
            'paid_percent': round(pd_all / ch_all * 100, 1) if ch_all > 0 else 0,
        },
        'accounts_count': ErcAccount.objects.count(),
        'clients_with_erc': Client.objects.filter(personal_account_number__isnull=False).exclude(personal_account_number='').count(),
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def system_stats_view(request):
    """Возвращает статистику системы: место на диске, размер медиафайлов."""
    import os, shutil
    from django.conf import settings as django_settings

    result = {
        'disk_total_gb': 0,
        'disk_used_gb': 0,
        'disk_free_gb': 0,
        'media_count': 0,
        'media_size_mb': 0,
        'media_path': '',
        'db_size_mb': 0,
    }

    # Место на диске
    try:
        media_root = getattr(django_settings, 'MEDIA_ROOT', '/app/media')
        stat = shutil.disk_usage(os.path.dirname(str(media_root)) if media_root else '/')
        result['disk_total_gb'] = round(stat.total / (1024**3), 1)
        result['disk_used_gb'] = round(stat.used / (1024**3), 1)
        result['disk_free_gb'] = round(stat.free / (1024**3), 1)
        result['media_path'] = str(media_root)
    except Exception:
        pass

    # Размер медиафайлов
    from .models import OrderMedia
    result['media_count'] = OrderMedia.objects.count()
    try:
        total_size = 0
        for m in OrderMedia.objects.all():
            try:
                total_size += m.file.size
            except Exception:
                pass
        result['media_size_mb'] = round(total_size / (1024**2), 1)
    except Exception:
        pass

    # Размер БД (приблизительно)
    try:
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_database_size(current_database())")
            db_size = cursor.fetchone()[0]
            result['db_size_mb'] = round(db_size / (1024**2), 1)
    except Exception:
        pass

    return Response(result)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def export_clients_excel_view(request):
    """Экспорт всех клиентов в Excel-файл."""
    import openpyxl, io
    from .models import Client

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Клиенты"

    # Заголовки
    headers = ['ID', 'ФИО', 'Телефон', 'Email', 'Адрес', 'Л/счет', '№ парадной', 'УК/ТСЖ',
               'Район (мун.)', 'Источник', 'Дата добавления', 'Примечания']
    for col, h in enumerate(headers, 1):
        ws.cell(row=1, column=col, value=h)

    # Маппинг source на читаемые названия
    source_labels = {'manual': 'Ручной ввод', 'excel_import': 'Импорт (ТСЖ/УК)', 'erc': 'ЕРЦ'}

    for row_idx, c in enumerate(Client.objects.all().order_by('id'), 2):
        ws.cell(row=row_idx, column=1, value=c.id)
        ws.cell(row=row_idx, column=2, value=c.name)
        ws.cell(row=row_idx, column=3, value=c.phone)
        ws.cell(row=row_idx, column=4, value=c.email)
        ws.cell(row=row_idx, column=5, value=c.address)
        ws.cell(row=row_idx, column=6, value=c.personal_account_number or '')
        ws.cell(row=row_idx, column=7, value=c.entrance_number)
        ws.cell(row=row_idx, column=8, value=c.management_company)
        ws.cell(row=row_idx, column=9, value=c.district)
        ws.cell(row=row_idx, column=10, value=source_labels.get(c.source, c.source))
        ws.cell(row=row_idx, column=11, value=c.created_at.strftime('%d.%m.%Y %H:%M') if c.created_at else '')
        ws.cell(row=row_idx, column=12, value=c.notes)

    buf = io.BytesIO()
    wb.save(buf)

    response = HttpResponse(buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename=clients_export.xlsx'
    return response


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def cleanup_media_view(request):
    """Очистка медиафайлов (фото/видео отчётов) старше N дней или все."""
    from django.utils import timezone
    from .models import OrderMedia
    import os

    days = request.data.get('days')
    delete_all = request.data.get('delete_all', False)

    deleted_count = 0
    deleted_size = 0

    qs = OrderMedia.objects.all()

    if delete_all:
        pass  # удаляем все
    elif days:
        cutoff = timezone.now() - timezone.timedelta(days=int(days))
        qs = qs.filter(uploaded_at__lt=cutoff)
    else:
        return Response({'success': False, 'error': 'Укажите days или delete_all'}, status=400)

    for media in qs:
        try:
            if media.file:
                deleted_size += media.file.size
                media.file.delete(save=False)
            media.delete()
            deleted_count += 1
        except Exception as e:
            pass

    return Response({
        'success': True,
        'deleted_count': deleted_count,
        'deleted_size_mb': round(deleted_size / (1024**2), 1),
    })


# ══════════════════════════════════════════════════════════════════════════════
# Прямой перенос данных между серверами (миграция «online»)
# ══════════════════════════════════════════════════════════════════════════════
import threading

_migration_state = {
    'running': False,
    'progress': 0,
    'total': 0,
    'current_model': '',
    'current_step': '',
    'created': 0,
    'updated': 0,
    'errors': [],
    'log': [],
    'finished': False,
}
_migration_lock = threading.Lock()

# Порядок переноса моделей (зависимости: сначала справочники, потом основные)
MIGRATION_MODELS = [
    # Базовые сущности (без FK на другие модели)
    {'model': 'User', 'label': 'Пользователи (auth)'},
    {'model': 'Region', 'label': 'Регионы'},
    {'model': 'ManagementCompany', 'label': 'УК/ТСЖ'},
    {'model': 'Supplier', 'label': 'Поставщики'},
    {'model': 'Tariff', 'label': 'Тарифы'},
    {'model': 'LegalEntity', 'label': 'Юрлица'},
    {'model': 'SystemSettings', 'label': 'Системные настройки'},
    # Пользователи (FK → User)
    {'model': 'UserProfile', 'label': 'Профили'},
    {'model': 'Master', 'label': 'Мастера'},
    # Адреса (FK → Region, ManagementCompany)
    {'model': 'Building', 'label': 'Дома'},
    {'model': 'BuildingEntrance', 'label': 'Подъезды'},
    # Клиенты и ЕРЦ (FK → Building, Entrance)
    {'model': 'Client', 'label': 'Клиенты'},
    {'model': 'ErcAccount', 'label': 'Лицевые счета'},
    {'model': 'ErcBillingRecord', 'label': 'ЕРЦ-записи'},
    {'model': 'PaymentRecord', 'label': 'Внутренние платежи'},
    # Оборудование (FK → Supplier, StorageLocation)
    {'model': 'StorageLocation', 'label': 'Места хранения'},
    {'model': 'InventoryItem', 'label': 'Оборудование'},
    {'model': 'InventoryMovement', 'label': 'Движения'},
    # Заявки (FK → Client, Master, Building)
    {'model': 'Order', 'label': 'Заявки'},
    {'model': 'OrderHistory', 'label': 'История'},
    {'model': 'OrderMedia', 'label': 'Медиа'},
    {'model': 'Payment', 'label': 'Оплаты'},
    # Остальное
    {'model': 'BewardDevice', 'label': 'Beward'},
    {'model': 'CallLog', 'label': 'Звонки'},
]

MIGRATION_MODEL_NAMES = [m['model'] for m in MIGRATION_MODELS]

# Маппинг секций (фронтенд) → имена моделей
SECTION_TO_MODELS = {
    'clients': ['Region', 'Building', 'BuildingEntrance', 'Client'],
    'orders': ['Order', 'OrderHistory', 'OrderMedia', 'Payment'],
    'users': ['User', 'UserProfile', 'Master'],
    'buildings': ['ManagementCompany', 'Building', 'BuildingEntrance'],
    'tariffs': ['Tariff', 'PaymentRecord'],
    'erc': ['ErcAccount', 'ErcBillingRecord'],
    'equipment': ['Supplier', 'StorageLocation', 'InventoryItem', 'InventoryMovement'],
    'settings': ['SystemSettings', 'BewardDevice', 'LegalEntity', 'CallLog'],
    'all': MIGRATION_MODEL_NAMES,
}


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def migration_export_model_view(request):
    """
    Постраничный экспорт модели для прямого переноса.
    GET /api/system/migrate/export/?model=Region&page=1&page_size=500

    Возвращает: { model, page, total_pages, total_count, data: [...] }
    """
    from django.apps import apps
    from django.core import serializers

    model_name = request.query_params.get('model', '')
    if model_name not in MIGRATION_MODEL_NAMES:
        return Response({'error': f'Unknown model: {model_name}'}, status=400)

    try:
        Model = apps.get_model('main', model_name)
        if not Model:
            # Пробуем auth.User
            from django.contrib.auth.models import User as AuthUser
            Model = AuthUser if model_name == 'User' else None
            if not Model:
                return Response({'error': f'Model not found: {model_name}'}, status=400)
    except LookupError:
        return Response({'error': f'Model not found: {model_name}'}, status=400)

    page = int(request.query_params.get('page', 1))
    page_size = int(request.query_params.get('page_size', 500))
    total = Model.objects.count()
    total_pages = max(1, (total + page_size - 1) // page_size)

    qs = Model.objects.all().order_by('pk')
    start = (page - 1) * page_size
    end = start + page_size
    items = list(qs[start:end].values())

    # Конвертируем поля, которые не сериализуются (ForeignKey → _id)
    for item in items:
        for k, v in list(item.items()):
            if hasattr(v, 'isoformat'):
                if v is not None:
                    item[k] = v.isoformat()

    return Response({
        'model': model_name,
        'page': page,
        'total_pages': total_pages,
        'total_count': total,
        'page_size': page_size,
        'data': items,
    })


def _run_migration(source_host, source_port, username, password, sections):
    """Фоновый процесс переноса данных. Сначала авторизуется на источнике."""
    import requests as req

    global _migration_state
    with _migration_lock:
        _migration_state = {
            'running': True, 'progress': 0, 'total': 0,
            'current_model': '', 'current_step': 'Подготовка...',
            'created': 0, 'updated': 0, 'errors': [], 'log': [], 'finished': False,
        }

    source_base = f'http://{source_host}:{source_port}'
    source_url = f'{source_base}/api/system/migrate/export/'

    # ── Авторизация на сервере-источнике ──
    token = None
    try:
        with _migration_lock:
            _migration_state['current_step'] = 'Авторизация на источнике...'
        login_resp = req.post(
            f'{source_base}/api/auth/login/',
            json={'username': username, 'password': password},
            timeout=10,
        )
        if login_resp.status_code == 200:
            token = login_resp.json().get('token')
        if not token:
            with _migration_lock:
                _migration_state['running'] = False
                _migration_state['finished'] = True
                _migration_state['errors'].append('Не удалось авторизоваться на сервере-источнике. Проверьте логин/пароль.')
                _migration_state['current_step'] = 'Ошибка авторизации'
            return
    except Exception as e:
        with _migration_lock:
            _migration_state['running'] = False
            _migration_state['finished'] = True
            _migration_state['errors'].append(f'Ошибка подключения к источнику: {str(e)[:100]}')
            _migration_state['current_step'] = 'Ошибка подключения'
        return

    headers = {'Authorization': f'Token {token}'}

    # Конвертируем секции в список моделей
    model_names = set()
    for s in sections:
        if s in SECTION_TO_MODELS:
            model_names.update(SECTION_TO_MODELS[s])
        elif s in MIGRATION_MODEL_NAMES:
            model_names.add(s)
    if not model_names:
        model_names = set(MIGRATION_MODEL_NAMES)

    # Подсчёт общего количества записей
    all_models = [m for m in MIGRATION_MODELS if m['model'] in model_names]
    total_items = 0
    for m_cfg in all_models:
        try:
            r = req.get(source_url, params={'model': m_cfg['model'], 'page': 1, 'page_size': 1}, headers=headers, timeout=10)
            if r.status_code == 200:
                total_items += r.json().get('total_count', 0)
        except Exception:
            pass

    with _migration_lock:
        _migration_state['total'] = total_items

    created_total = 0

    for m_cfg in all_models:
        model_name = m_cfg['model']
        label = m_cfg['label']

        with _migration_lock:
            _migration_state['current_model'] = label
            _migration_state['current_step'] = f'Загрузка {label}...'

        page = 1
        while True:
            try:
                r = req.get(source_url, params={'model': model_name, 'page': page, 'page_size': 500}, headers=headers, timeout=30)
                if r.status_code != 200:
                    with _migration_lock:
                        _migration_state['errors'].append(f'{label}: HTTP {r.status_code}')
                        _migration_state['log'].append(f'✗ {label}: HTTP {r.status_code}')
                    break
                data = r.json()
                items = data.get('data', [])
                if not items:
                    break

                page += 1
                from django.apps import apps
                try:
                    if model_name == 'User':
                        from django.contrib.auth.models import User as AuthUser
                        Model = AuthUser
                    else:
                        Model = apps.get_model('main', model_name)
                except LookupError:
                    with _migration_lock:
                        _migration_state['errors'].append(f'{label}: модель не найдена')
                    break

                for item in items:
                    pk = item.pop('id', None)
                    # User — особая модель, используем update_or_create по username
                    if model_name == 'User':
                        try:
                            username = item.pop('username', '')
                            # хеш пароля и даты сохраняем как есть
                            user, created = Model.objects.update_or_create(
                                username=username,
                                defaults={k: v for k, v in item.items() if k not in ('password', 'last_login', 'date_joined')}
                            )
                            # Пароль — отдельно, если передан
                            if 'password' in item and item['password']:
                                user.password = item['password']
                            # Даты
                            for date_field in ('last_login', 'date_joined'):
                                if date_field in item and item[date_field]:
                                    setattr(user, date_field, item[date_field])
                            user.save()
                            created_total += 1
                        except Exception as e:
                            with _migration_lock:
                                _migration_state['errors'].append(f'{label} pk={pk}: {str(e)[:100]}')
                        continue

                    # Обычные модели
                    try:
                        if pk and Model.objects.filter(pk=pk).exists():
                            Model.objects.filter(pk=pk).update(**item)
                            created_total += 1
                        else:
                            obj = Model(**item)
                            if pk:
                                obj.id = pk
                            obj.save(force_insert=True)
                            created_total += 1
                    except Exception as e:
                        with _migration_lock:
                            err = str(e)[:100]
                            _migration_state['errors'].append(f'{label} pk={pk}: {err}')

                with _migration_lock:
                    _migration_state['progress'] += len(items)
                    _migration_state['created'] = created_total
                    _migration_state['current_step'] = f'{label}: {_migration_state["progress"]}/{total_items}'
                    _migration_state['log'].append(f'✓ {label}: +{len(items)} (стр. {page - 1})')

                if data.get('page', 0) >= data.get('total_pages', 1):
                    break
            except Exception as e:
                with _migration_lock:
                    _migration_state['errors'].append(f'{label}: {str(e)[:100]}')
                break

    with _migration_lock:
        _migration_state['running'] = False
        _migration_state['finished'] = True
        _migration_state['current_step'] = 'Перенос завершён'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def migration_start_view(request):
    """
    Запуск прямого переноса данных с другого сервера.
    POST /api/system/migrate/start/
    Body: { host, port, username, password, sections }
    """
    host = request.data.get('host', '')
    port = request.data.get('port', '8000')
    username = request.data.get('username', 'admin')
    password = request.data.get('password', 'admin123')
    sections = request.data.get('sections', ['all'])

    if not host:
        return Response({'success': False, 'error': 'Укажите IP-адрес сервера-источника'}, status=400)

    global _migration_state
    with _migration_lock:
        if _migration_state.get('running'):
            return Response({'success': False, 'error': 'Перенос уже выполняется'}, status=400)

    thread = threading.Thread(target=_run_migration, args=(host, port, username, password, sections), daemon=True)
    thread.start()

    return Response({'success': True, 'message': 'Перенос запущен'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def migration_status_view(request):
    """Статус текущего переноса."""
    global _migration_state
    with _migration_lock:
        return Response({**_migration_state})


# ══════════════════════════════════════════════════════════════════
# Запрос возврата / Ордер приёмки
# ══════════════════════════════════════════════════════════════════

class ReturnRequestViewSet(viewsets.ModelViewSet):
    queryset = ReturnRequest.objects.all()
    serializer_class = ReturnRequestSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['master', 'status', 'item_type']

    def create(self, request, *args, **kwargs):
        """Принимает master_id / inventory_item_id / tool_id"""
        data = dict(request.data)
        if data.get('master_id') is not None and data.get('master') is None:
            data['master'] = data.pop('master_id')
        if data.get('inventory_item_id') is not None and data.get('inventory_item') is None:
            data['inventory_item'] = data.pop('inventory_item_id')
        if data.get('tool_id') is not None and data.get('tool') is None:
            data['tool'] = data.pop('tool_id')
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        instance = serializer.save(requested_by=self.request.user)
        # Уведомление мастеру: склад запросил сдачу
        item_name = instance.inventory_item.name if instance.inventory_item else (
            instance.tool.name if instance.tool else 'позиция')
        send_push_notification(
            instance.master.user_id,
            '📦 Запрос возврата со склада',
            f'Склад запросил к сдаче: {item_name} × {instance.quantity}',
            data={'type': 'return_requested', 'return_request_id': instance.id},
        )

    @action(detail=True, methods=['post'])
    def submit(self, request, pk=None):
        """Мастер отмечает позицию как сданную на склад (привозит)"""
        rr = self.get_object()
        if rr.status != 'pending':
            return Response({'error': 'Только ожидающий возврат можно сдать'}, status=400)
        rr.status = 'submitted'
        rr.notes = request.data.get('notes', rr.notes)
        rr.save(update_fields=['status', 'notes', 'updated_at'])

        # Автосоздание/пополнение ордера на приёмку для этого мастера
        return_order = None
        submitted_qs = ReturnRequest.objects.filter(
            master=rr.master, status='submitted',
        ).exclude(return_order_items__isnull=False)
        if submitted_qs.exists():
            # Берём первый не завершённый ордер мастера
            return_order = ReturnOrder.objects.filter(
                master=rr.master, status__in=['draft', 'pending'],
            ).order_by('-created_at').first()
            if not return_order:
                return_order = ReturnOrder.objects.create(
                    master=rr.master, created_by=request.user, status='pending',
                )
            existing_req_ids = set(return_order.items.values_list('return_request_id', flat=True))
            for sr in submitted_qs:
                if sr.id in existing_req_ids:
                    continue
                item_name = sr.inventory_item.name if sr.inventory_item else (
                    sr.tool.name if sr.tool else 'позиция')
                ReturnOrderItem.objects.create(
                    return_order=return_order,
                    return_request=sr,
                    item_type=sr.item_type,
                    inventory_item=sr.inventory_item,
                    tool=sr.tool,
                    name=item_name,
                    quantity=sr.quantity,
                    quantity_accepted=0,
                    serial_number=sr.serial_number,
                )

        # Уведомление кладовщикам: «Мастер сдал оборудование»
        dispatchers = User.objects.filter(profile__role__in=['admin', 'dispatcher'])
        item_name = rr.inventory_item.name if rr.inventory_item else (rr.tool.name if rr.tool else '')
        for u in dispatchers:
            send_push_notification(u.id, '🔔 Мастер сдал оборудование',
                                   f'{rr.master.user.get_full_name()}: {item_name} — ожидает приёмки',
                                   data={'type': 'return_submitted', 'return_request_id': rr.id})

        return Response({'ok': True, 'status': 'submitted',
                         'return_order_id': return_order.id if return_order else None})

    @action(detail=True, methods=['post'])
    def accept(self, request, pk=None):
        """Кладовщик принимает позицию"""
        rr = self.get_object()
        if rr.status != 'submitted':
            return Response({'error': 'Сначала мастер должен сдать позицию'}, status=400)
        rr.status = 'accepted'
        rr.notes = request.data.get('notes', rr.notes)
        rr.save(update_fields=['status', 'notes', 'updated_at'])

        # Возвращаем материал на склад
        if rr.item_type == 'material' and rr.inventory_item:
            inv_item = rr.inventory_item
            # Остаток и статус обновляет InventoryMovement.save — вручную НЕ меняем
            InventoryMovement.objects.create(
                item=inv_item, movement_type='return_from_master',
                quantity=rr.quantity, master=rr.master,
                performed_by=request.user,
                notes=f'Возврат по запросу №{rr.id}: {rr.notes or ""}'
            )
            # Синхронизируем расходный ордер (чтобы «у мастеров» уменьшилось)
            try:
                from django.db.models import F as _F
                ioi = IssueOrderItem.objects.filter(
                    issue_order__master=rr.master,
                    inventory_item=inv_item,
                    quantity_returned__lt=_F('quantity_issued') - _F('quantity_used'),
                ).order_by('issue_order__issued_at').first()
                if ioi:
                    ioi.quantity_returned = min(
                        ioi.quantity_issued,
                        (ioi.quantity_returned or 0) + rr.quantity,
                    )
                    ioi.save(update_fields=['quantity_returned'])
            except Exception as e:
                print('[ReturnOrder] sync issue item error:', e)
        elif rr.item_type == 'tool' and rr.tool:
            tool = rr.tool
            tool.quantity += rr.quantity
            if tool.status == 'issued':
                tool.status = 'in_stock'
            tool.current_holder = None
            tool.save(update_fields=['quantity', 'status', 'current_holder', 'updated_at'])
            ToolMovement.objects.create(
                tool=tool, movement_type='returned',
                quantity=rr.quantity, master=rr.master,
                performed_by=request.user,
                notes=f'Возврат по запросу №{rr.id}: {rr.notes or ""}'
            )

        return Response({'ok': True, 'status': 'accepted'})


class ReturnOrderViewSet(viewsets.ModelViewSet):
    queryset = ReturnOrder.objects.all()
    serializer_class = ReturnOrderSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['master', 'status']

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=['post'])
    def submit(self, request, pk=None):
        """Мастер подтверждает сдачу позиций ордера (привозит на склад)"""
        ro = self.get_object()
        if ro.status not in ['draft', 'partial']:
            return Response({'error': 'Ордер уже в обработке'}, status=400)
        ro.status = 'pending'
        ro.save(update_fields=['status'])

        # Уведомление кладовщикам
        dispatchers = User.objects.filter(profile__role__in=['admin', 'dispatcher'])
        for u in dispatchers:
            send_push_notification(u.id, '📦 Мастер привёз оборудование',
                                   f'{ro.master.user.get_full_name()}: ордер №{ro.id} — ожидает приёмки',
                                   data={'type': 'return_order_pending', 'return_order_id': ro.id})

        return Response({'ok': True, 'status': 'pending'})

    @action(detail=True, methods=['post'])
    def accept_item(self, request, pk=None):
        """Кладовщик принимает/редактирует позицию в ордере"""
        ro = self.get_object()
        item_id = request.data.get('item_id')
        qty_accepted = request.data.get('quantity_accepted')
        condition = request.data.get('condition')
        notes = request.data.get('notes')

        try:
            item = ro.items.get(id=item_id)
        except ReturnOrderItem.DoesNotExist:
            return Response({'error': 'Позиция не найдена'}, status=404)

        if qty_accepted is not None:
            item.quantity_accepted = min(qty_accepted, item.quantity)
        if condition is not None:
            item.condition = condition
        if notes is not None:
            item.notes = notes
        item.save(update_fields=['quantity_accepted', 'condition', 'notes'])

        return Response({'ok': True, 'item': ReturnOrderItemSerializer(item).data})

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        """Кладовщик завершает приёмку ордера"""
        ro = self.get_object()
        if ro.status not in ['draft', 'pending']:
            return Response({'error': 'Ордер не ожидает приёмки'}, status=400)

        all_accepted = all(item.quantity_accepted > 0 for item in ro.items.all())
        ro.status = 'completed' if all_accepted else 'partial'
        ro.completed_at = timezone.now()
        ro.save(update_fields=['status', 'completed_at'])

        # Обработка каждой позиции: рабочее → склад, остальное → ремонт
        for item in ro.items.all():
            if item.quantity_accepted <= 0:
                continue
            if item.item_type == 'material' and item.inventory_item:
                inv_item = item.inventory_item
                if item.condition == 'working':
                    # InventoryMovement.save сам увеличит quantity и поставит in_stock
                    InventoryMovement.objects.create(
                        item=inv_item, movement_type='return_from_master',
                        quantity=item.quantity_accepted, master=ro.master,
                        performed_by=request.user,
                        notes=f'Приёмка по ордеру №{ro.id}: {item.notes or ""}'
                    )
                else:
                    # Сломанное/ремонтопригодное/отсутствует → в ремонт
                    InventoryMovement.objects.create(
                        item=inv_item, movement_type='to_repair',
                        quantity=item.quantity_accepted, master=ro.master,
                        performed_by=request.user,
                        notes=f'В ремонт: приёмка по ордеру №{ro.id} (S/N: {item.serial_number})'
                    )
            elif item.item_type == 'tool' and item.tool:
                tool = item.tool
                tool.quantity += item.quantity_accepted
                if tool.status == 'issued':
                    tool.status = 'in_stock'
                tool.current_holder = None
                tool.save(update_fields=['quantity', 'status', 'current_holder', 'updated_at'])
                ToolMovement.objects.create(
                    tool=tool, movement_type='returned',
                    quantity=item.quantity_accepted, master=ro.master,
                    performed_by=request.user,
                    notes=f'Приёмка по ордеру №{ro.id}: {item.notes or ""}'
                )
            # Обновляем статус связанного ReturnRequest
            if item.return_request:
                item.return_request.status = 'accepted'
                item.return_request.save(update_fields=['status', 'updated_at'])

        return Response({'ok': True, 'status': ro.status})


# ══════════════════════════════════════════════════════════════════
# Карточка мастера: полный список материалов и инструментов
# ══════════════════════════════════════════════════════════════════

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def master_card(request, master_id):
    """Карточка мастера: все материалы, инструменты и долги"""
    from django.db.models import F
    master = get_object_or_404(Master, id=master_id)

    # Материалы у мастера
    material_items = IssueOrderItem.objects.filter(
        issue_order__master=master,
        quantity_issued__gt=F('quantity_used'),
    ).exclude(issue_order__status='returned').select_related('inventory_item', 'issue_order__order')

    # Группируем материалы
    mat_agg = {}
    for item in material_items:
        key = item.inventory_item_id
        if key not in mat_agg:
            mat_agg[key] = {
                'inventory_item_id': item.inventory_item_id,
                'name': item.inventory_item.name,
                'barcode': item.inventory_item.barcode,
                'item_type': item.inventory_item.get_item_type_display(),
                'unit': item.inventory_item.unit,
                'issued': 0, 'used': 0, 'returned': 0,
                'issued_serials': [], 'returned_serials': [],
                'return_types': [],
            }
        mat_agg[key]['issued'] += item.quantity_issued
        mat_agg[key]['used'] += item.quantity_used
        mat_agg[key]['returned'] += item.quantity_returned
        if item.issued_serials:
            mat_agg[key]['issued_serials'].extend(item.issued_serials)
        if item.returned_serials:
            mat_agg[key]['returned_serials'].extend(item.returned_serials)
        if item.return_type and item.return_type != 'none':
            mat_agg[key]['return_types'].append(item.get_return_type_display())

    materials = []
    for data in mat_agg.values():
        data['remaining'] = max(0, data['issued'] - data['used'] - data['returned'])
        materials.append(data)

    # Инструменты у мастера
    held_tools = Tool.objects.filter(current_holder=master)
    tools = []
    for t in held_tools:
        tools.append({
            'id': t.id,
            'name': t.name,
            'tool_type': t.get_tool_type_display(),
            'serial_number': t.serial_number,
            'model_name': t.model_name,
            'quantity': t.quantity,
            'status': t.get_status_display(),
        })

    # Долги по оборудованию (MasterInventoryDebt)
    debts = MasterInventoryDebt.objects.filter(master=master, is_returned=False)
    debts_data = []
    for d in debts:
        debts_data.append({
            'id': d.id,
            'description': d.description,
            'quantity': d.quantity,
            'serial_number': d.serial_number,
            'submitted_at': d.submitted_at.isoformat() if d.submitted_at else None,
            'submitted_by_name': d.submitted_by.get_full_name() if d.submitted_by else '',
            'order_number': d.order.number if d.order else '',
            'condition': d.get_condition_display(),
        })

    # Запросы возврата (активные)
    return_requests = ReturnRequest.objects.filter(master=master, status__in=['pending', 'submitted'])
    req_data = ReturnRequestSerializer(return_requests, many=True).data

    # Ордера на приёмку (активные)
    return_orders = ReturnOrder.objects.filter(master=master, status__in=['draft', 'pending'])
    ord_data = ReturnOrderSerializer(return_orders, many=True).data

    return Response({
        'master': {
            'id': master.id,
            'name': master.user.get_full_name() or master.user.username,
            'phone': master.phone,
            'region': master.region.name if master.region else '',
        },
        'materials': materials,
        'tools': tools,
        'debts': debts_data,
        'return_requests': req_data,
        'return_orders': ord_data,
    })
