from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('main', '0101_client_comment'),
    ]

    operations = [
        migrations.AddField(
            model_name='buildingentrance',
            name='contact_name',
            field=models.CharField(blank=True, max_length=200, verbose_name='Старший/контакт (ФИО)'),
        ),
        migrations.AddField(
            model_name='buildingentrance',
            name='contact_phone',
            field=models.CharField(blank=True, max_length=50, verbose_name='Телефон контакта'),
        ),
        migrations.AddField(
            model_name='buildingentrance',
            name='contact_role',
            field=models.CharField(blank=True, max_length=50, verbose_name='Роль контакта'),
        ),
        migrations.CreateModel(
            name='AddressBaseRow',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('source_file', models.CharField(max_length=255, verbose_name='Файл-источник')),
                ('source_sheet', models.CharField(blank=True, max_length=100, verbose_name='Лист')),
                ('source_row', models.PositiveIntegerField(default=0, verbose_name='Строка в файле')),
                ('raw_text', models.TextField(blank=True, verbose_name='Исходный текст (ФИО/адрес/панель)')),
                ('settlement', models.CharField(blank=True, max_length=200, verbose_name='Населённый пункт')),
                ('street', models.CharField(blank=True, max_length=300, verbose_name='Улица')),
                ('house', models.CharField(blank=True, max_length=50, verbose_name='Дом')),
                ('building_number', models.CharField(blank=True, max_length=30, verbose_name='Корпус/строение')),
                ('liter', models.CharField(blank=True, max_length=10, verbose_name='Литера')),
                ('entrance_hint', models.CharField(blank=True, max_length=50, verbose_name='№ подъезда (из файла)')),
                ('apartment_from', models.PositiveIntegerField(blank=True, null=True, verbose_name='Квартиры с')),
                ('apartment_to', models.PositiveIntegerField(blank=True, null=True, verbose_name='Квартиры по')),
                ('apartments_in_range', models.PositiveIntegerField(blank=True, null=True, verbose_name='Квартир в диапазоне')),
                ('apartments_total', models.PositiveIntegerField(blank=True, null=True, verbose_name='Всего квартир в доме')),
                ('entrances_count', models.PositiveIntegerField(blank=True, null=True, verbose_name='Подъездов в доме')),
                ('served_count', models.PositiveIntegerField(blank=True, null=True, verbose_name='Обслуживается квартир')),
                ('contact_name', models.CharField(blank=True, max_length=200, verbose_name='ФИО старшего')),
                ('contact_phone', models.CharField(blank=True, max_length=50, verbose_name='Телефон старшего')),
                ('contact_role', models.CharField(blank=True, max_length=50, verbose_name='Роль контакта')),
                ('contact_apartment', models.CharField(blank=True, max_length=20, verbose_name='Квартира контакта')),
                ('panel_brand', models.CharField(blank=True, max_length=100, verbose_name='Бренд панели')),
                ('panel_model', models.CharField(blank=True, max_length=100, verbose_name='Модель панели')),
                ('panel_ip', models.CharField(blank=True, max_length=100, verbose_name='IP панели')),
                ('panel_code', models.CharField(blank=True, max_length=100, verbose_name='Код панели')),
                ('equipment_raw', models.CharField(blank=True, max_length=300, verbose_name='Оборудование (сырое)')),
                ('tariff_current', models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, verbose_name='Актуальный тариф')),
                ('tariff_date', models.DateField(blank=True, null=True, verbose_name='Тариф действует с')),
                ('tariff_history', models.TextField(blank=True, verbose_name='История тарифов (сырая)')),
                ('management_type', models.CharField(blank=True, max_length=10, verbose_name='Тип УК')),
                ('management_name', models.CharField(blank=True, max_length=300, verbose_name='Название УК')),
                ('excluded_raw', models.TextField(blank=True, verbose_name='Нет квартир/должники')),
                ('notes_raw', models.TextField(blank=True, verbose_name='Примечания')),
                ('building_comment', models.TextField(blank=True, verbose_name='Сформированный комментарий дома')),
                ('status', models.CharField(choices=[('new', 'Новая'), ('applied', 'Применена'), ('skipped', 'Пропущена'), ('conflict', 'Конфликт')], default='new', max_length=20, verbose_name='Статус')),
                ('imported_at', models.DateTimeField(auto_now_add=True, verbose_name='Импортирована')),
                ('applied_at', models.DateTimeField(blank=True, null=True, verbose_name='Применена')),
                ('applied_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='address_base_rows_applied', to=settings.AUTH_USER_MODEL, verbose_name='Применил')),
                ('building', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='address_base_rows', to='main.building', verbose_name='Дом')),
                ('entrance', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='address_base_rows', to='main.buildingentrance', verbose_name='Подъезд')),
            ],
            options={
                'verbose_name': 'Строка адресной базы',
                'verbose_name_plural': 'Строки адресной базы',
                'ordering': ['source_file', 'source_sheet', 'source_row'],
                'indexes': [
                    models.Index(fields=['settlement', 'street', 'house', 'building_number'], name='main_addres_settle_idx'),
                    models.Index(fields=['status'], name='main_addres_status_idx'),
                ],
            },
        ),
    ]
