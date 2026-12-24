from rest_framework import serializers
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from .models import Region, Master, Client, Equipment, Order, OrderHistory, Report, Building, TraccarSettings, TraccarDevice, SystemSettings, OrderMedia, UserProfile, WorkShift, PushToken
from .models import InventoryItem, InventoryMovement, Payment, MasterSalary, Message
from .models import LegalEntity, EstimateService, CommercialEstimate, EstimateItem, Instruction
from .models import EstimateEvent, LegalEntityBankAccount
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
from .models import BuildingEntrance, ManagementCompany, Tariff, PaymentRecord, BewardDevice, BuildingSystem
from .models import MCContact, MCPayment, MCComment, MCContract
from .models import MasterFuelRecord
from .models import EntranceSystem
from .models import ReturnRequest, ReturnOrder, ReturnOrderItem


from .models import AuditLog  # noqa
from .models import Apartment  # noqa
from .models import AppVersion  # noqa


class AuditLogSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = ['id', 'user', 'user_name', 'action', 'model_name',
                  'object_id', 'object_repr', 'details', 'ip_address', 'created_at']

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name() or obj.user.username
        return '—'


class ApartmentSerializer(serializers.ModelSerializer):
    building_address = serializers.SerializerMethodField()
    residents_count = serializers.SerializerMethodField()
    active_residents_count = serializers.SerializerMethodField()

    class Meta:
        model = Apartment
        fields = ['id', 'building', 'building_address', 'entrance', 'number',
                  'residents_count', 'active_residents_count']

    def get_building_address(self, obj):
        return str(obj.building) if obj.building else ''

    def get_residents_count(self, obj):
        return obj.residents.count()

    def get_active_residents_count(self, obj):
        return obj.residents.filter(is_active=True).count()


class ApartmentDetailSerializer(ApartmentSerializer):
    residents = serializers.SerializerMethodField()
    orders = serializers.SerializerMethodField()

    class Meta(ApartmentSerializer.Meta):
        fields = ApartmentSerializer.Meta.fields + ['residents', 'orders']

    def get_residents(self, obj):
        from .serializers import ClientSerializer
        return ClientSerializer(obj.residents.all().order_by('-is_active', 'name'), many=True).data

    def get_orders(self, obj):
        orders = list(obj.building.orders.filter(apartment=obj.number).order_by('-created_at')[:50]) if obj.building else []
        return [{'id': o.id, 'number': o.number, 'order_type': o.get_order_type_display(),
                 'status': o.get_status_display(), 'created_at': o.created_at.isoformat(),
                 'description': o.description[:100]} for o in orders]


class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    master_profile = serializers.SerializerMethodField()
    profile = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'role',
                  'is_active', 'master_profile', 'profile']

    def get_role(self, obj):
        try:
            return obj.profile.role
        except UserProfile.DoesNotExist:
            if obj.is_superuser:
                return 'admin'
            if obj.is_staff:
                return 'dispatcher'
        return 'master'

    def get_master_profile(self, obj):
        try:
            m = obj.master_profile
            return {
                'id': m.id,
                'phone': m.phone,
                'region': m.region_id,
                'has_vehicle': bool(m.has_vehicle),
            }
        except Master.DoesNotExist:
            return None

    def get_profile(self, obj):
        try:
            p = obj.profile
            return {
                'role': p.role, 'phone': p.phone,
                'is_on_shift': p.is_on_shift,
                'access_scope': p.access_scope or 'both',
                'permissions': p.permissions or {},
                'photo': p.photo.url if p.photo else '',
                'shift_started_at': p.shift_started_at.isoformat() if p.shift_started_at else None,
            }
        except UserProfile.DoesNotExist:
            # Авто-создаём профиль
            if obj.is_superuser:
                p = UserProfile.objects.create(user=obj, role='admin', phone='')
            elif obj.is_staff:
                p = UserProfile.objects.create(user=obj, role='dispatcher', phone='')
            else:
                p = UserProfile.objects.create(user=obj, role='master', phone='')
            return {'role': p.role, 'phone': p.phone, 'is_on_shift': False,
                    'access_scope': p.access_scope or 'both',
                    'photo': p.photo.url if p.photo else '',
                    'permissions': p.permissions or {}, 'shift_started_at': None}


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)


class RegionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Region
        fields = ['id', 'name', 'description']


class MasterFuelRecordSerializer(serializers.ModelSerializer):
    """Журнал заправок мастера."""
    fuel_type_display = serializers.CharField(source='get_fuel_type_display', read_only=True)
    source_display = serializers.CharField(source='get_source_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = MasterFuelRecord
        fields = [
            'id', 'master', 'filled_at', 'liters', 'fuel_type', 'fuel_type_display',
            'price_per_liter', 'total_cost', 'odometer', 'station', 'notes',
            'source', 'source_display', 'created_by', 'created_by_name', 'created_at',
        ]
        read_only_fields = ['id', 'master', 'created_by', 'created_at', 'total_cost']

    def get_created_by_name(self, obj):
        u = getattr(obj, 'created_by', None)
        if not u:
            return ''
        return u.get_full_name() or u.username

    def validate_liters(self, value):
        if value is None or float(value) <= 0:
            raise serializers.ValidationError('Укажите количество литров')
        return value

    def create(self, validated_data):
        # Сумма = литры × цена (если цена не указана — 0)
        liters = float(validated_data.get('liters') or 0)
        price = float(validated_data.get('price_per_liter') or 0)
        validated_data['total_cost'] = round(liters * price, 2) if price else 0
        return super().create(validated_data)

    def update(self, instance, validated_data):
        liters = float(validated_data.get('liters', instance.liters) or 0)
        price = float(validated_data.get('price_per_liter', instance.price_per_liter) or 0)
        validated_data['total_cost'] = round(liters * price, 2) if price else 0
        return super().update(instance, validated_data)


class MasterSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    full_name = serializers.SerializerMethodField()
    username = serializers.CharField(source='user.username', required=False)
    password = serializers.CharField(source='user.password', write_only=True, required=False, allow_blank=True)
    first_name = serializers.CharField(source='user.first_name', required=False, allow_blank=True)
    last_name = serializers.CharField(source='user.last_name', required=False, allow_blank=True)
    email = serializers.EmailField(source='user.email', required=False, allow_blank=True)
    region = RegionSerializer(read_only=True)
    region_id = serializers.PrimaryKeyRelatedField(
        queryset=Region.objects.all(), source='region', write_only=True, required=False, allow_null=True
    )
    traccar_device = serializers.SerializerMethodField()
    fuel_type_display = serializers.CharField(source='get_fuel_type_display', read_only=True)
    work_schedule = serializers.SerializerMethodField()

    class Meta:
        model = Master
        fields = [
            'id', 'user', 'full_name', 'username', 'password',
            'first_name', 'last_name', 'email', 'region', 'region_id',
            'phone', 'is_available', 'created_at', 'traccar_device',
            'vehicle_name', 'fuel_consumption', 'fuel_type', 'fuel_type_display', 'fuel_price',
            'has_vehicle',
            'work_days', 'work_start', 'work_end', 'work_schedule',
            'mileage_all_time',
        ]
        read_only_fields = ['id', 'created_at']

    def get_work_schedule(self, obj):
        """Предполагаемый график работы (свой или из настроек системы)."""
        try:
            from .shift_service import master_schedule
            return master_schedule(obj)
        except Exception:
            return None

    def get_traccar_device(self, obj):
        try:
            d = obj.traccar_device
            return {
                'id': d.id,
                'device_name': d.device_name,
                'internal_device_id': d.internal_device_id,
                'unique_id': d.unique_id,
                'last_latitude': d.last_latitude,
                'last_longitude': d.last_longitude,
                'last_speed': d.last_speed,
                'last_update': d.last_update.isoformat() if d.last_update else None,
                'is_online': d.is_online,
            }
        except Exception:
            return None

    def get_full_name(self, obj):
        return obj.user.get_full_name() or obj.user.username

    def update(self, instance, validated_data):
        user_data = validated_data.pop('user', {})
        password = user_data.pop('password', None)

        user = instance.user
        for attr, value in user_data.items():
            setattr(user, attr, value)
        if password:
            user.set_password(password)
        user.save()

        return super().update(instance, validated_data)


class ClientSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source='name')
    region = RegionSerializer(read_only=True)
    region_id = serializers.PrimaryKeyRelatedField(
        queryset=Region.objects.all(), source='region', write_only=True, required=False, allow_null=True
    )
    tariff = serializers.PrimaryKeyRelatedField(queryset=Tariff.objects.all(), required=False, allow_null=True)
    tariff_name = serializers.SerializerMethodField()
    tariff_amount = serializers.SerializerMethodField()
    management_company_name = serializers.SerializerMethodField()
    entrance_number = serializers.SerializerMethodField()
    building = serializers.PrimaryKeyRelatedField(queryset=Building.objects.all(), required=False, allow_null=True)
    entrance = serializers.PrimaryKeyRelatedField(queryset=BuildingEntrance.objects.all(), required=False, allow_null=True)
    # ── Долг по ЕРЦ и тарифы по дому/подъезду ──
    erc_debt = serializers.SerializerMethodField()
    erc_debt_total = serializers.SerializerMethodField()
    erc_advance = serializers.SerializerMethodField()
    erc_debt_period = serializers.SerializerMethodField()
    erc_debt_months = serializers.SerializerMethodField()
    erc_debt_long = serializers.SerializerMethodField()
    erc_debt_paid_by_name = serializers.SerializerMethodField()
    tariff_list = serializers.SerializerMethodField()
    tariff_monthly = serializers.SerializerMethodField()

    class Meta:
        model = Client
        fields = [
            'id', 'full_name', 'phone', 'email', 'address',
            'region', 'region_id', 'is_legal', 'legal_type', 'inn', 'kpp', 'ogrn',
            'legal_address', 'director_name',
            'personal_account_number',
            'management_company', 'management_company_name',
            'building', 'entrance', 'entrance_number',
            'apartment', 'district',
            'contract_type', 'erc_enabled', 'tariff', 'tariff_name', 'tariff_amount',
            'monthly_payment', 'source', 'notes', 'comment',
            'bank_name', 'bik', 'corr_account', 'settlement_account',
            'erc_debt', 'erc_debt_total', 'erc_advance', 'erc_debt_period',
            'erc_debt_months', 'erc_debt_long',
            'erc_debt_paid_at', 'erc_debt_paid_by', 'erc_debt_paid_by_name',
            'erc_debt_paid_amount', 'erc_debt_paid_comment',
            'tariff_list', 'tariff_monthly',
            'created_at',
        ]
        read_only_fields = [
            'id', 'created_at', 'entrance_number', 'tariff_name', 'tariff_amount',
            'management_company_name', 'erc_debt', 'erc_debt_total', 'erc_advance',
            'erc_debt_period', 'erc_debt_months', 'erc_debt_long',
            'erc_debt_paid_at', 'erc_debt_paid_by',
            'erc_debt_paid_by_name', 'erc_debt_paid_amount', 'erc_debt_paid_comment',
            'tariff_list', 'tariff_monthly',
        ]

    def _debt(self, obj):
        cache = self.context.get('_debt_cache')
        if cache is None:
            cache = {}
            self.context['_debt_cache'] = cache
        if obj.id not in cache:
            from .finance_service import debt_info
            cache[obj.id] = debt_info(obj)
        return cache[obj.id]

    def get_erc_debt(self, obj):
        return self._debt(obj)['debt']

    def get_erc_debt_total(self, obj):
        return self._debt(obj)['debt_total']

    def get_erc_advance(self, obj):
        return self._debt(obj)['advance']

    def get_erc_debt_period(self, obj):
        return self._debt(obj)['period']

    def get_erc_debt_months(self, obj):
        return self._debt(obj)['months']

    def get_erc_debt_long(self, obj):
        return self._debt(obj)['debt_long']

    def get_erc_debt_paid_by_name(self, obj):
        return self._debt(obj)['marked_by']

    def _client_tariffs(self, obj):
        cache = self.context.get('_tariff_cache')
        if cache is None:
            cache = {}
            self.context['_tariff_cache'] = cache
        key = (obj.building_id, obj.entrance_id)
        if key not in cache:
            tariffs = []
            if obj.building_id:
                try:
                    from .finance_service import apartment_tariffs
                    tariffs = apartment_tariffs(obj.building, obj.entrance if obj.entrance_id else None)
                except Exception:
                    tariffs = []
            cache[key] = tariffs
        return cache[key]

    def get_tariff_list(self, obj):
        return [
            {'name': t['name'], 'display': t['display'], 'amount': t['amount'],
             'system_type': t['system_type'], 'source': t['source']}
            for t in self._client_tariffs(obj)
        ]

    def get_tariff_monthly(self, obj):
        return round(sum(t['amount'] for t in self._client_tariffs(obj)), 2)

    def get_tariff_name(self, obj):
        return obj.tariff.name if obj.tariff else None

    def get_tariff_amount(self, obj):
        return str(obj.tariff.amount) if obj.tariff else None

    def get_management_company_name(self, obj):
        return obj.management_company.name if obj.management_company else None

    def get_entrance_number(self, obj):
        return obj.entrance.number if obj.entrance else None

    def update(self, instance, validated_data):
        # full_name приходит как source='name', DRF сам распакует
        return super().update(instance, validated_data)


class EntranceSystemSerializer(serializers.ModelSerializer):
    system_type_display = serializers.CharField(source='get_system_type_display', read_only=True)
    tariff_name = serializers.SerializerMethodField()
    tariff_amount = serializers.SerializerMethodField()

    class Meta:
        model = EntranceSystem
        fields = ['id', 'entrance', 'system_type', 'system_type_display',
                  'tariff', 'tariff_name', 'tariff_amount', 'monthly_amount',
                  'notes', 'is_active', 'created_at']
        read_only_fields = ['created_at']

    def get_tariff_name(self, obj):
        return obj.tariff.name if obj.tariff else ''

    def get_tariff_amount(self, obj):
        return str(obj.tariff.amount) if obj.tariff else '0'


class BuildingEntranceSerializer(serializers.ModelSerializer):
    building_address = serializers.SerializerMethodField()

    class Meta:
        model = BuildingEntrance
        fields = ['id', 'building', 'building_address', 'number', 'apartment_from', 'apartment_to',
                  'apartments_count', 'ip_address', 'access_code', 'programming_code', 'notes']

    def get_building_address(self, obj):
        return str(obj.building) if obj.building else ''


class ManagementCompanySerializer(serializers.ModelSerializer):
    clients_count = serializers.SerializerMethodField()
    payment_method_display = serializers.CharField(source='get_payment_method_display', read_only=True)
    buildings_count = serializers.SerializerMethodField()
    apartments_count = serializers.SerializerMethodField()

    class Meta:
        model = ManagementCompany
        fields = ['id', 'name', 'short_name', 'inn', 'phone', 'email',
                  'payment_method', 'payment_method_display',
                  'is_active', 'contract_number', 'contract_date', 'contract_amount',
                  'terminated_at', 'termination_reason',
                  'notes', 'clients_count', 'buildings_count', 'apartments_count']

    def get_clients_count(self, obj):
        return obj.clients.count()

    def get_buildings_count(self, obj):
        return obj.buildings_list.count()

    def get_apartments_count(self, obj):
        from django.db.models import Sum
        result = obj.buildings_list.aggregate(s=Sum('apartments_count'))
        return result['s'] or 0


class MCContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = MCContact
        fields = ['id', 'management_company', 'name', 'position', 'phone', 'email', 'notes', 'created_at']
        read_only_fields = ['created_at']


class MCContractSerializer(serializers.ModelSerializer):
    service_type_display = serializers.CharField(source='get_service_type_display', read_only=True)
    file_url = serializers.SerializerMethodField()
    payments_count = serializers.SerializerMethodField()

    class Meta:
        model = MCContract
        fields = ['id', 'management_company', 'title', 'service_type', 'service_type_display',
                  'number', 'signed_at', 'monthly_amount', 'file', 'file_url', 'notes',
                  'is_active', 'created_at', 'payments_count']
        read_only_fields = ['id', 'created_at', 'management_company', 'file_url', 'payments_count']

    def get_file_url(self, obj):
        if not obj.file:
            return None
        request = self.context.get('request')
        try:
            return request.build_absolute_uri(obj.file.url) if request else obj.file.url
        except Exception:
            return None

    def get_payments_count(self, obj):
        try:
            return obj.payments.count()
        except Exception:
            return 0


class MCPaymentSerializer(serializers.ModelSerializer):
    confirmed_by_name = serializers.SerializerMethodField()
    contract_title = serializers.SerializerMethodField()
    payment_method_display = serializers.CharField(source='get_payment_method_display', read_only=True)

    class Meta:
        model = MCPayment
        fields = ['id', 'management_company', 'contract', 'contract_title', 'period',
                  'amount_charged', 'amount_paid', 'paid_at', 'payment_method',
                  'payment_method_display', 'document_number',
                  'is_confirmed', 'confirmed_by', 'confirmed_by_name', 'confirmed_at',
                  'notes', 'created_at']
        read_only_fields = ['created_at', 'confirmed_at']

    def get_confirmed_by_name(self, obj):
        return obj.confirmed_by.get_full_name() or obj.confirmed_by.username if obj.confirmed_by else None

    def get_contract_title(self, obj):
        return obj.contract.title if obj.contract_id else ''


class MCCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = MCComment
        fields = ['id', 'management_company', 'author', 'author_name', 'comment_type', 'text', 'created_at']
        read_only_fields = ['created_at']

    def get_author_name(self, obj):
        return obj.author.get_full_name() or obj.author.username if obj.author else None


class TariffSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tariff
        fields = ['id', 'name', 'amount', 'description', 'is_active', 'created_at']
        read_only_fields = ['created_at']


class PaymentRecordSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source='client.name', read_only=True)

    class Meta:
        model = PaymentRecord
        fields = ['id', 'client', 'client_name', 'period', 'amount', 'payment_type', 'description', 'created_at']
        read_only_fields = ['created_at']


class BewardDeviceSerializer(serializers.ModelSerializer):
    building_name = serializers.SerializerMethodField()
    entrance_info = serializers.SerializerMethodField()

    class Meta:
        model = BewardDevice
        fields = ['id', 'region', 'address', 'entrance_number', 'ip_address',
                  'access_code', 'programming_code', 'door_opening_code',
                  'apartment_range', 'date_issued', 'notes',
                  'building', 'building_name', 'entrance', 'entrance_info',
                  'created_at', 'updated_at']
        read_only_fields = ['created_at', 'updated_at']

    def get_building_name(self, obj):
        return str(obj.building) if obj.building else ''

    def get_entrance_info(self, obj):
        return str(obj.entrance) if obj.entrance else ''


class EquipmentSerializer(serializers.ModelSerializer):
    client = ClientSerializer(read_only=True)
    client_id = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(), source='client', write_only=True
    )

    class Meta:
        model = Equipment
        fields = [
            'id', 'name', 'equipment_type', 'serial_number', 
            'client', 'client_id', 'status', 'warranty_until',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class OrderHistorySerializer(serializers.ModelSerializer):
    changed_by = UserSerializer(read_only=True)

    class Meta:
        model = OrderHistory
        fields = ['id', 'order', 'changed_by', 'old_status', 'new_status',
                  'notes', 'master_lat', 'master_lon', 'changed_at']
        read_only_fields = ['id', 'changed_at']


class OrderMediaSerializer(serializers.ModelSerializer):
    uploaded_by = UserSerializer(read_only=True)
    file = serializers.SerializerMethodField()

    class Meta:
        model = OrderMedia
        fields = ['id', 'order', 'file', 'file_type', 'uploaded_by', 'notes', 'uploaded_at']
        read_only_fields = ['id', 'uploaded_at']

    def get_file(self, obj):
        if obj.file:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.file.url)
            return obj.file.url
        return None


class OrderSerializer(serializers.ModelSerializer):
    client = ClientSerializer(read_only=True)
    client_id = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(), source='client', write_only=True
    )
    client_info = serializers.SerializerMethodField()
    master = MasterSerializer(read_only=True)
    master_id = serializers.PrimaryKeyRelatedField(
        queryset=Master.objects.all(), source='master', write_only=True, required=False, allow_null=True
    )
    master_info = serializers.SerializerMethodField()
    equipment = EquipmentSerializer(read_only=True)
    equipment_id = serializers.PrimaryKeyRelatedField(
        queryset=Equipment.objects.all(), source='equipment', write_only=True, required=False, allow_null=True
    )
    region = RegionSerializer(read_only=True)
    region_id = serializers.PrimaryKeyRelatedField(
        queryset=Region.objects.all(), source='region', write_only=True
    )
    region_info = serializers.SerializerMethodField()
    building_id = serializers.PrimaryKeyRelatedField(
        queryset=Building.objects.all(), source='building', write_only=True, required=False, allow_null=True
    )
    payment_type_display = serializers.SerializerMethodField()
    confirmed_by = serializers.SerializerMethodField()
    helpers = serializers.SerializerMethodField()
    history = OrderHistorySerializer(many=True, read_only=True)
    media = OrderMediaSerializer(many=True, read_only=True)
    issue_orders = serializers.SerializerMethodField()
    used_materials = serializers.SerializerMethodField()
    inventory_debts = serializers.SerializerMethodField()
    # Данные умного домофона из подъезда клиента
    entrance_ip = serializers.SerializerMethodField()
    entrance_access_code = serializers.SerializerMethodField()
    entrance_programming_code = serializers.SerializerMethodField()
    # Группировка заявок
    parent_order_id = serializers.PrimaryKeyRelatedField(
        queryset=Order.objects.all(), source='parent_order', write_only=True, required=False, allow_null=True
    )
    parent_order = serializers.SerializerMethodField()
    linked_orders = serializers.SerializerMethodField()
    # Сметы / КП
    estimates = serializers.SerializerMethodField()
    # Управляющая компания
    management_company_id = serializers.PrimaryKeyRelatedField(
        queryset=ManagementCompany.objects.all(), source='management_company', write_only=True, required=False, allow_null=True
    )
    management_company_name = serializers.SerializerMethodField()
    # Проблемные заявки
    problem_by_name = serializers.SerializerMethodField()
    # Регламентный срок (SLA) и автор заявки
    created_by_name = serializers.SerializerMethodField()
    sla_due_at = serializers.SerializerMethodField()
    sla_state = serializers.SerializerMethodField()
    sla_left_hours = serializers.SerializerMethodField()
    sla_hours = serializers.SerializerMethodField()
    # Подъезд и документы
    building_entrance_id = serializers.PrimaryKeyRelatedField(
        queryset=BuildingEntrance.objects.all(), source='building_entrance',
        required=False, allow_null=True
    )
    entrance_info = serializers.SerializerMethodField()
    has_act = serializers.SerializerMethodField()
    act_media = serializers.SerializerMethodField()
    # Контроль и перенос
    control_by_name = serializers.SerializerMethodField()
    controller_name = serializers.SerializerMethodField()
    postponed_by_name = serializers.SerializerMethodField()
    # Источник заявки
    order_source = serializers.SerializerMethodField()
    order_source_display = serializers.SerializerMethodField()
    # Отчёт мастера при закрытии («что сделано»)
    master_report = serializers.SerializerMethodField()
    master_report_at = serializers.SerializerMethodField()
    master_report_by = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            'id', 'number', 'order_type', 'client', 'client_id', 'client_info',
            'master', 'master_id', 'master_info', 'equipment', 'equipment_id',
            'building_id', 'region', 'region_id', 'region_info',
            'city', 'street_name', 'house_number', 'building_number', 'apartment', 'entrance', 'address',
            'latitude', 'longitude',
            'description', 'status', 'priority', 'cost', 'payment_type',
            'payment_type_display', 'is_paid', 'is_warranty',
            'photo_report_required', 'deadline',
            'client_available_from', 'client_available_to',
            'assigned_at', 'scheduled_at', 'accepted_at', 'started_at', 'paused_at',
            'completed_at', 'confirmed_at', 'confirmed_by',
            'helpers', 'history', 'media', 'issue_orders', 'used_materials', 'inventory_debts',
            'entrance_ip', 'entrance_access_code', 'entrance_programming_code',
            'parent_order', 'parent_order_id', 'linked_orders', 'estimates',
            'management_company_id', 'management_company_name',
            'is_problem', 'problem_reason', 'problem_at', 'problem_by', 'problem_by_name',
            'created_by', 'created_by_name', 'sla_due_at', 'sla_state', 'sla_left_hours', 'sla_hours',
            'late_reason',
            'building_entrance_id', 'entrance_info',
            'contract_required', 'contract_note', 'act_required', 'has_act', 'act_media',
            'is_on_control', 'control_reason', 'control_at', 'control_by', 'control_by_name',
            'controller', 'controller_name',
            'postpone_reason', 'postponed_at', 'postponed_by', 'postponed_by_name',
            'order_source', 'order_source_display',
            'master_report', 'master_report_at', 'master_report_by',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'number', 'assigned_at', 'accepted_at', 'started_at',
            'paused_at', 'completed_at', 'confirmed_at', 'confirmed_by',
            'created_at', 'updated_at', 'helpers', 'history', 'media', 'issue_orders',
            'latitude', 'longitude',
            'is_problem', 'problem_reason', 'problem_at', 'problem_by', 'problem_by_name',
            'created_by', 'sla_due_at',
            'is_on_control', 'control_reason', 'control_at', 'control_by',
            'controller', 'postpone_reason', 'postponed_at', 'postponed_by',
        ]

    def _completed_history(self, obj):
        """Запись истории о закрытии заявки («completed») — отчёт мастера.
        История обычно уже предзагружена (prefetch_related('history')),
        поэтому лишних запросов в списке не будет."""
        cached = getattr(obj, '_completed_hist_cache', 'none')
        if cached != 'none':
            return cached or None
        rows = []
        try:
            rows = [h for h in obj.history.all() if h.new_status == 'completed']
        except Exception:
            rows = []
        rows.sort(key=lambda h: h.changed_at, reverse=True)
        obj._completed_hist_cache = rows[0] if rows else None
        return obj._completed_hist_cache

    def get_master_report(self, obj):
        """Текст отчёта мастера при закрытии заявки (что сделано)."""
        h = self._completed_history(obj)
        if not h:
            return ''
        lines = []
        for ln in (h.notes or '').splitlines():
            t = ln.strip()
            # служебная строка про просрочку показывается отдельным полем
            if not t or t.startswith('⏰'):
                continue
            lines.append(t)
        return '\n'.join(lines)

    def get_master_report_at(self, obj):
        h = self._completed_history(obj)
        if h and h.changed_at:
            return h.changed_at.isoformat()
        return None

    def get_master_report_by(self, obj):
        h = self._completed_history(obj)
        user = getattr(h, 'changed_by', None) if h else None
        if not user:
            return ''
        return user.get_full_name() or user.username

    def get_entrance_info(self, obj):
        e = getattr(obj, 'building_entrance', None)
        if not e:
            return None
        b = e.building if e.building_id else None
        mc = ''
        if b:
            mc = getattr(b, 'management_company', '') or ''
            if not mc and getattr(b, 'management_company_fk_id', None):
                try:
                    mc = b.management_company_fk.name
                except Exception:
                    mc = ''
        return {
            'id': e.id,
            'number': e.number,
            'building': e.building_id,
            'address': str(b) if b else '',
            'apartment_from': e.apartment_from or None,
            'apartment_to': e.apartment_to or None,
            'ip_address': e.ip_address or None,
            'access_code': e.access_code or None,
            'programming_code': e.programming_code or None,
            'contact_name': e.contact_name or '',
            'contact_phone': e.contact_phone or '',
            'contact_role': e.contact_role or '',
            'management_company': mc,
        }

    def _act_list(self, obj):
        return [m for m in obj.media.all() if m.file_type == 'act']

    def get_has_act(self, obj):
        return bool(self._act_list(obj))

    def get_act_media(self, obj):
        out = []
        for m in self._act_list(obj):
            try:
                url = m.file.url
            except Exception:
                url = ''
            out.append({
                'id': m.id,
                'file': url,
                'uploaded_at': m.uploaded_at.isoformat() if m.uploaded_at else None,
                'uploaded_by': (m.uploaded_by.get_full_name() or m.uploaded_by.username) if m.uploaded_by else '',
            })
        return out

    @staticmethod
    def _user_display(u):
        if not u:
            return ''
        return u.get_full_name() or u.username

    def get_control_by_name(self, obj):
        return self._user_display(obj.control_by)

    def get_controller_name(self, obj):
        return self._user_display(obj.controller)

    def get_postponed_by_name(self, obj):
        return self._user_display(obj.postponed_by)

    def get_order_source(self, obj):
        if obj.building_entrance_id:
            return 'entrance'
        if obj.management_company_id:
            return 'uk'
        return 'apartment'

    def get_order_source_display(self, obj):
        return {
            'entrance': 'Подъезд',
            'uk': 'УК / ТСЖ',
            'apartment': 'Квартира',
        }.get(self.get_order_source(obj), '—')

    def get_client_info(self, obj):
        if obj.client:
            return {
                'id': obj.client.id,
                'full_name': obj.client.name,
                'phone': obj.client.phone,
                'address': obj.client.address,
            }
        return None

    def get_region_info(self, obj):
        if obj.region:
            return {
                'id': obj.region.id,
                'name': obj.region.name,
            }
        return None

    def get_master_info(self, obj):
        if obj.master:
            return {
                'id': obj.master.id,
                'full_name': obj.master.user.get_full_name() or obj.master.user.username,
                'phone': obj.master.phone,
            }
        return None

    def get_payment_type_display(self, obj):
        return obj.get_payment_type_display() if obj.payment_type else None

    def get_problem_by_name(self, obj):
        if obj.problem_by:
            return obj.problem_by.get_full_name() or obj.problem_by.username
        return ''

    # ── Регламентные сроки ───────────────────────────────────────────
    def get_created_by_name(self, obj):
        if obj.created_by:
            return obj.created_by.get_full_name() or obj.created_by.username
        return ''

    def _ensure_due(self, obj):
        if not obj.sla_due_at:
            from . import sla as sla_module
            sla_module.ensure_due_at(obj)
        return obj.sla_due_at

    def get_sla_due_at(self, obj):
        due = self._ensure_due(obj)
        return due.isoformat() if due else None

    def get_sla_state(self, obj):
        from . import sla as sla_module
        self._ensure_due(obj)
        return sla_module.sla_state(obj)

    def get_sla_left_hours(self, obj):
        from . import sla as sla_module
        self._ensure_due(obj)
        left = sla_module.sla_left_hours(obj)
        return round(left, 1) if left is not None else None

    def get_sla_hours(self, obj):
        from . import sla as sla_module
        return sla_module.sla_hours_for(obj.priority)

    def get_confirmed_by(self, obj):
        if obj.confirmed_by:
            return {
                'id': obj.confirmed_by.id,
                'username': obj.confirmed_by.username,
            }
        return None

    def get_helpers(self, obj):
        return [{'id': u.id, 'username': u.username, 'full_name': u.get_full_name() or u.username} for u in obj.helpers.all()]

    def get_issue_orders(self, obj):
        issue_orders = obj.issue_orders.all()
        result = []
        for io in issue_orders:
            result.append({
                'id': io.id,
                'master_name': io.master.user.get_full_name() or io.master.user.username if io.master else '',
                'status': io.status,
                'status_display': io.get_status_display(),
                'notes': io.notes,
                'issued_at': io.issued_at.isoformat() if io.issued_at else None,
                'received_at': io.received_at.isoformat() if io.received_at else None,
                'items': [{
                    'id': item.id,
                    'item_name': str(item.inventory_item),
                    'barcode': item.inventory_item.barcode,
                    'quantity_issued': item.quantity_issued,
                    'quantity_used': item.quantity_used,
                    'quantity_returned': item.quantity_returned,
                    'remaining': item.remaining,
                    'issued_serials': item.issued_serials or [],
                    'returned_serials': item.returned_serials or [],
                    'need_return_old': item.need_return_old,
                    'old_item_description': item.old_item_description,
                    'old_item_returned': item.old_item_returned,
                } for item in io.items.all()],
            })
        return result

    def get_inventory_debts(self, obj):
        """Долги мастера по оборудованию (старое/сломанное к возврату)"""
        debts = obj.inventory_debts.all()
        return [{
            'id': d.id,
            'master_id': d.master_id,
            'master_name': str(d.master) if d.master else '',
            'description': d.description,
            'serial_number': d.serial_number,
            'quantity': d.quantity,
            'is_returned': d.is_returned,
            'returned_at': d.returned_at.isoformat() if d.returned_at else None,
            'submitted_at': d.submitted_at.isoformat() if d.submitted_at else None,
            'submitted_by_name': d.submitted_by.get_full_name() or d.submitted_by.username if d.submitted_by else '',
            'accepted_by_name': d.accepted_by.get_full_name() or d.accepted_by.username if d.accepted_by else '',
            'condition': d.condition,
            'notes': d.notes,
        } for d in debts]

    def get_used_materials(self, obj):
        """Материалы, использованные в заявке (OrderMaterial — со склада и из ЗИП)"""
        materials = obj.ordermaterial_set.all()
        return [{
            'id': om.id,
            'inventory_item_id': om.item_id,
            'item_name': om.item.name,
            'item_barcode': om.item.barcode,
            'item_type': om.item.get_item_type_display(),
            'quantity': om.quantity,
            'source': om.source,
            'source_display': '🎒 ЗИП мастера' if om.source == 'master_zip' else '🏭 Со склада',
            'payment_type': om.payment_type,
            'payment_type_display': 'По гарантии' if om.payment_type == 'warranty' else 'За деньги',
            'price': str(om.price) if om.price else None,
            'used_at': om.used_at.isoformat() if om.used_at else None,
        } for om in materials]

    def _get_client_entrance(self, obj):
        """Находит подъезд клиента: сначала через client.entrance, потом через building + номер."""
        if hasattr(obj, '_entrance_cache'):
            return obj._entrance_cache
        entrance = None
        if obj.client and obj.client.entrance:
            entrance = obj.client.entrance
        elif obj.client and obj.client.building and obj.entrance:
            try:
                entrance = BuildingEntrance.objects.get(
                    building=obj.client.building,
                    number=int(obj.entrance)
                )
            except (ValueError, BuildingEntrance.DoesNotExist):
                entrance = None
        obj._entrance_cache = entrance
        return entrance

    def get_entrance_ip(self, obj):
        e = self._get_client_entrance(obj)
        return e.ip_address if e else None

    def get_entrance_access_code(self, obj):
        e = self._get_client_entrance(obj)
        return e.access_code if e else None

    def get_entrance_programming_code(self, obj):
        e = self._get_client_entrance(obj)
        return e.programming_code if e else None

    def get_parent_order(self, obj):
        if obj.parent_order:
            return {'id': obj.parent_order.id, 'number': obj.parent_order.number}
        return None

    def get_linked_orders(self, obj):
        """Дочерние заявки (объединённые в эту)."""
        return [{'id': o.id, 'number': o.number, 'status': o.status, 'address': o.address}
                for o in obj.linked_orders.all()]

    def get_estimates(self, obj):
        """Сметы / КП, привязанные к заявке."""
        return [{
            'id': e.id, 'number': e.number, 'name': e.name,
            'status': e.status, 'status_display': e.get_status_display(),
            'total': str(e.total), 'created_at': e.created_at.isoformat(),
        } for e in obj.estimates.all()]

    def get_management_company_name(self, obj):
        if obj.management_company:
            return obj.management_company.short_name or obj.management_company.name
        return None


class ReportSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)

    class Meta:
        model = Report
        fields = [
            'id', 'title', 'report_type', 'period_start', 
            'period_end', 'data', 'status', 'generated_at', 'created_by'
        ]
        read_only_fields = ['id', 'generated_at']


# Дополнительные сериализаторы для API

class OrderCreateSerializer(serializers.ModelSerializer):
    client_id = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(), source='client', required=False, allow_null=True
    )
    region_id = serializers.PrimaryKeyRelatedField(
        queryset=Region.objects.all(), source='region', required=False, allow_null=True
    )
    master_id = serializers.PrimaryKeyRelatedField(
        queryset=Master.objects.all(), source='master', required=False, allow_null=True
    )
    equipment_id = serializers.PrimaryKeyRelatedField(
        queryset=Equipment.objects.all(), source='equipment', required=False, allow_null=True
    )
    building_id = serializers.PrimaryKeyRelatedField(
        queryset=Building.objects.all(), source='building', required=False, allow_null=True
    )
    helper_ids = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), many=True, required=False, write_only=True
    )
    management_company_id = serializers.PrimaryKeyRelatedField(
        queryset=ManagementCompany.objects.all(), source='management_company', required=False, allow_null=True
    )
    building_entrance_id = serializers.PrimaryKeyRelatedField(
        queryset=BuildingEntrance.objects.all(), source='building_entrance',
        required=False, allow_null=True
    )

    class Meta:
        model = Order
        fields = [
            'order_type', 'client_id', 'master_id', 'equipment_id',
            'building_id', 'region_id', 'management_company_id', 'building_entrance_id',
            'city', 'street_name', 'house_number', 'building_number', 'apartment', 'entrance', 'address',
            'description', 'priority',
            'cost', 'payment_type', 'is_warranty', 'photo_report_required', 'deadline', 'scheduled_at',
            'contract_required', 'contract_note', 'act_required',
            'helper_ids'
        ]

    def create(self, validated_data):
        helper_ids = validated_data.pop('helper_ids', [])
        # Заявка по подъезду: клиента нет — подставляем адрес/район дома
        entrance = validated_data.get('building_entrance')
        if entrance and entrance.building_id:
            building = entrance.building
            if not validated_data.get('building'):
                validated_data['building'] = building
            if not validated_data.get('region') and building.region_id:
                validated_data['region'] = building.region
            if not validated_data.get('address'):
                parts = [str(building), f'подъезд №{entrance.number}']
                validated_data['address'] = ', '.join(p for p in parts if p)
        # Авто-заполняем building из клиента, если не передан
        if not validated_data.get('building'):
            client = validated_data.get('client')
            if client and client.building:
                validated_data['building'] = client.building
        order = Order.objects.create(**validated_data)
        if helper_ids:
            order.helpers.set(helper_ids)
        return order


class OrderStatusUpdateSerializer(serializers.ModelSerializer):
    notes = serializers.CharField(required=False, allow_blank=True, write_only=True)
    master_id = serializers.PrimaryKeyRelatedField(
        queryset=Master.objects.all(), source='master', required=False, allow_null=True
    )

    class Meta:
        model = Order
        fields = ['status', 'notes', 'master_id', 'cost', 'payment_type', 'late_reason']


class OrderUpdateSerializer(OrderStatusUpdateSerializer):
    """Полное редактирование заявки.

    Расширяет OrderStatusUpdateSerializer: смена статуса/мастера/стоимости
    продолжает работать из мобильного приложения, а веб-форма «Редактировать
    заявку» может менять клиента, тип, адрес, описание и приоритет.
    """
    client_id = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.all(), source='client', required=False, allow_null=True
    )
    region_id = serializers.PrimaryKeyRelatedField(
        queryset=Region.objects.all(), source='region', required=False, allow_null=True
    )
    equipment_id = serializers.PrimaryKeyRelatedField(
        queryset=Equipment.objects.all(), source='equipment', required=False, allow_null=True
    )
    building_id = serializers.PrimaryKeyRelatedField(
        queryset=Building.objects.all(), source='building', required=False, allow_null=True
    )
    management_company_id = serializers.PrimaryKeyRelatedField(
        queryset=ManagementCompany.objects.all(), source='management_company',
        required=False, allow_null=True
    )
    building_entrance_id = serializers.PrimaryKeyRelatedField(
        queryset=BuildingEntrance.objects.all(), source='building_entrance',
        required=False, allow_null=True
    )

    class Meta(OrderStatusUpdateSerializer.Meta):
        fields = OrderStatusUpdateSerializer.Meta.fields + [
            'order_type', 'client_id', 'region_id', 'equipment_id', 'building_id',
            'management_company_id', 'building_entrance_id', 'city', 'street_name', 'house_number',
            'building_number', 'apartment', 'entrance', 'address', 'description',
            'priority', 'photo_report_required', 'deadline', 'scheduled_at',
            'is_warranty', 'contract_required', 'contract_note', 'act_required',
        ]

    def update(self, instance, validated_data):
        # Если сменили клиента и не указали дом — подставляем дом из карточки клиента
        if validated_data.get('client') is not None and 'building' not in validated_data:
            client = validated_data['client']
            if client.building_id:
                validated_data['building'] = client.building
        return super().update(instance, validated_data)


class BuildingSerializer(serializers.ModelSerializer):
    region = RegionSerializer(read_only=True)
    region_id = serializers.PrimaryKeyRelatedField(queryset=Region.objects.all(), source='region', write_only=True)
    street_type_display = serializers.SerializerMethodField()
    equipment_type_display = serializers.SerializerMethodField()
    management_company_name = serializers.SerializerMethodField()

    class Meta:
        model = Building
        fields = ['id', 'region', 'region_id', 'city', 'district', 'street_type',
                  'street_type_display', 'street_name', 'house_number',
                  'building_number', 'liter', 'apartments_count', 'entrances_count',
                  'management_company', 'management_company_fk', 'management_company_name',
                  'equipment_type', 'equipment_type_display', 'equipment_list',
                  'programming_code', 'is_dormitory', 'dadata_verified', 'notes',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_street_type_display(self, obj):
        return obj.get_street_type_display()

    def get_equipment_type_display(self, obj):
        return obj.get_equipment_type_display() if obj.equipment_type else ''

    def get_management_company_name(self, obj):
        return obj.management_company_fk.name if obj.management_company_fk else ''


class BuildingDetailSerializer(BuildingSerializer):
    orders = serializers.SerializerMethodField()
    entrances = serializers.SerializerMethodField()
    systems = serializers.SerializerMethodField()

    class Meta(BuildingSerializer.Meta):
        fields = BuildingSerializer.Meta.fields + ['orders', 'entrances', 'systems']

    def get_orders(self, obj):
        orders = obj.orders.select_related('master__user').order_by('-created_at')
        return [{'id': o.id, 'number': o.number, 'order_type': o.order_type,
                 'order_type_display': o.get_order_type_display(), 'status': o.status,
                 'status_display': o.get_status_display(),
                 'master_name': o.master.user.get_full_name() or o.master.user.username if o.master else '—',
                 'created_at': o.created_at.isoformat()} for o in orders]

    def get_entrances(self, obj):
        entrances = obj.entrances.all().order_by('number')
        return [{'id': e.id, 'number': e.number, 'apartment_from': e.apartment_from,
                 'apartment_to': e.apartment_to, 'apartments_count': e.apartments_count,
                 'ip_address': e.ip_address, 'access_code': e.access_code,
                 'programming_code': e.programming_code, 'notes': e.notes} for e in entrances]

    def get_systems(self, obj):
        systems = obj.systems.filter(is_active=True)
        return [{'id': s.id, 'system_type': s.system_type,
                 'system_type_display': s.get_system_type_display(),
                 'tariff_id': s.tariff_id, 'tariff_name': s.tariff.name if s.tariff else '',
                 'monthly_amount': str(s.monthly_amount), 'notes': s.notes} for s in systems]


class BuildingSystemSerializer(serializers.ModelSerializer):
    system_type_display = serializers.CharField(source='get_system_type_display', read_only=True)
    tariff_name = serializers.SerializerMethodField()

    class Meta:
        model = BuildingSystem
        fields = ['id', 'building', 'system_type', 'system_type_display',
                  'tariff', 'tariff_name', 'monthly_amount', 'notes', 'is_active', 'created_at']
        read_only_fields = ['created_at']

    def get_tariff_name(self, obj):
        return obj.tariff.name if obj.tariff else ''


class TraccarSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = TraccarSettings
        fields = ['id', 'server_url', 'username', 'password', 'is_active', 'sync_interval_minutes',
                  'last_sync_at', 'last_error', 'updated_at']
        read_only_fields = ['id', 'updated_at', 'last_sync_at', 'last_error']
        extra_kwargs = {'password': {'write_only': True}}


class TraccarDeviceSerializer(serializers.ModelSerializer):
    master_name = serializers.SerializerMethodField()
    master_id = serializers.PrimaryKeyRelatedField(
        queryset=Master.objects.all(), source='master', write_only=True
    )
    display_id = serializers.SerializerMethodField()

    class Meta:
        model = TraccarDevice
        fields = ['id', 'master_id', 'master_name', 'internal_device_id', 'unique_id',
                  'display_id', 'device_name', 'last_latitude', 'last_longitude',
                  'last_speed', 'last_update', 'is_online', 'created_at']
        read_only_fields = ['id', 'last_latitude', 'last_longitude', 'last_speed', 'last_update', 'is_online', 'created_at']

    def get_master_name(self, obj):
        return str(obj.master)

    def get_display_id(self, obj):
        return f"#{obj.internal_device_id} / {obj.unique_id}"


class MasterStatsSerializer(serializers.Serializer):
    """Статистика по мастеру"""
    master_id = serializers.IntegerField()
    master_name = serializers.CharField()
    total_orders = serializers.IntegerField()
    completed_orders = serializers.IntegerField()
    overdue_orders = serializers.IntegerField()
    avg_completion_hours = serializers.FloatField()
    total_cost = serializers.DecimalField(max_digits=12, decimal_places=2)
    by_type = serializers.DictField()
    month = serializers.CharField()


class SystemSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SystemSettings
        fields = '__all__'
        read_only_fields = ['id', 'updated_at']


class SystemSettingsPublicSerializer(serializers.ModelSerializer):
    """Публичные настройки (без секретов) для шаблона КП"""
    class Meta:
        model = SystemSettings
        fields = ['cp_logo_url', 'cp_logo_file', 'cp_header_text', 'cp_footer_text',
                  'cp_signature_name', 'cp_signature_title', 'cp_validity_days',
                  'cp_color', 'cp_show_logo', 'cp_signature_file']


class InstructionSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = Instruction
        fields = ['id', 'title', 'category', 'category_display', 'description',
                  'pdf_file', 'pdf_url', 'file_size', 'is_active', 'order_num',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'file_size', 'created_at', 'updated_at']

    def get_pdf_url(self, obj):
        if obj.pdf_file:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.pdf_file.url)
        return None


class AppVersionSerializer(serializers.ModelSerializer):
    platform_display = serializers.CharField(source='get_platform_display', read_only=True)
    download_url = serializers.SerializerMethodField()
    # Явный дефолт: при загрузке через API без поля is_active версия должна быть активной
    is_active = serializers.BooleanField(default=True, required=False)

    class Meta:
        model = AppVersion
        # apk_file и is_active обязательны в fields — иначе DRF молча игнорирует
        # загружаемый файл и флаг активности при создании версии через API.
        fields = ['id', 'platform', 'platform_display', 'version', 'version_code',
                  'changelog', 'apk_file', 'file_size', 'file_hash',
                  'is_active', 'is_required', 'min_android_version',
                  'download_url', 'created_at']
        read_only_fields = ['id', 'created_at']

    def get_download_url(self, obj):
        if obj.apk_file:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(f'/api/app-versions/{obj.id}/download/')
        return None


class UserProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    username = serializers.CharField(write_only=True, required=False)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    # allow_blank — иначе у сотрудников без имени/фамилии сохранение падало с 400
    first_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    last_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    email = serializers.EmailField(write_only=True, required=False, allow_blank=True)
    permissions = serializers.JSONField(required=False, default=dict)
    # Блокировка учётной записи (не путать с is_on_shift — сменой)
    is_active = serializers.BooleanField(required=False)

    class Meta:
        model = UserProfile
        fields = ['id', 'user', 'role', 'access_scope', 'phone', 'is_on_shift', 'shift_started_at',
                  'username', 'password', 'first_name', 'last_name', 'email', 'is_active', 'permissions',
                  'photo']

    def create(self, validated_data):
        username = validated_data.pop('username', None)
        password = validated_data.pop('password', 'admin123')
        first_name = validated_data.pop('first_name', '')
        last_name = validated_data.pop('last_name', '')
        email = validated_data.pop('email', '')
        is_active = validated_data.pop('is_active', True)
        if not username:
            import random; username = f"user{random.randint(100, 999)}"
        user = User.objects.create_user(username=username, password=password, first_name=first_name, last_name=last_name, email=email)
        user.is_active = is_active
        role = validated_data.get('role', 'master')
        user.is_superuser = (role == 'admin')
        user.is_staff = (role in ['admin', 'dispatcher'])
        user.save()
        profile = UserProfile.objects.create(user=user, **validated_data)
        # Авто-создание Master для ролей master/installer
        if role in ('master', 'installer') and not hasattr(user, 'master_profile'):
            from .models import Master, Region
            region = Region.objects.first()
            Master.objects.create(user=user, phone=validated_data.get('phone', ''), region=region)
        return profile

    def update(self, instance, validated_data):
        username = validated_data.pop('username', None)
        password = validated_data.pop('password', None)
        first_name = validated_data.pop('first_name', None)
        last_name = validated_data.pop('last_name', None)
        email = validated_data.pop('email', None)
        is_active = validated_data.pop('is_active', None)
        user = instance.user
        if username: user.username = username
        if password: user.set_password(password)
        if first_name is not None: user.first_name = first_name
        if last_name is not None: user.last_name = last_name
        if email is not None: user.email = email
        if is_active is not None: user.is_active = is_active
        role = validated_data.get('role', instance.role)
        user.is_superuser = (role == 'admin')
        user.is_staff = (role in ['admin', 'dispatcher'])
        user.save()
        return super().update(instance, validated_data)


class WorkShiftSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = WorkShift
        fields = '__all__'
        read_only_fields = ['id', 'orders_total', 'orders_completed', 'total_cost',
                            'total_mileage_km', 'hours_worked', 'odometer_km',
                            'gps_km', 'orders_postponed', 'orders_not_done',
                            'auto_closed', 'auto_closed_at']

    def get_user_name(self, obj):
        return obj.user.get_full_name() or obj.user.username


class PushTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = PushToken
        fields = ['id', 'token', 'platform', 'is_active', 'created_at']
        read_only_fields = ['id', 'created_at']


# ══════════════════════════════════════════════════════════════════
# Склад и оборудование
# ══════════════════════════════════════════════════════════════════

class InventoryItemSerializer(serializers.ModelSerializer):
    item_type_display = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    total_value = serializers.SerializerMethodField()
    storage_location_info = serializers.SerializerMethodField()
    photo_display = serializers.SerializerMethodField()
    issued_qty = serializers.SerializerMethodField()
    issued_breakdown = serializers.SerializerMethodField()

    class Meta:
        model = InventoryItem
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_photo_display(self, obj):
        """Загруженное фото (абсолютный URL) или ссылка на фото производителя."""
        if obj.photo:
            request = self.context.get('request')
            url = obj.photo.url
            return request.build_absolute_uri(url) if request else url
        return obj.photo_url or ''

    def get_issued_qty(self, obj):
        """Сколько единиц сейчас «у сотрудников» (выдано − использовано − возвращено)."""
        total = 0
        for it in obj.issue_items.all():
            rem = (it.quantity_issued or 0) - (it.quantity_used or 0) - (it.quantity_returned or 0)
            if rem > 0:
                total += rem
        return total

    def get_issued_breakdown(self, obj):
        """Разбивка выданного по сотрудникам."""
        result = {}
        for it in obj.issue_items.all():
            rem = (it.quantity_issued or 0) - (it.quantity_used or 0) - (it.quantity_returned or 0)
            if rem <= 0:
                continue
            master = it.issue_order.master if it.issue_order else None
            if not master:
                continue
            user = getattr(master, 'user', None)
            name = ''
            if user:
                name = user.get_full_name() or user.username
            name = name or str(master)
            result[name] = result.get(name, 0) + rem
        return [{'master': k, 'qty': v} for k, v in result.items()]

    def create(self, validated_data):
        """При создании — авто-привязка к первой свободной ячейке, если не указана явно"""
        if not validated_data.get('storage_location'):
            # Ищем первую активную, не заполненную ячейку
            loc = StorageLocation.objects.filter(is_active=True).first()
            if not loc:
                # Если ячеек нет — создаём ячейку по умолчанию
                loc = StorageLocation.objects.create(
                    code='A-01-01',
                    zone='Основной склад',
                    rack='01',
                    shelf='01',
                    capacity=0,  # безлимит
                    is_active=True,
                )
            # Проверяем, не заполнена ли она
            if not loc.is_full:
                validated_data['storage_location'] = loc
        return super().create(validated_data)

    def get_item_type_display(self, obj):
        return obj.get_item_type_display()

    def get_status_display(self, obj):
        return obj.get_status_display()

    def get_total_value(self, obj):
        if obj.sale_price:
            return float(obj.sale_price) * obj.quantity
        return None

    def get_storage_location_info(self, obj):
        if obj.storage_location:
            return {
                'id': obj.storage_location.id,
                'code': obj.storage_location.code,
                'barcode': obj.storage_location.barcode,
                'zone': obj.storage_location.zone,
                'rack': obj.storage_location.rack,
                'shelf': obj.storage_location.shelf,
            }
        return None


class InventoryMovementSerializer(serializers.ModelSerializer):
    movement_type_display = serializers.SerializerMethodField()
    item_name = serializers.SerializerMethodField()
    master_name = serializers.SerializerMethodField()
    order_number = serializers.SerializerMethodField()
    performed_by_name = serializers.SerializerMethodField()
    supply_invoice_info = serializers.SerializerMethodField()

    class Meta:
        model = InventoryMovement
        fields = '__all__'
        read_only_fields = ['id', 'created_at']

    def get_movement_type_display(self, obj):
        return obj.get_movement_type_display()

    def get_item_name(self, obj):
        return str(obj.item) if obj.item else ''

    def get_master_name(self, obj):
        if obj.master:
            return obj.master.user.get_full_name() or obj.master.user.username
        return ''

    def get_order_number(self, obj):
        return obj.order.number if obj.order else ''

    def get_performed_by_name(self, obj):
        if obj.performed_by:
            return obj.performed_by.get_full_name() or obj.performed_by.username
        return ''

    def get_supply_invoice_info(self, obj):
        if obj.supply_invoice:
            return {
                'id': obj.supply_invoice.id,
                'invoice_number': obj.supply_invoice.invoice_number,
                'supplier_name': obj.supply_invoice.supplier.name,
            }
        return None


# ══════════════════════════════════════════════════════════════════
# Инструменты
# ══════════════════════════════════════════════════════════════════

class ToolSerializer(serializers.ModelSerializer):
    tool_type_display = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    holder_name = serializers.SerializerMethodField()

    class Meta:
        model = Tool
        fields = '__all__'
        read_only_fields = ['id', 'barcode', 'created_at', 'updated_at']

    def get_tool_type_display(self, obj):
        return obj.get_tool_type_display()

    def get_status_display(self, obj):
        return obj.get_status_display()

    def get_holder_name(self, obj):
        if obj.current_holder:
            return str(obj.current_holder)
        return ''


class ToolMovementSerializer(serializers.ModelSerializer):
    movement_type_display = serializers.SerializerMethodField()
    tool_name = serializers.SerializerMethodField()
    master_name = serializers.SerializerMethodField()
    performed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ToolMovement
        fields = '__all__'
        read_only_fields = ['id', 'created_at']

    def get_movement_type_display(self, obj):
        return obj.get_movement_type_display()

    def get_tool_name(self, obj):
        return str(obj.tool) if obj.tool else ''

    def get_master_name(self, obj):
        return str(obj.master) if obj.master else ''

    def get_performed_by_name(self, obj):
        return obj.performed_by.get_full_name() or obj.performed_by.username if obj.performed_by else ''


# ══════════════════════════════════════════════════════════════════
# Финансы
# ══════════════════════════════════════════════════════════════════

class PaymentSerializer(serializers.ModelSerializer):
    payment_method_display = serializers.SerializerMethodField()
    order_number = serializers.SerializerMethodField()
    received_by_name = serializers.SerializerMethodField()
    cashier_confirmed_by_name = serializers.SerializerMethodField()
    master_name = serializers.SerializerMethodField()
    client_name = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'cashier_confirmed', 'cashier_confirmed_at',
                            'cashier_confirmed_by', 'receipt']

    def get_payment_method_display(self, obj):
        return obj.get_payment_method_display()

    def get_order_number(self, obj):
        return obj.order.number if obj.order else ''

    def get_received_by_name(self, obj):
        if obj.received_by:
            return obj.received_by.get_full_name() or obj.received_by.username
        return ''

    def get_cashier_confirmed_by_name(self, obj):
        if obj.cashier_confirmed_by:
            return obj.cashier_confirmed_by.get_full_name() or obj.cashier_confirmed_by.username
        return ''

    def get_master_name(self, obj):
        m = obj.collected_by_master
        if m:
            return m.user.get_full_name() or m.user.username
        return ''

    def get_client_name(self, obj):
        if obj.order and obj.order.client:
            return obj.order.client.name
        return ''


class MasterSalarySerializer(serializers.ModelSerializer):
    master_name = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    total_revenue = serializers.FloatField(read_only=True)
    total_salary = serializers.FloatField(read_only=True)
    bonus = serializers.FloatField(read_only=True)
    deduction = serializers.FloatField(read_only=True)
    commission_percent = serializers.FloatField(read_only=True)

    class Meta:
        model = MasterSalary
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at', 'orders_total', 'orders_completed', 'total_revenue', 'total_salary']

    def get_master_name(self, obj):
        return obj.master.user.get_full_name() or obj.master.user.username if obj.master else ''

    def get_status_display(self, obj):
        return obj.get_status_display()


def _detect_attachment_type(filename):
    """Определяем тип вложения по расширению."""
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else '').lower()
    if ext in ('jpg', 'jpeg', 'png', 'gif', 'webp', 'heic', 'bmp'):
        return 'image'
    if ext in ('m4a', 'aac', 'mp3', 'wav', 'ogg', 'opus', 'amr', 'caf', '3gp'):
        return 'audio'
    return 'file'


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.SerializerMethodField()
    sender_photo = serializers.SerializerMethodField()
    recipient_name = serializers.SerializerMethodField()
    unread = serializers.SerializerMethodField()
    attachment_url = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ['id', 'sender', 'sender_name', 'sender_photo', 'recipient', 'recipient_name',
                  'is_broadcast', 'text', 'read_by', 'created_at', 'unread',
                  'attachment', 'attachment_url', 'attachment_type', 'attachment_name',
                  'attachment_size', 'attachment_duration']
        read_only_fields = ['id', 'sender', 'created_at', 'read_by', 'attachment_url']
        extra_kwargs = {'attachment': {'write_only': True, 'required': False}}

    def validate(self, attrs):
        text = (attrs.get('text') or '').strip()
        has_attachment = bool(attrs.get('attachment')) or bool(getattr(self.instance, 'attachment', None))
        if not text and not has_attachment:
            raise serializers.ValidationError({'text': 'Введите текст или прикрепите файл'})
        return attrs

    def create(self, validated_data):
        upload = validated_data.get('attachment')
        if upload:
            validated_data['attachment_name'] = getattr(upload, 'name', '')[:255]
            validated_data['attachment_size'] = getattr(upload, 'size', 0) or 0
            if not validated_data.get('attachment_type'):
                validated_data['attachment_type'] = _detect_attachment_type(validated_data['attachment_name'])
        return super().create(validated_data)

    def get_sender_name(self, obj):
        return obj.sender.get_full_name() or obj.sender.username

    def get_sender_photo(self, obj):
        try:
            prof = obj.sender.profile
            photo = getattr(prof, 'photo', None) or getattr(prof, 'avatar', None)
            if photo:
                request = self.context.get('request')
                url = photo.url
                return request.build_absolute_uri(url) if request else url
        except Exception:
            pass
        return ''

    def get_recipient_name(self, obj):
        if obj.recipient:
            return obj.recipient.get_full_name() or obj.recipient.username
        return 'Всем'

    def get_unread(self, obj):
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            return request.user not in obj.read_by.all()
        return False

    def get_attachment_url(self, obj):
        if not obj.attachment:
            return ''
        request = self.context.get('request')
        url = obj.attachment.url
        return request.build_absolute_uri(url) if request else url


# ══════════════════════════════════════════════════════════════════
# Сметы и КП — сериализаторы
# ══════════════════════════════════════════════════════════════════

class LegalEntityBankAccountSerializer(serializers.ModelSerializer):
    legal_entity_name = serializers.SerializerMethodField()

    class Meta:
        model = LegalEntityBankAccount
        fields = ['id', 'legal_entity', 'legal_entity_name', 'title', 'bank_name',
                  'settlement_account', 'bik', 'corr_account', 'is_default', 'is_active',
                  'created_at']
        read_only_fields = ['id', 'created_at']

    def get_legal_entity_name(self, obj):
        return obj.legal_entity.short_name or obj.legal_entity.name if obj.legal_entity else ''


class LegalEntitySerializer(serializers.ModelSerializer):
    bank_accounts = LegalEntityBankAccountSerializer(many=True, read_only=True)

    class Meta:
        model = LegalEntity
        fields = '__all__'


class EstimateServiceSerializer(serializers.ModelSerializer):
    margin_percent = serializers.ReadOnlyField()
    category_display = serializers.CharField(source='get_category_display', read_only=True)

    class Meta:
        model = EstimateService
        fields = ['id', 'name', 'category', 'category_display', 'unit', 'cost_price',
                  'sale_price', 'installer_salary', 'margin_percent', 'notes', 'is_active',
                  'created_at', 'updated_at']


class EstimateItemSerializer(serializers.ModelSerializer):
    item_type_display = serializers.CharField(source='get_item_type_display', read_only=True)

    class Meta:
        model = EstimateItem
        fields = ['id', 'estimate', 'item_type', 'item_type_display', 'inventory_item',
                  'service', 'name', 'unit', 'quantity', 'cost_price', 'sale_price',
                  'discount', 'total_price', 'installer_salary', 'ugol_applied', 'order_num']


class EstimateEventSerializer(serializers.ModelSerializer):
    event_type_display = serializers.CharField(source='get_event_type_display', read_only=True)
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = EstimateEvent
        fields = ['id', 'event_type', 'event_type_display', 'comment', 'user', 'user_name', 'created_at']
        read_only_fields = fields

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name() or obj.user.username
        return ''


class CommercialEstimateSerializer(serializers.ModelSerializer):
    items = EstimateItemSerializer(many=True, read_only=True)
    events = EstimateEventSerializer(many=True, read_only=True)
    client_name = serializers.SerializerMethodField()
    legal_entity_name = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    management_company_name = serializers.SerializerMethodField()
    is_legal_client = serializers.BooleanField(read_only=True)
    needs_director_approval = serializers.SerializerMethodField()
    director_approved_by_name = serializers.SerializerMethodField()
    payment_confirmed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CommercialEstimate
        fields = ['id', 'number', 'name', 'client', 'client_name', 'legal_entity',
                  'legal_entity_name', 'order', 'management_company', 'management_company_name',
                  'status', 'status_display', 'discount',
                  'commission', 'dealer_fee', 'unexpected_costs', 'delivery_type',
                  'delivery_cost', 'tax_type', 'tax_rate', 'employee', 'employee_phone',
                  'total_materials', 'total_services', 'subtotal', 'total', 'total_cost',
                  'total_vat', 'total_ugol', 'profit',
                  'cost_materials', 'cost_services', 'dealer_amount', 'commission_amount',
                  'ugol_enabled', 'ugol_percent', 'ugol_apply_to',
                  'note', 'items', 'created_by', 'created_by_name',
                  'created_at', 'updated_at',
                  # жизненный цикл
                  'is_legal_client', 'needs_director_approval', 'requires_director_approval',
                  'director_approved_by', 'director_approved_by_name', 'director_approved_at',
                  'director_comment', 'sent_to_client_at', 'client_approved_at',
                  'client_approved_name',
                  'invoice_number', 'invoice_date', 'invoice_created_at', 'invoice_amount',
                  'payment_confirmed_by', 'payment_confirmed_by_name', 'payment_confirmed_at',
                  'paid_amount', 'payment_comment',
                  'work_started_at', 'completed_at',
                  'act_number', 'act_date', 'upd_number', 'upd_date',
                  'events']
        read_only_fields = ['id', 'number', 'created_by', 'created_at', 'updated_at',
                            'requires_director_approval', 'director_approved_by',
                            'director_approved_at', 'director_comment', 'sent_to_client_at',
                            'client_approved_at', 'client_approved_name',
                            'invoice_number', 'invoice_date', 'invoice_created_at', 'invoice_amount',
                            'payment_confirmed_by', 'payment_confirmed_at', 'paid_amount',
                            'payment_comment', 'work_started_at', 'completed_at',
                            'act_number', 'act_date', 'upd_number', 'upd_date']

    def get_needs_director_approval(self, obj):
        return obj.needs_director_approval()

    def get_director_approved_by_name(self, obj):
        if obj.director_approved_by:
            return obj.director_approved_by.get_full_name() or obj.director_approved_by.username
        return ''

    def get_payment_confirmed_by_name(self, obj):
        if obj.payment_confirmed_by:
            return obj.payment_confirmed_by.get_full_name() or obj.payment_confirmed_by.username
        return ''

    def get_client_name(self, obj):
        if obj.client:
            return obj.client.name
        return None

    def get_legal_entity_name(self, obj):
        if obj.legal_entity:
            return obj.legal_entity.short_name or obj.legal_entity.name
        return None

    def get_created_by_name(self, obj):
        if obj.created_by:
            return obj.created_by.get_full_name() or obj.created_by.username
        return None

    def get_management_company_name(self, obj):
        if obj.management_company:
            return obj.management_company.short_name or obj.management_company.name
        return None


# ══════════════════════════════════════════════════════════════════
# Склад v2: Поставщики, Накладные, Штрих-коды
# ══════════════════════════════════════════════════════════════════

class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = '__all__'
        read_only_fields = ['id', 'created_at']


class SupplyInvoiceItemSerializer(serializers.ModelSerializer):
    item_name = serializers.SerializerMethodField()
    item_barcode = serializers.SerializerMethodField()
    item_type_display = serializers.SerializerMethodField()
    shortage = serializers.SerializerMethodField()
    ordered_total = serializers.SerializerMethodField()
    received_total = serializers.SerializerMethodField()

    class Meta:
        model = SupplyInvoiceItem
        fields = ['id', 'invoice', 'inventory_item', 'item_name', 'item_barcode',
                  'item_type_display', 'quantity_ordered', 'quantity_received',
                  'unit_price', 'shortage', 'ordered_total', 'received_total', 'notes']
        read_only_fields = ['id']

    def get_item_name(self, obj):
        return str(obj.inventory_item) if obj.inventory_item else ''

    def get_item_barcode(self, obj):
        return obj.inventory_item.barcode if obj.inventory_item else ''

    def get_item_type_display(self, obj):
        return obj.inventory_item.get_item_type_display() if obj.inventory_item else ''

    def get_shortage(self, obj):
        return obj.shortage

    def get_ordered_total(self, obj):
        return obj.ordered_total

    def get_received_total(self, obj):
        return obj.received_total


class SupplyInvoiceSerializer(serializers.ModelSerializer):
    items = SupplyInvoiceItemSerializer(many=True, read_only=True)
    supplier_name = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    received_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SupplyInvoice
        fields = ['id', 'supplier', 'supplier_name', 'invoice_number', 'invoice_date',
                  'status', 'status_display', 'received_by', 'received_by_name',
                  'received_at', 'total_ordered', 'total_received', 'notes',
                  'items', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_supplier_name(self, obj):
        return obj.supplier.name if obj.supplier else ''

    def get_status_display(self, obj):
        return obj.get_status_display()

    def get_received_by_name(self, obj):
        if obj.received_by:
            return obj.received_by.get_full_name() or obj.received_by.username
        return ''


class SupplyInvoiceCreateSerializer(serializers.Serializer):
    """Для создания накладной с позициями одним запросом"""
    supplier_id = serializers.IntegerField()
    invoice_number = serializers.CharField()
    invoice_date = serializers.DateField()
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    items = serializers.ListField(child=serializers.DictField())


class SupplyInvoiceReceiveSerializer(serializers.Serializer):
    """Для приёмки товара: обновление quantity_received по позициям"""
    items = serializers.ListField(child=serializers.DictField())


# ══════════════════════════════════════════════════════════════════
# Склад v3: Расходный ордер, заявка на закупку
# ══════════════════════════════════════════════════════════════════

class IssueOrderItemSerializer(serializers.ModelSerializer):
    item_name = serializers.SerializerMethodField()
    item_barcode = serializers.SerializerMethodField()
    remaining = serializers.SerializerMethodField()
    source_display = serializers.SerializerMethodField()

    class Meta:
        model = IssueOrderItem
        fields = '__all__'
        read_only_fields = ['id']

    def get_item_name(self, obj):
        return str(obj.inventory_item) if obj.inventory_item else ''

    def get_item_barcode(self, obj):
        return obj.inventory_item.barcode if obj.inventory_item else ''

    def get_remaining(self, obj):
        return obj.remaining

    def get_source_display(self, obj):
        return obj.get_source_display()


class IssueOrderSerializer(serializers.ModelSerializer):
    items = IssueOrderItemSerializer(many=True, read_only=True)
    master_name = serializers.SerializerMethodField()
    issued_by_name = serializers.SerializerMethodField()
    confirmed_by_name = serializers.SerializerMethodField()
    order_number = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()

    class Meta:
        model = IssueOrder
        fields = '__all__'
        read_only_fields = ['id', 'issued_at', 'received_at', 'completed_at', 'issued_by', 'confirmed_by']

    def get_master_name(self, obj):
        if obj.master:
            return obj.master.user.get_full_name() or obj.master.user.username
        return ''

    def get_issued_by_name(self, obj):
        if obj.issued_by:
            return obj.issued_by.get_full_name() or obj.issued_by.username
        return ''

    def get_confirmed_by_name(self, obj):
        if obj.confirmed_by:
            return obj.confirmed_by.get_full_name() or obj.confirmed_by.username
        return ''

    def get_order_number(self, obj):
        return obj.order.number if obj.order else ''

    def get_status_display(self, obj):
        return obj.get_status_display()


class IssueOrderCreateSerializer(serializers.Serializer):
    """Создание расходного ордера с позициями"""
    order_id = serializers.IntegerField(required=False, allow_null=True)
    master_id = serializers.IntegerField()
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    items = serializers.ListField(child=serializers.DictField())


class PurchaseRequestItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseRequestItem
        fields = '__all__'
        read_only_fields = ['id']


class PurchaseRequestSerializer(serializers.ModelSerializer):
    items = PurchaseRequestItemSerializer(many=True, read_only=True)
    status_display = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseRequest
        fields = '__all__'
        read_only_fields = ['id', 'number', 'created_at', 'updated_at']

    def get_status_display(self, obj):
        return obj.get_status_display()

    def get_created_by_name(self, obj):
        if obj.created_by:
            return obj.created_by.get_full_name() or obj.created_by.username
        return ''


# ══════════════════════════════════════════════════════════════════
# Комментарии к заявкам (диалоги)
# ══════════════════════════════════════════════════════════════════

class OrderCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()

    class Meta:
        model = OrderComment
        fields = ['id', 'order', 'author', 'author_name', 'text', 'event_type', 'created_at']
        read_only_fields = ['id', 'created_at']

    def get_author_name(self, obj):
        return obj.author.get_full_name() or obj.author.username


# ══════════════════════════════════════════════════════════════════
# Сериализаторы для ЕРЦ
# ══════════════════════════════════════════════════════════════════

class ErcAccountSerializer(serializers.ModelSerializer):
    last_payment = serializers.SerializerMethodField()
    billing_records_count = serializers.SerializerMethodField()

    class Meta:
        model = ErcAccount
        fields = ['id', 'account_number', 'full_name', 'address', 'residents_count',
                  'is_active', 'last_payment', 'billing_records_count', 'created_at', 'updated_at']

    def get_last_payment(self, obj):
        last = obj.billing_records.order_by('-period').first()
        if last:
            return {
                'period': last.period.strftime('%Y-%m'),
                'paid': str(last.paid),
                'paid_percent': str(last.paid_percent),
            }
        return None

    def get_billing_records_count(self, obj):
        return obj.billing_records.count()


class ErcBillingRecordSerializer(serializers.ModelSerializer):
    account_number = serializers.CharField(source='account.account_number', read_only=True)
    account_name = serializers.CharField(source='account.full_name', read_only=True)

    class Meta:
        model = ErcBillingRecord
        fields = ['id', 'account', 'account_number', 'account_name', 'period',
                  'balance_start', 'charged', 'charged_no_benefits',
                  'paid', 'paid_percent', 'balance_end', 'credit', 'imported_at']


# ══════════════════════════════════════════════════════════════════
# StorageLocation
# ══════════════════════════════════════════════════════════════════

class StorageLocationSerializer(serializers.ModelSerializer):
    items_count = serializers.SerializerMethodField()
    is_full = serializers.SerializerMethodField()
    free_space = serializers.SerializerMethodField()

    class Meta:
        model = StorageLocation
        fields = ['id', 'code', 'barcode', 'zone', 'rack', 'shelf',
                  'capacity', 'is_active', 'notes',
                  'items_count', 'is_full', 'free_space',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'barcode', 'created_at', 'updated_at']

    def get_items_count(self, obj):
        return obj.items.count()

    def get_is_full(self, obj):
        return obj.is_full

    def get_free_space(self, obj):
        if obj.capacity <= 0:
            return None  # безлимит
        return max(0, obj.capacity - obj.items.count())


class StorageLocationDetailSerializer(StorageLocationSerializer):
    """Расширенный сериализатор с перечнем товаров в ячейке"""
    items = serializers.SerializerMethodField()

    class Meta(StorageLocationSerializer.Meta):
        fields = StorageLocationSerializer.Meta.fields + ['items']

    def get_items(self, obj):
        items = obj.items.select_related('storage_location').all()
        return [{
            'id': item.id,
            'name': item.name,
            'barcode': item.barcode,
            'serial_number': item.serial_number,
            'model_name': item.model_name,
            'item_type': item.item_type,
            'item_type_display': item.get_item_type_display(),
            'quantity': item.quantity,
            'cost_price': str(item.cost_price) if item.cost_price else None,
            'sale_price': str(item.sale_price) if item.sale_price else None,
            'status': item.status,
            'status_display': item.get_status_display(),
        } for item in items]


# ══════════════════════════════════════════════════════════════════
# Исходящие накладные (УПД)
# ══════════════════════════════════════════════════════════════════

class OutgoingInvoiceItemSerializer(serializers.ModelSerializer):
    item_name = serializers.SerializerMethodField()
    item_barcode = serializers.SerializerMethodField()
    item_unit = serializers.SerializerMethodField()

    class Meta:
        model = OutgoingInvoiceItem
        fields = ['id', 'invoice', 'inventory_item', 'item_name', 'item_barcode',
                  'item_unit', 'quantity', 'unit_price', 'amount', 'vat_rate', 'notes']
        read_only_fields = ['id', 'amount']

    def get_item_name(self, obj):
        return str(obj.inventory_item) if obj.inventory_item else ''

    def get_item_barcode(self, obj):
        return obj.inventory_item.barcode if obj.inventory_item else ''

    def get_item_unit(self, obj):
        return obj.inventory_item.unit if obj.inventory_item else 'шт.'


class OutgoingInvoiceSerializer(serializers.ModelSerializer):
    items = OutgoingInvoiceItemSerializer(many=True, read_only=True)
    from_legal_name = serializers.SerializerMethodField()
    to_client_name = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    issued_by_name = serializers.SerializerMethodField()
    date = serializers.DateField(read_only=True)

    class Meta:
        model = OutgoingInvoice
        fields = ['id', 'number', 'date', 'status', 'status_display',
                  'from_legal', 'from_legal_name',
                  'to_client', 'to_client_name',
                  'basis', 'issued_by', 'issued_by_name',
                  'received_by_name', 'total_amount', 'total_vat',
                  'notes', 'items', 'created_at', 'updated_at']
        read_only_fields = ['id', 'number', 'created_at', 'updated_at']

    def get_from_legal_name(self, obj):
        return obj.from_legal.short_name or obj.from_legal.name if obj.from_legal else ''

    def get_to_client_name(self, obj):
        return obj.to_client.name if obj.to_client else ''

    def get_status_display(self, obj):
        return obj.get_status_display()

    def get_issued_by_name(self, obj):
        if obj.issued_by:
            return obj.issued_by.get_full_name() or obj.issued_by.username
        return ''


class OutgoingInvoiceCreateSerializer(serializers.Serializer):
    """Создание УПД с позициями"""
    from_legal_id = serializers.IntegerField()
    to_client_id = serializers.IntegerField()
    basis = serializers.CharField(required=False, allow_blank=True, default='')
    received_by_name = serializers.CharField(required=False, allow_blank=True, default='')
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    items = serializers.ListField(child=serializers.DictField())




# ════════════════════════════════════════════════════════════
# Asterisk PBX сериализаторы
# ════════════════════════════════════════════════════════════

class AsteriskSipPeerSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.username', read_only=True, allow_null=True)

    class Meta:
        model = AsteriskSipPeer
        fields = '__all__'
        extra_kwargs = {'secret': {'write_only': True}}


class AsteriskTrunkSerializer(serializers.ModelSerializer):
    routes_count = serializers.SerializerMethodField()

    class Meta:
        model = AsteriskTrunk
        fields = '__all__'
        extra_kwargs = {'secret': {'write_only': True}}

    def get_routes_count(self, obj):
        return obj.routes.count()


class AsteriskRouteSerializer(serializers.ModelSerializer):
    trunk_name = serializers.CharField(source='trunk.name', read_only=True, allow_null=True)

    class Meta:
        model = AsteriskRoute
        fields = '__all__'


class AsteriskIvrOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AsteriskIvrOption
        fields = '__all__'


class AsteriskIvrSerializer(serializers.ModelSerializer):
    options = AsteriskIvrOptionSerializer(many=True, read_only=True)

    class Meta:
        model = AsteriskIvr
        fields = '__all__'


class AsteriskVoicemailSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.username', read_only=True, allow_null=True)

    class Meta:
        model = AsteriskVoicemail
        fields = '__all__'
        extra_kwargs = {'password': {'write_only': True}}


class AsteriskCallRecordingSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source='client.name', read_only=True, allow_null=True)

    class Meta:
        model = AsteriskCallRecording
        fields = '__all__'


class CallLogSerializer(serializers.ModelSerializer):
    """Сериализатор записи звонка"""
    direction_display = serializers.CharField(source='get_direction_display', read_only=True)
    call_type_display = serializers.CharField(source='get_call_type_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    client_name = serializers.CharField(source='client.name', read_only=True, allow_null=True)

    class Meta:
        model = CallLog
        fields = '__all__'


class AuditLogSerializer(serializers.ModelSerializer):
    """Журнал действий сотрудников"""
    user_name = serializers.SerializerMethodField()
    action_display = serializers.CharField(source='get_action_display', read_only=True)
    action_label = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = ['id', 'user', 'user_name', 'action', 'action_display', 'action_label',
                  'model_name', 'object_id', 'object_repr', 'details',
                  'ip_address', 'path', 'method', 'user_agent', 'created_at']

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name() or obj.user.username
        return 'Система'

    def get_action_label(self, obj):
        """Подпись под-действия: «Назначение мастера», «Подтверждение выполнения»…"""
        details = obj.details or {}
        return details.get('action_label') or ''


# ══════════════════════════════════════════════════════════════════
# Запрос возврата / Ордер приёмки
# ══════════════════════════════════════════════════════════════════

class ReturnRequestSerializer(serializers.ModelSerializer):
    master_name = serializers.SerializerMethodField()
    requested_by_name = serializers.SerializerMethodField()
    item_name = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    item_type_display = serializers.CharField(source='get_item_type_display', read_only=True)

    class Meta:
        model = ReturnRequest
        fields = ['id', 'master', 'master_name', 'requested_by', 'requested_by_name',
                  'item_type', 'item_type_display', 'inventory_item', 'tool',
                  'item_name', 'quantity', 'serial_number', 'status', 'status_display',
                  'notes', 'created_at', 'updated_at']

    def get_master_name(self, obj):
        return obj.master.user.get_full_name() or obj.master.user.username if obj.master else ''

    def get_requested_by_name(self, obj):
        if obj.requested_by:
            return obj.requested_by.get_full_name() or obj.requested_by.username
        return ''

    def get_item_name(self, obj):
        if obj.inventory_item:
            return obj.inventory_item.name
        if obj.tool:
            return f'{obj.tool.get_tool_type_display()} {obj.tool.name}'
        return '—'


class ReturnOrderItemSerializer(serializers.ModelSerializer):
    condition_display = serializers.CharField(source='get_condition_display', read_only=True)
    item_type_display = serializers.CharField(source='get_item_type_display', read_only=True)

    class Meta:
        model = ReturnOrderItem
        fields = ['id', 'return_order', 'return_request', 'item_type', 'item_type_display',
                  'inventory_item', 'tool', 'name', 'quantity', 'quantity_accepted',
                  'serial_number', 'condition', 'condition_display', 'notes']


class ReturnOrderSerializer(serializers.ModelSerializer):
    master_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    items = ReturnOrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = ReturnOrder
        fields = ['id', 'master', 'master_name', 'created_by', 'created_by_name',
                  'status', 'status_display', 'notes', 'items',
                  'created_at', 'completed_at']

    def get_master_name(self, obj):
        return obj.master.user.get_full_name() or obj.master.user.username if obj.master else ''

    def get_created_by_name(self, obj):
        if obj.created_by:
            return obj.created_by.get_full_name() or obj.created_by.username
        return ''
