import React, { useState, useEffect } from 'react';
import {
  Typography, Card, Descriptions, Tag, Space, Button, Divider, Table,
  message, Spin, Modal, Form, Input, InputNumber, Select, Popconfirm,
  Alert, Row, Col, Checkbox,
} from 'antd';
import {
  ArrowLeftOutlined, EditOutlined, PlusOutlined, DeleteOutlined,
  ApartmentOutlined, LinkOutlined, DollarOutlined, EnvironmentOutlined,
} from '@ant-design/icons';
import { useNavigate, useParams, Link } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { can } from '../../utils/access';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

const SYSTEM_TYPES: Record<string, string> = {
  intercom: 'Домофон', cctv: 'Видеонаблюдение', access_control: 'СКУД',
  dispatch: 'Диспетчеризация', auskue: 'АУСКУЭ', gate: 'Ворота',
  barrier: 'Шлагбаум', fire_alarm: 'Пож.сигнализация',
  elevator_dispatch: 'Лифты', other: 'Другое',
};

const BuildingDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  // Объединение домов — только для тех, кто управляет домами
  const canMergeBuildings = can(user, 'buildings_manage');
  const [building, setBuilding] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [editModalOpen, setEditModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm();
  const [regions, setRegions] = useState<any[]>([]);
  const [companies, setCompanies] = useState<any[]>([]);
  const [tariffs, setTariffs] = useState<any[]>([]);
  const [tariffSummary, setTariffSummary] = useState<any>(null);
  const [payStats, setPayStats] = useState<any>(null);
  const [payPeriod, setPayPeriod] = useState<string>('');

  const monthLabel = (p: string) => {
    const parts = String(p).split('-');
    return `${String(Number(parts[1])).padStart(2, '0')}.${parts[0]}`;
  };

  const fetchPayStats = async (period: string) => {
    try {
      const res = await api.get(`/buildings/${id}/payment_stats/`, { params: period ? { period } : {} });
      setPayStats(res.data);
    } catch { /* не критично */ }
  };
  const [apartmentsList, setApartmentsList] = useState<any[]>([]);

  // Модалка системы
  const [sysModalOpen, setSysModalOpen] = useState(false);
  const [sysForm] = Form.useForm();

  // Модалка смены УК
  const [mcModalOpen, setMcModalOpen] = useState(false);
  const [mcForm] = Form.useForm();

  // Модалка редактирования подъезда
  const [entModalOpen, setEntModalOpen] = useState(false);
  const [editingEntrance, setEditingEntrance] = useState<any>(null);
  const [entForm] = Form.useForm();

  // Модалка добавления жителя в квартиру
  const [residentModalOpen, setResidentModalOpen] = useState(false);
  const [residentForm] = Form.useForm();
  const [addingResident, setAddingResident] = useState(false);

  // Модалка генерации квартир на дом/подъезд
  const [genModalOpen, setGenModalOpen] = useState(false);
  const [genForm] = Form.useForm();
  const [generating, setGenerating] = useState(false);

  // Объединение домов-дублей
  const [mergeModalOpen, setMergeModalOpen] = useState(false);
  const [similarLoading, setSimilarLoading] = useState(false);
  const [similar, setSimilar] = useState<any[]>([]);
  const [mergeSelected, setMergeSelected] = useState<number[]>([]);
  const [merging, setMerging] = useState(false);
  const [mergeSearch, setMergeSearch] = useState('');
  const [mergeSearching, setMergeSearching] = useState(false);

  // Дубли жителей в доме
  const [dedupeModalOpen, setDedupeModalOpen] = useState(false);
  const [dedupeLoading, setDedupeLoading] = useState(false);
  const [dedupeRunning, setDedupeRunning] = useState(false);
  const [dedupeReport, setDedupeReport] = useState<any>(null);

  // 2GIS ссылка
  const gisUrl = building
    ? `https://2gis.ru/spb/search/${encodeURIComponent(`${building.street_name}, ${building.house_number}${building.building_number ? ' корпус ' + building.building_number : ''}, ${building.city}`)}`
    : '#';

  useEffect(() => { fetchAll(); }, [id]);

  const fetchAll = async () => {
    setLoading(true);
    try {
      const [bRes, rRes, cRes, tRes] = await Promise.all([
        api.get(`/buildings/${id}/`),
        api.get('/regions/'),
        api.get('/management-companies/'),
        api.get('/tariffs/'),
      ]);
      setBuilding(bRes.data);
      setRegions(rRes.data.results || rRes.data);
      setCompanies(cRes.data.results || cRes.data || []);
      setTariffs(tRes.data.results || tRes.data || []);
      // Сводка по тарифам (суммы с квартиры / со всех квартир / по подъездам)
      api.get(`/buildings/${id}/tariff_summary/`)
        .then(r => setTariffSummary(r.data))
        .catch(() => setTariffSummary(null));
      // Сборы по ЕРЦ: начислено / факт оплаты / должники
      api.get(`/buildings/${id}/payment_stats/`, { params: payPeriod ? { period: payPeriod } : {} })
        .then(r => setPayStats(r.data))
        .catch(() => setPayStats(null));
      // Загружаем квартиры (из реальных клиентов, не Apartment-модель)
      try {
        const aptRes = await api.get(`/buildings/${id}/resident_flats/`);
        setApartmentsList(aptRes.data || []);
      } catch {}
    } catch (e) { message.error('Ошибка загрузки'); navigate('/buildings'); }
    finally { setLoading(false); }
  };

  const openEdit = () => {
    form.setFieldsValue({
      city: building.city,
      region_id: building.region_id,
      district: building.district,
      street_type: building.street_type,
      street_name: building.street_name,
      house_number: building.house_number,
      building_number: building.building_number,
      liter: building.liter,
      apartments_count: building.apartments_count,
      entrances_count: building.entrances_count,
      equipment_type: building.equipment_type,
      equipment_list: building.equipment_list,
      programming_code: building.programming_code,
      is_dormitory: building.is_dormitory,
      notes: building.notes,
    });
    setEditModalOpen(true);
  };

  const handleSave = async (values: any) => {
    setSaving(true);
    try {
      const res = await api.patch(`/buildings/${id}/`, values);
      message.success('Дом обновлён');
      // Заменяем building-объект свежими данными, чтобы регион/район обновились в карточке
      setBuilding((prev: any) => ({ ...prev, ...res.data }));
      setEditModalOpen(false);
      fetchAll();
    }
    catch { message.error('Ошибка сохранения'); }
    finally { setSaving(false); }
  };

  // Применить адрес дома ко всем квартирам
  const [applyLoading, setApplyLoading] = useState(false);
  const handleApplyToResidents = async () => {
    setApplyLoading(true);
    try {
      const res = await api.post(`/buildings/${id}/apply_to_residents/`);
      message.success(`Обновлено жителей: ${res.data.residents_updated} из ${res.data.total_residents}`);
    } catch { message.error('Ошибка'); }
    finally { setApplyLoading(false); }
  };

  // Dadata-нормализация адреса дома
  const [dadataLoading, setDadataLoading] = useState(false);
  const handleDadataVerify = async () => {
    setDadataLoading(true);
    try {
      const res = await api.post(`/buildings/${id}/dadata_verify/`);
      if (res.data.success) {
        const d = res.data.dadata;
        const b = res.data.building;
        form.setFieldsValue({
          city: d.city || b.city,
          region_id: b.region?.id || b.region_id,
          district: d.district || b.district,
          street_type: d.street_type || b.street_type,
          street_name: d.street_name || b.street_name,
          house_number: d.house_number || b.house_number,
          building_number: d.building_number || b.building_number,
        });
        setBuilding(res.data.building);
        message.success(`Адрес проверен: ${d.full_address}`);
      } else {
        message.warning(res.data.error || 'Не удалось нормализовать');
      }
    } catch { message.error('Ошибка Dadata'); }
    finally { setDadataLoading(false); }
  };

  // Добавление жителя в квартиру
  const handleAddResident = async (values: any) => {
    setAddingResident(true);
    try {
      const res = await api.post(`/buildings/${id}/add_resident/`, {
        apartment: values.apartment,
        name: values.name || '',
        phone: values.phone || '',
        entrance_number: values.entrance_number || '',
      });
      message.success(`Добавлен житель в кв. ${res.data.apartment} (всего в квартире: ${res.data.residents_count})`);
      setResidentModalOpen(false);
      residentForm.resetFields();
      fetchAll();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка добавления');
    } finally { setAddingResident(false); }
  };

  // Добавить ещё одного жителя в уже существующую квартиру
  const openResidentForFlat = (flat: any) => {
    residentForm.resetFields();
    residentForm.setFieldsValue({
      apartment: flat?.number,
      entrance_number: flat?.entrance_number ? String(flat.entrance_number) : undefined,
    });
    setResidentModalOpen(true);
  };

  // Генерация квартир на весь дом или на подъезд
  const openGenModal = () => {
    genForm.resetFields();
    genForm.setFieldsValue({ scope: 'house', create_clients: true });
    setGenModalOpen(true);
  };

  const handleGenerateApartments = async (values: any) => {
    setGenerating(true);
    try {
      const payload: any = { create_clients: values.create_clients ?? true };
      if (values.scope === 'entrance' && values.entrance_id) {
        payload.entrance_id = values.entrance_id;
      }
      if (values.apartment_from) payload.apartment_from = values.apartment_from;
      if (values.apartment_to) payload.apartment_to = values.apartment_to;
      const res = await api.post(`/buildings/${id}/generate_apartments/`, payload);
      const d = res.data;
      message.success(
        `Создано квартир: ${d.apartments_created}, уже было: ${d.apartments_existed}` +
        (d.clients_created ? `, жителей: ${d.clients_created}` : '')
      );
      if ((d.entrances_without_ranges || []).length > 0) {
        message.warning(`Без диапазона квартир (пропущены): подъезды ${d.entrances_without_ranges.join(', ')}`);
      }
      setGenModalOpen(false);
      fetchAll();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка генерации квартир');
    } finally { setGenerating(false); }
  };

  // ── Объединение домов-дублей ─────────────────────────────────────
  const openMergeModal = async () => {
    setMergeModalOpen(true);
    setMergeSearch('');
    setMergeSelected([]);
    setSimilar([]);
    setSimilarLoading(true);
    try {
      const res = await api.get(`/buildings/${id}/similar/`);
      setSimilar(res.data || []);
    } catch {
      message.error('Не удалось подобрать похожие дома');
    } finally {
      setSimilarLoading(false);
    }
  };

  // Ручной поиск дома в базе (если автоподбор не нашёл дубль)
  const searchBuildingsForMerge = async (q: string) => {
    if (q.trim().length < 3) return;
    setMergeSearching(true);
    try {
      const res = await api.get('/buildings/', { params: { search: q.trim() } });
      const rows: any[] = res.data.results || res.data || [];
      const found = rows
        .filter((b: any) => String(b.id) !== String(id))
        .slice(0, 20)
        .map((b: any) => ({
          id: b.id,
          full_address: `${b.city ? b.city + ', ' : ''}${b.street_name}, д. ${b.house_number}${b.building_number ? ` корп. ${b.building_number}` : ''}${b.liter ? ` лит. ${b.liter}` : ''}`,
          clients_count: b.residents_count ?? b.clients_count,
          orders_count: b.orders_count,
          score: null,
        }));
      // Добавляем найденные, не дублируя уже показанные
      setSimilar(prev => {
        const seen = new Set(prev.map(p => p.id));
        return [...prev, ...found.filter((f: any) => !seen.has(f.id))];
      });
    } catch {
      message.error('Ошибка поиска');
    } finally {
      setMergeSearching(false);
    }
  };

  const handleMerge = async () => {
    if (mergeSelected.length === 0) {
      message.warning('Выберите дом, который нужно присоединить');
      return;
    }
    setMerging(true);
    try {
      const res = await api.post(`/buildings/${id}/merge/`, { source_ids: mergeSelected });
      const d = res.data;
      message.success(
        `Объединено домов: ${(d.merged || []).length}. ` +
        `Перенесено: жителей ${d.clients_moved}, заявок ${d.orders_moved}, ` +
        `квартир ${d.apartments_moved}, подъездов ${d.entrances_moved}`
      );
      setMergeModalOpen(false);
      setMergeSelected([]);
      fetchAll();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка объединения');
    } finally {
      setMerging(false);
    }
  };

  // ── Дубли жителей (одинаковый л/с или ФИО+телефон в одной квартире) ──
  const openDedupeModal = async () => {
    setDedupeModalOpen(true);
    setDedupeReport(null);
    setDedupeLoading(true);
    try {
      const res = await api.post(`/buildings/${id}/dedupe_clients/`, { dry_run: true });
      setDedupeReport(res.data);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось проверить дубли');
    } finally {
      setDedupeLoading(false);
    }
  };

  const handleDedupeClients = async () => {
    setDedupeRunning(true);
    try {
      const res = await api.post(`/buildings/${id}/dedupe_clients/`, { dry_run: false });
      const d = res.data;
      const moved = d.moved || {};
      message.success(
        `Объединено карточек: ${d.clients_merged}. ` +
        `Перенесено заявок: ${moved.orders || 0}, оборудования: ${moved.equipment || 0}, ` +
        `платежей: ${moved.payments || 0}`
      );
      setDedupeModalOpen(false);
      fetchAll();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка объединения дублей');
    } finally {
      setDedupeRunning(false);
    }
  };

  // Смена УК
  const openMcChange = () => { mcForm.setFieldsValue({ management_company_fk: building.management_company_fk }); setMcModalOpen(true); };
  const handleMcChange = async (v: any) => {
    try { await api.post(`/buildings/${id}/set_management_company/`, v); message.success('УК изменена'); setMcModalOpen(false); fetchAll(); }
    catch { message.error('Ошибка'); }
  };

  // Системы
  const openSysAdd = () => { sysForm.resetFields(); setSysModalOpen(true); };
  const openSysEdit = (sys: any) => {
    sysForm.setFieldsValue({
      id: sys.id, system_type: sys.system_type,
      tariff: sys.tariff_id, monthly_amount: parseFloat(sys.monthly_amount) || 0,
      notes: sys.notes,
    });
    setSysModalOpen(true);
  };
  const handleSysAdd = async (v: any) => {
    try {
      await api.post(`/buildings/${id}/systems/`, v);
      message.success(v.id ? 'Система обновлена' : 'Система добавлена');
      setSysModalOpen(false); fetchAll();
    } catch { message.error('Ошибка'); }
  };
  const handleSysDelete = async (sysId: number) => {
    try { await api.delete(`/buildings/${id}/systems/${sysId}/`); message.success('Удалена'); fetchAll(); }
    catch { message.error('Ошибка'); }
  };

  const handleTariffChange = (tariffId: number) => {
    const t = tariffs.find((x: any) => x.id === tariffId);
    if (t && building) {
      sysForm.setFieldValue('monthly_amount', parseFloat(t.amount) * building.apartments_count);
    }
  };

  // Подъезды
  const openEntEdit = (ent: any) => { setEditingEntrance(ent); entForm.setFieldsValue(ent); setEntModalOpen(true); };
  const openEntCreate = () => { setEditingEntrance(null); entForm.resetFields(); setEntModalOpen(true); };
  const handleEntSave = async (v: any) => {
    try {
      v.building = parseInt(id!);
      if (editingEntrance) { await api.patch(`/entrances/${editingEntrance.id}/`, v); }
      else { await api.post('/entrances/', v); }
      message.success(editingEntrance ? 'Обновлён' : 'Создан'); setEntModalOpen(false); fetchAll();
    } catch { message.error('Ошибка'); }
  };
  const handleEntDelete = async (eid: number) => {
    try { await api.delete(`/entrances/${eid}/`); message.success('Удалён'); fetchAll(); }
    catch { message.error('Ошибка'); }
  };
  const handleAutoEntrances = async () => {
    try {
      await api.post(`/buildings/${id}/auto_entrances/`, { entrances_count: building.entrances_count, apartments_count: building.apartments_count });
      message.success('Подъезды созданы автоматически'); fetchAll();
    } catch { message.error('Ошибка'); }
  };

  if (loading) return <div style={{ textAlign: 'center', padding: 40 }}><Spin size="large" /></div>;
  if (!building) return null;

  const orders = building.orders || [];
  const entrances = building.entrances || [];
  const systems = building.systems || [];
  const mcName = building.management_company_name || building.management_company || '—';

  const orderCols = [
    { title: 'Номер', dataIndex: 'number', key: 'number', width: 140,
      render: (n: string, r: any) => <Link to={`/orders/${r.id}`}>#{n}</Link> },
    { title: 'Тип', dataIndex: 'order_type_display', key: 'type', width: 130, render: (t: string) => <Tag>{t}</Tag> },
    { title: 'Статус', dataIndex: 'status_display', key: 'st', width: 120, render: (t: string) => <Tag>{t}</Tag> },
    { title: 'Мастер', dataIndex: 'master_name', key: 'm', width: 160 },
    { title: 'Дата', dataIndex: 'created_at', key: 'd', width: 110, render: (d: string) => dayjs(d).format('DD.MM.YYYY') },
  ];

  const entrCols = [
    { title: 'Под.', dataIndex: 'number', key: 'n', width: 60 },
    { title: 'IP', dataIndex: 'ip_address', key: 'ip', width: 130, render: (v: string) => v || '—' },
    { title: 'Доступ', dataIndex: 'access_code', key: 'ac', width: 90, render: (v: string) => v ? <Tag color="green">{v}</Tag> : '—' },
    { title: 'Прогр.', dataIndex: 'programming_code', key: 'pc', width: 90, render: (v: string) => v ? <Tag color="orange">{v}</Tag> : '—' },
    { title: 'Квартиры', key: 'kv', width: 100, render: (_: any, r: any) => r.apartment_from && r.apartment_to ? `${r.apartment_from}–${r.apartment_to}` : '—' },
    { title: 'Прим.', dataIndex: 'notes', key: 'nt', ellipsis: true, width: 120 },
    {
      title: '', key: 'act', width: 120,
      render: (_: any, r: any) => (
        <Space size="small">
          <Button size="small" icon={<EditOutlined />} onClick={() => openEntEdit(r)} />
          <Popconfirm title="Удалить?" onConfirm={() => handleEntDelete(r.id)}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
          <Link to={`/entrances/${r.id}`}><Button size="small" icon={<LinkOutlined />} /></Link>
        </Space>
      ),
    },
  ];

  const sysCols = [
    { title: 'Система', dataIndex: 'system_type_display', key: 't', width: 180,
      render: (t: string) => <Tag color="blue">{t}</Tag> },
    { title: 'Тариф', dataIndex: 'tariff_name', key: 'tar', width: 150 },
    { title: 'Сумма/мес', dataIndex: 'monthly_amount', key: 'am', width: 130,
      render: (v: string) => <Text strong style={{ color: '#1677ff' }}>{v} ₽</Text> },
    { title: 'Прим.', dataIndex: 'notes', key: 'n', ellipsis: true },
    {
      title: '', key: 'act', width: 80,
      render: (_: any, r: any) => (
        <Space size="small">
          <Button size="small" icon={<EditOutlined />} onClick={() => openSysEdit(r)} />
          <Popconfirm title="Удалить систему?" onConfirm={() => handleSysDelete(r.id)}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/buildings')}>Назад</Button>
        <Title level={3} style={{ margin: 0 }}>
          {building.street_name}, д. {building.house_number}
          {building.building_number ? ` корп. ${building.building_number}` : ''}
        </Title>
        <Button type="primary" icon={<EditOutlined />} onClick={openEdit}>Редактировать</Button>
        {canMergeBuildings && (
          <Button icon={<ApartmentOutlined />} onClick={openMergeModal}>Объединить</Button>
        )}
        {canMergeBuildings && (
          <Button icon={<ApartmentOutlined />} onClick={openDedupeModal}>Дубли жителей</Button>
        )}
        <Button icon={<EnvironmentOutlined />} onClick={() => window.open(gisUrl, '_blank')}>2GIS</Button>
        {building.dadata_verified && <Tag color="green" icon={<EnvironmentOutlined />}>Dadata ✓</Tag>}
      </Space>

      {/* Основная информация */}
      <Card>
        <Descriptions column={3} size="small">
          <Descriptions.Item label="Город">{building.city}</Descriptions.Item>
          <Descriptions.Item label="Район">{building.district || building.region?.name || '—'}</Descriptions.Item>
          <Descriptions.Item label="Регион">{building.region?.name || '—'}</Descriptions.Item>
          <Descriptions.Item label="Квартир / Подъездов">{building.apartments_count} / {building.entrances_count}</Descriptions.Item>
          <Descriptions.Item label="Тип оборудования">{building.equipment_type_display ? <Tag>{building.equipment_type_display}</Tag> : '—'}</Descriptions.Item>
          <Descriptions.Item label="Добавлен">{dayjs(building.created_at).format('DD.MM.YYYY')}</Descriptions.Item>
          <Descriptions.Item label="УК/ТСЖ">
            <Space>
              {building.management_company_fk ? (
                <Link to={`/management-companies`}><Tag color="purple">{mcName}</Tag></Link>
              ) : <Text>{mcName}</Text>}
              <Button size="small" icon={<EditOutlined />} onClick={openMcChange}>Сменить</Button>
            </Space>
          </Descriptions.Item>
        </Descriptions>

        {/* Примечания — всегда показываем */}
        <Divider style={{ margin: '12px 0' }} />
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
          <Text strong style={{ whiteSpace: 'nowrap' }}>📝 Примечания:</Text>
          <Text style={{ flex: 1, whiteSpace: 'pre-wrap' }}>{building.notes || '—'}</Text>
        </div>
      </Card>

      {/* Сборы по ЕРЦ: начислено / оплачено / должники */}
      {payStats && payStats.apartments_erc > 0 && (
        <>
          <Divider />
          <Card
            title={`💵 Сборы по ЕРЦ за ${payStats.period ? monthLabel(payStats.period) : 'месяц'}`}
            extra={(payStats.periods && payStats.periods.length > 1) ? (
              <Space>
                <Text type="secondary" style={{ fontSize: 12 }}>Месяц:</Text>
                <Select
                  size="small"
                  style={{ width: 130 }}
                  value={payPeriod || payStats.period || undefined}
                  options={(payStats.periods || []).map((p: string) => ({ value: p, label: monthLabel(p) }))}
                  onChange={(v) => { setPayPeriod(v); fetchPayStats(v); }}
                />
              </Space>
            ) : null}
          >
            <Space size="large" wrap style={{ marginBottom: 12 }}>
              <div>
                <Text type="secondary">Квартир по ЕРЦ</Text>
                <div style={{ fontSize: 20, fontWeight: 700 }}>{payStats.apartments_erc}</div>
              </div>
              {payStats.mode === 'tariff' ? (
                <>
                  <div>
                    <Text type="secondary">Начислено за месяц</Text>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>{Number(payStats.accrued || 0).toFixed(2)} ₽</div>
                  </div>
                  <div>
                    <Text type="secondary">Пришло за месяц ({payStats.paid_count} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: '#52c41a' }}>
                      {Number(payStats.paid_amount || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Не оплачено за месяц ({Math.max((payStats.apartments_erc || 0) - (payStats.paid_count || 0), 0)} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: (payStats.unpaid_amount || 0) > 0 ? '#cf1322' : undefined }}>
                      {Number(payStats.unpaid_amount || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Процент сбора</Text>
                    <Tag color={payStats.percent >= 90 ? 'green' : payStats.percent >= 70 ? 'orange' : 'red'} style={{ fontSize: 16 }}>
                      {Number(payStats.percent || 0).toFixed(1)}%
                    </Tag>
                  </div>
                </>
              ) : (
                <>
                  <div>
                    <Text type="secondary">Начислено за месяц (ЕРЦ)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>{Number(payStats.erc_charged || 0).toFixed(2)} ₽</div>
                  </div>
                  <div>
                    <Text type="secondary">Пришло за месяц ({payStats.paid_count} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: '#52c41a' }}>
                      {Number(payStats.erc_paid || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Не оплачено за месяц ({Math.max((payStats.apartments_erc || 0) - (payStats.paid_count || 0), 0)} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: (payStats.erc_unpaid || 0) > 0 ? '#cf1322' : undefined }}>
                      {Number(payStats.erc_unpaid || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Процент сбора</Text>
                    <Tag color={payStats.percent_erc >= 90 ? 'green' : payStats.percent_erc >= 70 ? 'orange' : 'red'} style={{ fontSize: 16 }}>
                      {Math.min(Number(payStats.percent_erc || 0), 100).toFixed(1)}%
                    </Tag>
                  </div>
                </>
              )}
            </Space>
            {payStats.mode === 'tariff' && payStats.erc_charged > 0 && (
              <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
                За {payStats.period ? monthLabel(payStats.period) : 'месяц'} по файлам ЕРЦ:
                начислено {Number(payStats.erc_charged || 0).toFixed(2)} ₽,
                оплачено {Number(payStats.erc_paid || 0).toFixed(2)} ₽,
                не оплачено {Number(payStats.erc_unpaid || 0).toFixed(2)} ₽
              </Text>
            )}
            {payStats.mode !== 'tariff' && (
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 12 }}
                message="Тариф дома не задан — суммы показаны по данным ЕРЦ"
                description="Чтобы считать сборы по тарифу (тариф × количество квартир), добавьте систему в блоке «Системы и тарифы» ниже."
              />
            )}
            {payStats.entrances && payStats.entrances.length > 1 && (
              <>
                <Text strong>По подъездам</Text>
                <Table
                  style={{ marginBottom: 12 }}
                  dataSource={payStats.entrances}
                  rowKey="entrance_id"
                  size="small"
                  pagination={false}
                  columns={[
                    { title: 'Подъезд', dataIndex: 'number', key: 'n', width: 90,
                      render: (v: any, r: any) => <Link to={`/entrances/${r.entrance_id}`}>№{v}</Link> },
                    { title: 'Кв.', dataIndex: 'apartments_erc', key: 'kv', width: 70 },
                    { title: 'С квартиры', dataIndex: 'per_apartment', key: 'pa', width: 110,
                      render: (v: any) => `${Number(v || 0).toFixed(2)} ₽` },
                    { title: 'Начислено за мес.', key: 'ac', width: 130, align: 'right' as const,
                      render: (_: any, r: any) => `${Number(r.mode === 'tariff' ? r.accrued : r.erc_charged || 0).toFixed(2)} ₽` },
                    { title: 'Пришло за мес.', key: 'pd', width: 130, align: 'right' as const,
                      render: (_: any, r: any) => <Text strong style={{ color: '#52c41a' }}>
                        {Number(r.mode === 'tariff' ? r.paid_amount : r.erc_paid || 0).toFixed(2)} ₽
                      </Text> },
                    { title: 'Не оплачено', key: 'db', width: 150,
                      render: (_: any, r: any) => {
                        const unpaidCount = Math.max((r.apartments_erc || 0) - (r.paid_count || 0), 0);
                        const unpaidSum = r.mode === 'tariff' ? (r.unpaid_amount || 0) : (r.erc_unpaid || 0);
                        return `${unpaidCount} кв. / ${Number(unpaidSum).toFixed(2)} ₽`;
                      } },
                    { title: '%', key: 'pc', width: 80,
                      render: (_: any, r: any) => {
                        const p = Number(r.mode === 'tariff' ? r.percent : r.percent_erc || 0);
                        return <Tag color={p >= 90 ? 'green' : p >= 70 ? 'orange' : 'red'}>{Math.min(p, 100).toFixed(1)}%</Tag>;
                      } },
                  ]}
                />
              </>
            )}
            {payStats.debtors && payStats.debtors.length > 0 && (
              <>
                <Text strong>Должники ({payStats.debtors.length})</Text>
                <Table
                  style={{ marginTop: 8 }}
                  dataSource={payStats.debtors}
                  rowKey="client_id"
                  size="small"
                  pagination={{ pageSize: 15, showSizeChanger: false }}
                  columns={[
                    { title: 'Под.', dataIndex: 'entrance_number', key: 'ent', width: 60,
                      render: (v: any) => v ? `№${v}` : '—' },
                    { title: 'Кв.', dataIndex: 'apartment', key: 'ap', width: 70 },
                    { title: 'Жилец', dataIndex: 'name', key: 'nm',
                      render: (v: string, r: any) => <Link to={`/clients/${r.client_id}`}>{v || '—'}</Link> },
                    { title: 'Л/с', dataIndex: 'account', key: 'acc', width: 140 },
                    { title: 'Начислено ЕРЦ', dataIndex: 'erc_charged', key: 'ch', width: 130, align: 'right' as const,
                      render: (v: any) => `${Number(v || 0).toFixed(2)} ₽` },
                    { title: 'Долг (всего)', dataIndex: 'erc_overdue', key: 'od', width: 120, align: 'right' as const,
                      render: (v: any) => <Text strong style={{ color: '#cf1322' }}>{Number(v || 0).toFixed(2)} ₽</Text> },
                  ]}
                />
              </>
            )}
          </Card>
        </>
      )}

      {/* Системы и тарифы */}
      <Divider />
      <Card
        title="⚙️ Системы и тарифы"
        extra={<Button size="small" icon={<PlusOutlined />} onClick={openSysAdd}>Добавить</Button>}
      >
        {tariffSummary && (
          <Space size="large" wrap style={{ marginBottom: 12 }}>
            <div>
              <Text type="secondary">Тариф с квартиры</Text>
              <div style={{ fontSize: 20, fontWeight: 700, color: '#1677ff' }}>
                {Number(tariffSummary.per_apartment || 0).toFixed(2)} ₽/мес
              </div>
            </div>
            <div>
              <Text type="secondary">Квартир в доме</Text>
              <div style={{ fontSize: 20, fontWeight: 700 }}>{tariffSummary.apartments_count}</div>
            </div>
            <div>
              <Text type="secondary">Итого по дому</Text>
              <div style={{ fontSize: 20, fontWeight: 700, color: '#52c41a' }}>
                {Number(tariffSummary.total || 0).toFixed(2)} ₽/мес
              </div>
            </div>
          </Space>
        )}
        {systems.length === 0 ? (
          <Text type="secondary">Нет добавленных систем. Нажмите «Добавить» чтобы указать домофон, видеонаблюдение и т.д.</Text>
        ) : (
          <Table dataSource={systems} columns={sysCols} rowKey="id" size="small" pagination={false} />
        )}
        {tariffSummary && tariffSummary.entrances && tariffSummary.entrances.length > 0 && (
          <>
            <Divider style={{ margin: '12px 0' }} />
            <Text strong>Суммы по подъездам</Text>
            <Table
              style={{ marginTop: 8 }}
              dataSource={tariffSummary.entrances}
              rowKey="entrance_id"
              size="small"
              pagination={false}
              columns={[
                { title: 'Подъезд', dataIndex: 'number', key: 'n', width: 90,
                  render: (v: any, r: any) => <Link to={`/entrances/${r.entrance_id}`}>№{v}</Link> },
                { title: 'Кв.', dataIndex: 'apartments_count', key: 'kv', width: 70 },
                { title: 'С квартиры', dataIndex: 'per_apartment', key: 'pa', width: 120,
                  render: (v: any) => `${Number(v || 0).toFixed(2)} ₽` },
                { title: 'Источник', dataIndex: 'source', key: 'src', width: 130,
                  render: (v: string) => <Tag color={v === 'entrance' ? 'blue' : 'default'}>{v === 'entrance' ? 'подъезд' : 'дом'}</Tag> },
                { title: 'Итого/мес', dataIndex: 'total', key: 'tot', align: 'right' as const,
                  render: (v: any) => <Text strong style={{ color: '#52c41a' }}>{Number(v || 0).toFixed(2)} ₽</Text> },
                { title: 'Тарифы', key: 'tr',
                  render: (_: any, r: any) => (r.tariffs || []).map((t: any) => (
                    <Tag key={t.system_type}>{t.display}: {Number(t.amount || 0).toFixed(0)}₽</Tag>
                  )) },
              ]}
            />
          </>
        )}
      </Card>

      {/* Подъезды */}
      <Divider />
      <Card
        title={`🔐 Подъезды (${entrances.length})`}
        extra={
          <Space>
            {entrances.length === 0 && (
              <Button size="small" type="dashed" onClick={handleAutoEntrances}>
                Авто-создать из {building.entrances_count} подъездов
              </Button>
            )}
            <Button size="small" icon={<PlusOutlined />} onClick={openEntCreate}>Добавить</Button>
          </Space>
        }
      >
        {entrances.length === 0 ? (
          <Text type="secondary">Нет подъездов. Нажмите «Авто-создать» чтобы разбить {building.apartments_count} квартир на {building.entrances_count} подъездов поровну.</Text>
        ) : (
          <Table dataSource={entrances} columns={entrCols} rowKey="id" size="small" pagination={false} />
        )}
      </Card>

      {/* Квартиры */}
      <Divider />
      <Card
        title={`🚪 Квартиры (${apartmentsList.length})`}
        extra={
          <Space>
            <Button size="small" type="dashed" icon={<ApartmentOutlined />} onClick={openGenModal}>
              Сгенерировать квартиры
            </Button>
            <Button type="primary" size="small" icon={<PlusOutlined />} onClick={() => openResidentForFlat(null)}>
              Добавить жителя
            </Button>
          </Space>
        }
      >
        {apartmentsList.length === 0 ? (
          <Text type="secondary">
            Нет квартир. Нажмите «Сгенерировать квартиры», чтобы создать их сразу на весь дом или на подъезд.
          </Text>
        ) : (
          <Table
            dataSource={apartmentsList}
            rowKey="number"
            size="small"
            pagination={{ pageSize: 100, showSizeChanger: true, pageSizeOptions: ['50', '100', '200', '500'], showTotal: (t: number) => `Всего: ${t}` }}
            columns={[
              { title: 'Кв.', dataIndex: 'number', key: 'num', width: 80 },
              { title: 'Под.', dataIndex: 'entrance_number', key: 'ent', width: 70,
                render: (v: number) => v ? <Tag>{v}</Tag> : '—' },
              { title: 'Жителей', dataIndex: 'residents_count', key: 'rc', width: 100,
                render: (v: number, r: any) => (
                  <Space>
                    <Text>{v}</Text>
                    {r.active_residents_count < v && <Tag color="orange" style={{ fontSize: 10 }}>—{v - r.active_residents_count} неакт.</Tag>}
                  </Space>
                ),
              },
              {
                title: 'Жители', key: 'res', width: 300,
                render: (_: any, r: any) => (
                  (r.residents || []).length === 0
                    ? <Text type="secondary" style={{ fontSize: 12 }}>нет жителей</Text>
                    : <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                        {(r.residents || []).map((res: any) => (
                          <Tag key={res.id} color={res.is_active !== false ? 'blue' : 'default'}>
                            <Link to={`/clients/${res.id}`} style={{ color: 'inherit' }}>
                              {res.name || res.phone}
                            </Link>
                          </Tag>
                        ))}
                      </div>
                ),
              },
              {
                title: '', key: 'act', width: 190,
                render: (_: any, r: any) => {
                  const firstResident = r.residents?.[0];
                  return (
                    <Space size="small">
                      <Button size="small" icon={<PlusOutlined />} onClick={() => openResidentForFlat(r)}>
                        Житель
                      </Button>
                      {firstResident ? (
                        <Link to={`/clients/${firstResident.id}`}>
                          <Button size="small" icon={<ApartmentOutlined />}>Открыть</Button>
                        </Link>
                      ) : null}
                    </Space>
                  );
                },
              },
            ]}
          />
        )}
      </Card>

      {/* Модалка: добавить жителя */}
      <Modal
        title="Добавить жителя в квартиру"
        open={residentModalOpen}
        onCancel={() => setResidentModalOpen(false)}
        footer={null}
        width={450}
      >
        <p style={{ marginTop: 0, color: '#888' }}>
          В одной квартире может быть несколько жителей — добавьте каждого отдельно.
        </p>
        <Form form={residentForm} layout="vertical" onFinish={handleAddResident}>
          <Form.Item name="apartment" label="Номер квартиры" rules={[{ required: true, message: 'Введите номер' }]}>
            <Input placeholder="например: 544" />
          </Form.Item>
          <Form.Item name="name" label="ФИО">
            <Input placeholder="Иванов Иван Иванович" />
          </Form.Item>
          <Form.Item name="phone" label="Телефон">
            <Input placeholder="+7 (999) 123-45-67" />
          </Form.Item>
          <Form.Item name="entrance_number" label="Номер подъезда">
            <Select placeholder="Выберите подъезд" allowClear>
              {(building?.entrances || []).map((e: any) => (
                <Select.Option key={e.id} value={String(e.number)}>Подъезд {e.number}</Select.Option>
              ))}
            </Select>
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={addingResident} block>
            Добавить
          </Button>
        </Form>
      </Modal>

      {/* Модалка: сгенерировать квартиры */}
      <Modal
        title="🏗 Сгенерировать квартиры"
        open={genModalOpen}
        onCancel={() => setGenModalOpen(false)}
        footer={null}
        width={520}
      >
        <Form form={genForm} layout="vertical" onFinish={handleGenerateApartments}
          initialValues={{ scope: 'house', create_clients: true }}>
          <Form.Item name="scope" label="Где создать квартиры">
            <Select options={[
              { label: `Весь дом (подъездов: ${(building?.entrances || []).length})`, value: 'house' },
              { label: 'Только один подъезд', value: 'entrance' },
            ]} />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(p, c) => p.scope !== c.scope}>
            {({ getFieldValue }) => getFieldValue('scope') === 'entrance' ? (
              <Form.Item name="entrance_id" label="Подъезд" rules={[{ required: true, message: 'Выберите подъезд' }]}
                extra="Если у подъезда указан диапазон квартир, номера подставятся из него">
                <Select placeholder="Выберите подъезд" options={(building?.entrances || []).map((e: any) => ({
                  value: e.id,
                  label: `Подъезд ${e.number}` + (e.apartment_from && e.apartment_to ? ` (кв. ${e.apartment_from}–${e.apartment_to})` : ' (диапазон не задан)'),
                }))} />
              </Form.Item>
            ) : (
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 12 }}
                message="Квартиры создаются по диапазонам подъездов"
                description="Если ниже не указать свой диапазон, программа возьмёт «Квартиры с … по …» из каждого подъезда."
              />
            )}
          </Form.Item>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item name="apartment_from" label="Квартиры с">
                <InputNumber min={1} style={{ width: '100%' }} placeholder="например 1" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="apartment_to" label="по">
                <InputNumber min={1} style={{ width: '100%' }} placeholder="например 120" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="create_clients" valuePropName="checked"
            extra="Нужно для тарифов и заявок: в каждой новой квартире создаётся запись «Квартира N». Уже существующие квартиры и жители не меняются.">
            <Checkbox defaultChecked>Создавать записи жителей (Квартира N)</Checkbox>
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={generating} block>
            Сгенерировать
          </Button>
        </Form>
      </Modal>

      {/* Модалка: объединение домов-дублей */}
      <Modal
        title="🔗 Объединить с другим домом"
        open={mergeModalOpen}
        onCancel={() => setMergeModalOpen(false)}
        width={760}
        okText={mergeSelected.length ? `Объединить (${mergeSelected.length})` : 'Объединить'}
        onOk={handleMerge}
        okButtonProps={{ disabled: mergeSelected.length === 0, loading: merging }}
      >
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message="Текущий дом останется, выбранные будут присоединены к нему и удалены"
          description="Переносятся жители (квартиры), заявки, подъезды, системы. Одинаковые подъезды и квартиры сольются, история не потеряется."
        />
        <Space style={{ marginBottom: 8 }} wrap>
          <Input.Search
            placeholder="Найти дом по адресу (если нет в списке)"
            value={mergeSearch}
            onChange={(e) => setMergeSearch(e.target.value)}
            onSearch={searchBuildingsForMerge}
            loading={mergeSearching}
            allowClear
            style={{ width: 400 }}
          />
        </Space>
        {similarLoading ? (
          <div style={{ textAlign: 'center', padding: 20 }}><Spin /></div>
        ) : similar.length === 0 ? (
          <Text type="secondary">
            Похожих домов не найдено. Попробуйте найти дом вручную через поиск выше.
          </Text>
        ) : (
          <Table
            dataSource={similar}
            rowKey="id"
            size="small"
            pagination={{ pageSize: 10 }}
            rowSelection={{
              selectedRowKeys: mergeSelected,
              onChange: (keys) => setMergeSelected(keys as number[]),
            }}
            columns={[
              { title: 'Адрес дома-дубля', key: 'addr',
                render: (_: any, r: any) => (
                  <Space>
                    {r.score != null && <Tag color={r.score >= 9 ? 'red' : 'orange'}>{r.score >= 9 ? 'дубль?' : 'похож'}</Tag>}
                    <span>{r.full_address}</span>
                  </Space>
                ) },
              { title: 'Жителей', dataIndex: 'clients_count', width: 100,
                render: (v: number) => v ?? '—' },
              { title: 'Квартир', dataIndex: 'apartments_count', width: 100,
                render: (v: number) => v ?? '—' },
              { title: 'Заявок', dataIndex: 'orders_count', width: 100,
                render: (v: number) => v ?? '—' },
              { title: '', key: 'open', width: 90,
                render: (_: any, r: any) => <Link to={`/buildings/${r.id}`} target="_blank"><Button size="small">Открыть</Button></Link> },
            ]}
          />
        )}
      </Modal>

      {/* Модалка: дубли жителей в доме */}
      <Modal
        title="🧹 Дубли жителей в этом доме"
        open={dedupeModalOpen}
        onCancel={() => setDedupeModalOpen(false)}
        width={780}
        okText={dedupeReport?.groups_count
          ? `Объединить (${dedupeReport.groups.reduce((s: number, g: any) => s + (g.duplicates?.length || 0), 0)})`
          : 'Объединить'}
        onOk={handleDedupeClients}
        okButtonProps={{ disabled: !dedupeReport?.groups_count, loading: dedupeRunning }}
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="Дубли определяются только при точном совпадении"
          description="Либо одинаковый лицевой счёт, либо одна квартира + одинаковое ФИО + телефон. Заявки, оборудование, платежи и комментарии переносятся на оставляемую карточку."
        />
        {dedupeLoading ? (
          <div style={{ textAlign: 'center', padding: 20 }}><Spin /></div>
        ) : !dedupeReport?.groups_count ? (
          <Text type="secondary">Дублей жителей не найдено.</Text>
        ) : (
          <>
            <Text strong style={{ display: 'block', marginBottom: 8 }}>
              Найдено групп: {dedupeReport.groups_count}
              {' '}— будет удалено лишних карточек: {dedupeReport.groups.reduce((s: number, g: any) => s + (g.duplicates?.length || 0), 0)}
            </Text>
            <Table
              dataSource={dedupeReport.groups}
              rowKey={(g: any) => String(g.keeper.id) + '-' + g.key}
              size="small"
              pagination={{ pageSize: 10 }}
              columns={[
                { title: 'Совпадение', dataIndex: 'key', width: 90,
                  render: (k: string) => k === 'acc' ? <Tag color="red">л/с</Tag> : <Tag color="orange">ФИО+тел</Tag> },
                { title: 'Оставить', key: 'keeper', render: (_: any, g: any) => (
                  <div>
                    <Text strong>{g.keeper.name}</Text>
                    {g.keeper.apartment ? <span> — кв. {g.keeper.apartment}</span> : null}
                    <div style={{ fontSize: 11, color: '#888' }}>
                      {g.keeper.personal_account ? `л/с ${g.keeper.personal_account}` : ''} {g.keeper.phone || ''}
                    </div>
                  </div>
                ) },
                { title: 'Убрать (дубли)', key: 'dups', render: (_: any, g: any) => (
                  <div>
                    {(g.duplicates || []).map((d: any) => (
                      <div key={d.id} style={{ fontSize: 12 }}>
                        {d.name}{d.apartment ? ` — кв. ${d.apartment}` : ''}
                        {d.personal_account ? ` (л/с ${d.personal_account})` : ''}
                      </div>
                    ))}
                  </div>
                ) },
              ]}
            />
          </>
        )}
      </Modal>

      {/* История заявок */}
      <Divider />
      <Card title={`📋 История заявок (${orders.length})`}>
        <Table dataSource={orders} columns={orderCols} rowKey="id" size="small"
          pagination={{ pageSize: 15, showTotal: (t: number) => `Всего: ${t}` }}
          locale={{ emptyText: 'Заявок по этому дому ещё нет' }} />
      </Card>

      {/* Модалка редактирования дома */}
      <Modal title="Редактировать дом" open={editModalOpen} onCancel={() => setEditModalOpen(false)} footer={null} width={550}>
        <Form form={form} layout="vertical" onFinish={handleSave}>
          <Form.Item name="city" label="Город"><Input /></Form.Item>
          <Form.Item name="region_id" label="Регион">
            <Select showSearch allowClear placeholder="Регион" filterOption={(input, option) => (option?.label as string || '').toLowerCase().includes(input.toLowerCase())}
              options={regions.map((r: any) => ({ label: r.name, value: r.id }))} />
          </Form.Item>
          <Form.Item name="district" label="Район / пригород"><Input placeholder="Например: Всеволожский р-н" /></Form.Item>
          <Form.Item name="street_type" label="Тип улицы">
            <Select options={[
              { label: 'Улица', value: 'street' }, { label: 'Проспект', value: 'avenue' },
              { label: 'Переулок', value: 'lane' }, { label: 'Бульвар', value: 'boulevard' },
              { label: 'Шоссе', value: 'highway' }, { label: 'Площадь', value: 'square' },
              { label: 'Набережная', value: 'embankment' }, { label: 'Проезд', value: 'passage' },
              { label: 'Аллея', value: 'alley' }, { label: 'Микрорайон', value: 'microdistrict' },
              { label: 'Другое', value: 'other' },
            ]} />
          </Form.Item>
          <Form.Item name="street_name" label="Улица"><Input /></Form.Item>
          <Space>
            <Form.Item name="house_number" label="Дом"><Input style={{ width: 100 }} /></Form.Item>
            <Form.Item name="building_number" label="Корпус"><Input style={{ width: 100 }} /></Form.Item>
            <Form.Item name="liter" label="Литера"><Input style={{ width: 80 }} /></Form.Item>
          </Space>
          <Space>
            <Form.Item name="apartments_count" label="Квартир"><InputNumber min={0} style={{ width: 120 }} /></Form.Item>
            <Form.Item name="entrances_count" label="Подъездов"><InputNumber min={0} style={{ width: 120 }} /></Form.Item>
          </Space>
          <Form.Item name="equipment_type" label="Тип оборудования">
            <Select allowClear options={[
              { label: 'Без оборудования', value: '' },
              { label: 'Домофон', value: 'intercom' },
              { label: 'Видеодомофон', value: 'video_intercom' },
              { label: 'Камера', value: 'camera' },
              { label: 'Вызывная панель', value: 'call_panel' },
              { label: 'Дверной замок', value: 'door_lock' },
              { label: 'Многоквартирная система', value: 'multi_apartment' },
              { label: 'Другое', value: 'other' },
            ]} />
          </Form.Item>
          <Form.Item name="equipment_list" label="Список оборудования"><Input.TextArea rows={2} /></Form.Item>
          <Form.Item name="programming_code" label="Код программирования"><Input /></Form.Item>
          <Form.Item name="is_dormitory" label="Общежитие" valuePropName="checked">
            <Select options={[{ label: 'Да (несколько л/с в квартире)', value: true }, { label: 'Нет', value: false }]} />
          </Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={4} /></Form.Item>
          <Space style={{ width: '100%', justifyContent: 'space-between' }}>
            <Space>
              <Button type="primary" htmlType="submit" loading={saving}>Сохранить</Button>
              <Button onClick={handleDadataVerify} loading={dadataLoading} icon={<EnvironmentOutlined />}>
                Проверить через Dadata
              </Button>
            </Space>
            <Button onClick={handleApplyToResidents} loading={applyLoading} icon={<ApartmentOutlined />}>
              Применить ко всем квартирам
            </Button>
          </Space>
        </Form>
      </Modal>

      {/* Модалка смены УК */}
      <Modal title="Сменить УК/ТСЖ" open={mcModalOpen} onCancel={() => setMcModalOpen(false)} footer={null} width={400}>
        <Form form={mcForm} layout="vertical" onFinish={handleMcChange}>
          <Form.Item name="management_company_fk" label="Управляющая компания">
            <Select showSearch allowClear placeholder="Выберите УК" filterOption={(input, option) => (option?.label as string || '').toLowerCase().includes(input.toLowerCase())}
              options={companies.map((c: any) => ({ label: c.name, value: c.id }))} />
          </Form.Item>
          <Button type="primary" htmlType="submit" block>Сохранить</Button>
        </Form>
      </Modal>

      {/* Модалка добавления системы */}
      <Modal title={sysForm.getFieldValue('id') ? 'Изменить тариф' : 'Добавить систему'}
        open={sysModalOpen} onCancel={() => setSysModalOpen(false)} footer={null} width={400}>
        <Form form={sysForm} layout="vertical" onFinish={handleSysAdd}>
          <Form.Item name="id" hidden><Input /></Form.Item>
          <Form.Item name="system_type" label="Тип системы" rules={[{ required: true, message: 'Обязательно' }]}>
            <Select options={Object.entries(SYSTEM_TYPES).map(([k, v]) => ({ label: v, value: k }))}
              disabled={!!sysForm.getFieldValue('id')} />
          </Form.Item>
          <Form.Item name="tariff" label="Тариф">
            <Select allowClear placeholder="Без тарифа"
              onChange={handleTariffChange}
              options={tariffs.map((t: any) => ({ label: `${t.name} (${t.amount}₽)`, value: t.id }))} />
          </Form.Item>
          <Form.Item name="monthly_amount" label="Сумма в месяц (₽)">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={2} /></Form.Item>
          <Button type="primary" htmlType="submit" block>
            {sysForm.getFieldValue('id') ? 'Сохранить' : 'Добавить'}
          </Button>
        </Form>
      </Modal>

      {/* Модалка создания/редактирования подъезда */}
      <Modal title={editingEntrance ? 'Редактировать подъезд' : 'Новый подъезд'} open={entModalOpen}
        onCancel={() => setEntModalOpen(false)} footer={null} width={450}>
        <Form form={entForm} layout="vertical" onFinish={handleEntSave}>
          <Form.Item name="number" label="Номер подъезда" rules={[{ required: true }]}>
            <InputNumber min={1} style={{ width: '100%' }} />
          </Form.Item>
          <Space>
            <Form.Item name="apartment_from" label="Квартиры с"><InputNumber min={1} /></Form.Item>
            <Form.Item name="apartment_to" label="по"><InputNumber min={1} /></Form.Item>
          </Space>
          <Form.Item name="apartments_count" label="Кол-во квартир"><InputNumber min={0} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="ip_address" label="IP-адрес"><Input /></Form.Item>
          <Form.Item name="access_code" label="Код доступа"><Input /></Form.Item>
          <Form.Item name="programming_code" label="Код программирования"><Input /></Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={2} /></Form.Item>
          <Button type="primary" htmlType="submit" block>{editingEntrance ? 'Сохранить' : 'Создать'}</Button>
        </Form>
      </Modal>
    </div>
  );
};

export default BuildingDetailPage;
